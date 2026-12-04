"""Optional shared-secret lock between the web app's proxy and the API.

When GBO_PROXY_SECRET is set, every request must carry it in X-GBO-Proxy-Secret, which
only the web app's server-side /api/v1 proxy adds. This keeps a publicly reachable API
host (for example a free hosting address) from being called directly, which matters
most when the development sign-in is used behind an access gate. The liveness check
stays open so the hosting platform can probe it.
"""

from __future__ import annotations

import hashlib
import hmac
import json

from starlette.types import ASGIApp, Receive, Scope, Send

from gbo_api.shared.errors import error_body

PROXY_SECRET_HEADER = "X-GBO-Proxy-Secret"  # noqa: S105 - a header name, not a secret
_HEADER_KEY = PROXY_SECRET_HEADER.lower().encode()
OPEN_PATHS = frozenset({"/api/v1/health"})


def secret_fingerprint(secret: str) -> str:
    """Length and short hash, safe to log, for checking two settings hold the same secret."""
    value = secret.strip()
    return f"length {len(value)}, sha256 {hashlib.sha256(value.encode()).hexdigest()[:8]}"


class ProxySecretMiddleware:
    def __init__(self, app: ASGIApp, secret: str) -> None:
        self.app = app
        # Dashboards can keep a pasted trailing newline or space; header values never have one.
        self.secret = secret.strip().encode()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope.get("path") in OPEN_PATHS:
            await self.app(scope, receive, send)
            return
        presented = dict(scope.get("headers") or []).get(_HEADER_KEY, b"")
        if hmac.compare_digest(presented, self.secret):
            await self.app(scope, receive, send)
            return
        body = json.dumps(
            error_body("FORBIDDEN", "Requests must come through the GBO-IP web app.")
        ).encode()
        await send(
            {
                "type": "http.response.start",
                "status": 403,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(body)).encode()),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body})
