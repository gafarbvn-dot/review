"""Authentication: dev mode, OIDC token validation, employee mapping and MFA."""

from __future__ import annotations

import time
from collections.abc import Callable, Iterator
from typing import Any

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import FastAPI
from fastapi.testclient import TestClient

from conftest import Seeder, as_employee
from gbo_api.config import Settings
from gbo_api.main import create_app

ISSUER = "https://idp.example.test"
AUDIENCE = "gbo-ip-api"


# --- development mode ---------------------------------------------------------


def test_missing_credentials_is_401(client: TestClient) -> None:
    response = client.get("/api/v1/me")
    assert response.status_code == 401
    assert response.json()["code"] == "UNAUTHENTICATED"
    assert response.headers["WWW-Authenticate"] == "Bearer"


def test_dev_login_returns_principal(client: TestClient, seed: Seeder) -> None:
    seed.employee("E1", roles=("auditor",))
    response = client.get("/api/v1/me", headers=as_employee("E1"))
    assert response.status_code == 200
    body = response.json()
    assert body["roles"] == ["auditor"]
    assert "audit.read" in body["permissions"]
    assert body["auth_method"] == "dev"


def test_unknown_employee_is_403_and_audited(client: TestClient, seed: Seeder) -> None:
    response = client.get("/api/v1/me", headers=as_employee("GHOST"))
    assert response.status_code == 403
    assert response.json()["code"] == "EMPLOYEE_NOT_MAPPED"
    rows = seed.audit_rows(action="deny")
    assert len(rows) == 1 and "not mapped" in rows[0].reason
    assert str(rows[0].correlation_id) == response.headers["X-Request-ID"]


def test_inactive_employee_is_403(client: TestClient, seed: Seeder) -> None:
    seed.employee("E2", roles=("super_admin",), status="exited")
    response = client.get("/api/v1/me", headers=as_employee("E2"))
    assert response.status_code == 403
    assert response.json()["code"] == "EMPLOYEE_INACTIVE"


# --- OIDC mode ------------------------------------------------------------------


@pytest.fixture(scope="module")
def rsa_key() -> rsa.RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture
def oidc_app(database_url: str, rsa_key: rsa.RSAPrivateKey) -> Iterator[FastAPI]:
    settings = Settings(
        env="test",
        auth_mode="oidc",
        oidc_issuer=ISSUER,
        oidc_audience=AUDIENCE,
        database_url=database_url,
        log_json=False,
    )
    application = create_app(settings)
    public_key = rsa_key.public_key()
    # Replace JWKS discovery with the test key; signature/claims validation is unchanged.
    application.state.oidc_verifier.signing_key = lambda _token: public_key
    yield application
    application.state.engine.dispose()


@pytest.fixture
def make_token(rsa_key: rsa.RSAPrivateKey) -> Callable[..., str]:
    def _make(subject: str = "sub-1", **overrides: Any) -> str:
        now = int(time.time())
        claims: dict[str, Any] = {
            "iss": ISSUER,
            "aud": AUDIENCE,
            "sub": subject,
            "iat": now,
            "exp": now + 300,
        }
        claims.update(overrides)
        return jwt.encode(claims, rsa_key, algorithm="RS256")

    return _make


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_oidc_mapped_subject(
    oidc_app: FastAPI, seed: Seeder, make_token: Callable[..., str]
) -> None:
    seed.employee("E3", roles=("sales_executive",), idp=(ISSUER, "sub-1"))
    with TestClient(oidc_app) as client:
        response = client.get("/api/v1/me", headers=_bearer(make_token()))
    assert response.status_code == 200
    assert response.json()["employee_code"] == "E3"
    assert response.json()["auth_method"] == "oidc"


def test_oidc_dev_header_is_ignored(oidc_app: FastAPI, seed: Seeder) -> None:
    seed.employee("E4", roles=("super_admin",))
    with TestClient(oidc_app) as client:
        response = client.get("/api/v1/me", headers=as_employee("E4"))
    assert response.status_code == 401


@pytest.mark.parametrize(
    "overrides",
    [
        {"aud": "someone-else"},
        {"iss": "https://evil.example"},
        {"exp": int(time.time()) - 3600},
    ],
    ids=["wrong-audience", "wrong-issuer", "expired"],
)
def test_oidc_invalid_tokens_rejected(
    oidc_app: FastAPI, seed: Seeder, make_token: Callable[..., str], overrides: dict[str, Any]
) -> None:
    seed.employee("E5", roles=("auditor",), idp=(ISSUER, "sub-1"))
    with TestClient(oidc_app) as client:
        response = client.get("/api/v1/me", headers=_bearer(make_token(**overrides)))
    assert response.status_code == 401


def test_oidc_token_signed_by_other_key_rejected(oidc_app: FastAPI, seed: Seeder) -> None:
    seed.employee("E6", roles=("auditor",), idp=(ISSUER, "sub-1"))
    other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    now = int(time.time())
    token = jwt.encode(
        {"iss": ISSUER, "aud": AUDIENCE, "sub": "sub-1", "iat": now, "exp": now + 60},
        other,
        algorithm="RS256",
    )
    with TestClient(oidc_app) as client:
        assert client.get("/api/v1/me", headers=_bearer(token)).status_code == 401


def test_oidc_unmapped_subject_is_403(
    oidc_app: FastAPI, seed: Seeder, make_token: Callable[..., str]
) -> None:
    with TestClient(oidc_app) as client:
        response = client.get("/api/v1/me", headers=_bearer(make_token("unknown-sub")))
    assert response.status_code == 403
    assert response.json()["code"] == "EMPLOYEE_NOT_MAPPED"
    assert len(seed.audit_rows(action="deny")) == 1


def test_privileged_role_requires_mfa(
    oidc_app: FastAPI, seed: Seeder, make_token: Callable[..., str]
) -> None:
    seed.employee("E7", roles=("super_admin",), idp=(ISSUER, "admin-sub"))
    with TestClient(oidc_app) as client:
        without = client.get("/api/v1/me", headers=_bearer(make_token("admin-sub", amr=["pwd"])))
        with_mfa = client.get(
            "/api/v1/me", headers=_bearer(make_token("admin-sub", amr=["pwd", "mfa"]))
        )
    assert without.status_code == 403
    assert without.json()["code"] == "MFA_REQUIRED"
    assert with_mfa.status_code == 200
    assert with_mfa.json()["mfa_verified"] is True
