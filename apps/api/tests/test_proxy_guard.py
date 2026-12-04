from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from gbo_api.config import InsecureConfigurationError, Settings
from gbo_api.main import create_app
from gbo_api.shared.proxy_guard import PROXY_SECRET_HEADER, secret_fingerprint

SECRET = "s" * 40


@pytest.fixture
def guarded(settings: Settings) -> Iterator[TestClient]:
    app = create_app(settings.model_copy(update={"proxy_secret": SecretStr(SECRET)}))
    with TestClient(app) as test_client:
        yield test_client
    app.state.engine.dispose()


def test_liveness_stays_open(guarded: TestClient) -> None:
    assert guarded.get("/api/v1/health").status_code == 200


def test_missing_secret_is_refused(guarded: TestClient) -> None:
    response = guarded.get("/api/v1/ready")
    assert response.status_code == 403
    body = response.json()
    assert body["code"] == "FORBIDDEN"
    assert body["request_id"] == response.headers["X-Request-ID"]


def test_wrong_secret_is_refused(guarded: TestClient) -> None:
    response = guarded.get(
        "/api/v1/me",
        headers={PROXY_SECRET_HEADER: "x" * 40, "X-Dev-Employee-Code": "ANYONE"},
    )
    assert response.status_code == 403


def test_correct_secret_passes_through(guarded: TestClient) -> None:
    response = guarded.get("/api/v1/ready", headers={PROXY_SECRET_HEADER: SECRET})
    assert response.status_code == 200


def test_whitespace_around_configured_secret_is_ignored(settings: Settings) -> None:
    app = create_app(settings.model_copy(update={"proxy_secret": SecretStr(f" {SECRET}\n")}))
    with TestClient(app) as test_client:
        response = test_client.get("/api/v1/ready", headers={PROXY_SECRET_HEADER: SECRET})
    app.state.engine.dispose()
    assert response.status_code == 200


def test_fingerprint_ignores_whitespace_and_hides_the_secret() -> None:
    fingerprint = secret_fingerprint(f" {SECRET}\n")
    assert fingerprint == secret_fingerprint(SECRET)
    assert fingerprint.startswith("length 40, sha256 ") and SECRET not in fingerprint


def test_unset_secret_changes_nothing(client: TestClient) -> None:
    assert client.get("/api/v1/ready").status_code == 200


def test_short_secret_is_rejected(database_url: str) -> None:
    with pytest.raises(InsecureConfigurationError):
        Settings(env="test", auth_mode="dev", database_url=database_url, proxy_secret="short")
