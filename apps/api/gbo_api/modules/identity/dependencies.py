"""FastAPI dependencies: the current principal and permission checks."""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.orm import Session, sessionmaker

from gbo_api.modules.audit import service as audit
from gbo_api.modules.identity.authn import AuthRejected, authenticate
from gbo_api.modules.identity.principal import Principal
from gbo_api.shared.database import DbSession
from gbo_api.shared.errors import forbidden

logger = logging.getLogger("gbo.security")


def _audit_denial(request: Request, *, employee_id: object, reason: str) -> None:
    """Record a security denial in its own transaction (the request's work is not committed)."""
    factory: sessionmaker[Session] = request.app.state.sessionmaker
    try:
        with factory.begin() as session:
            audit.record(
                session,
                entity="security.employee_roles",
                action="deny",
                record_id=None,
                actor_employee_id=employee_id,  # type: ignore[arg-type]
                actor_type="user" if employee_id else "system",
                new={"method": request.method, "path": request.url.path},
                reason=reason,
            )
    except Exception:  # never let audit failure mask the denial itself
        logger.exception("Failed to write denial audit event")


def get_principal(request: Request, session: DbSession) -> Principal:
    cached = getattr(request.state, "principal", None)
    if isinstance(cached, Principal):
        return cached
    headers = {k.lower(): v for k, v in request.headers.items()}
    try:
        principal = authenticate(
            session, request.app.state.settings, request.app.state.oidc_verifier, headers
        )
    except AuthRejected as rejected:
        _audit_denial(
            request, employee_id=rejected.failure.employee_id, reason=rejected.failure.reason
        )
        raise rejected.error from None
    request.state.principal = principal
    return principal


CurrentPrincipal = Annotated[Principal, Depends(get_principal)]


def require_permission(permission: str, *, company_wide: bool = False) -> Callable[..., Principal]:
    """Dependency factory. `company_wide=True` additionally requires a company-scope grant."""

    def _check(request: Request, principal: CurrentPrincipal) -> Principal:
        allowed = (
            principal.has_company_scope(permission)
            if company_wide
            else principal.has_permission(permission)
        )
        if not allowed:
            _audit_denial(
                request,
                employee_id=principal.employee_id,
                reason=f"missing permission {permission}"
                + (" (company scope)" if company_wide else ""),
            )
            raise forbidden()
        return principal

    return _check
