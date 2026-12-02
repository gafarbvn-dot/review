"""Authentication: OIDC bearer-token verification and the development-only mode.

Production uses OIDC. The identity provider is not yet chosen (spec-review D/IdP),
so the verifier is provider-neutral: issuer + audience + JWKS from discovery.
"""

from __future__ import annotations

import threading
import uuid
from dataclasses import dataclass
from typing import Any

import httpx
import jwt
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from gbo_api.config import AuthMode, Settings
from gbo_api.modules.identity.models import Employee
from gbo_api.modules.identity.principal import Grant, Principal
from gbo_api.shared.errors import ApiError, forbidden, unauthenticated

DEV_EMPLOYEE_HEADER = "X-Dev-Employee-Code"


@dataclass(frozen=True)
class VerifiedToken:
    issuer: str
    subject: str
    claims: dict[str, Any]

    def amr(self) -> frozenset[str]:
        value = self.claims.get("amr") or []
        return frozenset(str(v) for v in value) if isinstance(value, list) else frozenset()


class OidcVerifier:
    """Validates employee access tokens against the configured OIDC issuer."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._jwks: jwt.PyJWKClient | None = None
        self._lock = threading.Lock()

    def _jwks_url(self) -> str:
        if self._settings.oidc_jwks_url:
            return self._settings.oidc_jwks_url
        issuer = (self._settings.oidc_issuer or "").rstrip("/")
        response = httpx.get(f"{issuer}/.well-known/openid-configuration", timeout=10.0)
        response.raise_for_status()
        return str(response.json()["jwks_uri"])

    def _jwks_client(self) -> jwt.PyJWKClient:
        with self._lock:
            if self._jwks is None:
                self._jwks = jwt.PyJWKClient(self._jwks_url(), cache_keys=True, lifespan=3600)
            return self._jwks

    def signing_key(self, token: str) -> Any:
        return self._jwks_client().get_signing_key_from_jwt(token).key

    def verify(self, token: str) -> VerifiedToken:
        try:
            key = self.signing_key(token)
            claims = jwt.decode(
                token,
                key,
                algorithms=list(self._settings.oidc_algorithm_list),
                audience=self._settings.oidc_audience,
                issuer=self._settings.oidc_issuer,
                leeway=30,
                options={"require": ["exp", "iat", "iss", "aud", "sub"]},
            )
        except (jwt.PyJWTError, httpx.HTTPError, KeyError) as exc:
            raise unauthenticated("Invalid or expired access token.") from exc
        return VerifiedToken(issuer=str(claims["iss"]), subject=str(claims["sub"]), claims=claims)


_GRANTS_SQL = text(
    """
    SELECT r.code AS role, p.code AS permission, er.scope_type, er.scope_id
    FROM security.employee_roles er
    JOIN security.roles r ON r.id = er.role_id AND r.is_active
    LEFT JOIN security.role_permissions rp ON rp.role_id = r.id
    LEFT JOIN security.permissions p ON p.id = rp.permission_id
    WHERE er.employee_id = :employee_id
    """
)


def load_principal(
    session: Session, employee: Employee, *, auth_method: str, mfa_verified: bool
) -> Principal:
    rows = session.execute(_GRANTS_SQL, {"employee_id": employee.id}).all()
    roles = frozenset(row.role for row in rows)
    grants = tuple(
        Grant(
            role=row.role,
            permission=row.permission,
            scope_type=row.scope_type,
            scope_id=row.scope_id,
        )
        for row in rows
        if row.permission is not None
    )
    return Principal(
        employee_id=employee.id,
        employee_code=employee.employee_code,
        full_name=employee.full_name,
        auth_method=auth_method,
        roles=roles,
        grants=grants,
        mfa_verified=mfa_verified,
    )


@dataclass(frozen=True)
class AuthFailure:
    """Details recorded to the audit log when an identity is valid but not allowed in."""

    reason: str
    employee_id: uuid.UUID | None


def authenticate(
    session: Session,
    settings: Settings,
    verifier: OidcVerifier | None,
    headers: dict[str, str],
) -> Principal:
    """Resolve request headers to an active employee principal or raise ApiError."""
    if settings.auth_mode is AuthMode.dev:
        code = headers.get(DEV_EMPLOYEE_HEADER.lower(), "").strip()
        if not code:
            raise unauthenticated(f"Development auth: send the {DEV_EMPLOYEE_HEADER} header.")
        employee = session.scalars(select(Employee).where(Employee.employee_code == code)).first()
        if employee is None:
            raise AuthRejected(
                forbidden("No employee matches this identity.", "EMPLOYEE_NOT_MAPPED"),
                AuthFailure(f"dev code {code!r} not mapped", None),
            )
        _require_active(employee)
        return load_principal(session, employee, auth_method="dev", mfa_verified=False)

    authorization = headers.get("authorization", "")
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise unauthenticated()
    assert verifier is not None
    verified = verifier.verify(token.strip())
    employee = session.scalars(
        select(Employee).where(
            Employee.idp_issuer == verified.issuer, Employee.idp_subject == verified.subject
        )
    ).first()
    if employee is None:
        raise AuthRejected(
            forbidden(
                "Your sign-in is valid but is not linked to a GBO-IP employee.",
                "EMPLOYEE_NOT_MAPPED",
            ),
            AuthFailure("identity-provider subject not mapped to an employee", None),
        )
    _require_active(employee)
    mfa = bool(verified.amr() & settings.mfa_amr_value_set)
    principal = load_principal(session, employee, auth_method="oidc", mfa_verified=mfa)
    needs_mfa = principal.roles & settings.mfa_required_role_set
    if needs_mfa and not mfa:
        raise AuthRejected(
            forbidden(
                "Your role requires multi-factor authentication. Sign in again with MFA.",
                "MFA_REQUIRED",
            ),
            AuthFailure(f"MFA required for roles {sorted(needs_mfa)}", employee.id),
        )
    return principal


def _require_active(employee: Employee) -> None:
    if employee.employment_status != "active":
        raise AuthRejected(
            forbidden("This employee account is not active.", "EMPLOYEE_INACTIVE"),
            AuthFailure(f"employee status {employee.employment_status}", employee.id),
        )


class AuthRejected(Exception):
    """An authentication rejection that should be written to the audit log."""

    def __init__(self, error: ApiError, failure: AuthFailure) -> None:
        super().__init__(error.message)
        self.error = error
        self.failure = failure
