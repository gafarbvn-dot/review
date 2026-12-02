import logging
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from gbo_api.shared.observability import redact_path


def test_health(client: TestClient) -> None:
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok" and body["version"]
    uuid.UUID(response.headers["X-Request-ID"])


def test_incoming_request_id_is_echoed(client: TestClient) -> None:
    rid = str(uuid.uuid4())
    response = client.get("/api/v1/health", headers={"X-Request-ID": rid})
    assert response.headers["X-Request-ID"] == rid


def test_invalid_incoming_request_id_is_replaced(client: TestClient) -> None:
    response = client.get("/api/v1/health", headers={"X-Request-ID": "not-a-uuid<script>"})
    uuid.UUID(response.headers["X-Request-ID"])


def test_ready(client: TestClient) -> None:
    response = client.get("/api/v1/ready")
    assert response.status_code == 200
    assert response.json()["status"] == "ready"


def test_not_ready_when_migrations_behind(client: TestClient, engine: Engine) -> None:
    with engine.begin() as conn:
        conn.execute(text("UPDATE alembic_version SET version_num = '0002'"))
    response = client.get("/api/v1/ready")
    assert response.status_code == 503
    body = response.json()
    assert body["code"] == "NOT_READY"
    assert body["details"]["checks"]["migrations"].startswith("at 0002")
    assert body["request_id"] == response.headers["X-Request-ID"]


def test_unknown_route_uses_error_envelope(client: TestClient) -> None:
    response = client.get("/api/v1/nope")
    assert response.status_code == 404
    body = response.json()
    assert body["code"] == "NOT_FOUND"
    assert body["request_id"] == response.headers["X-Request-ID"]


def test_access_log_is_structured(client: TestClient, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO, logger="gbo.access")
    response = client.get("/api/v1/health")
    record = next(r for r in caplog.records if r.name == "gbo.access")
    fields = record.fields  # type: ignore[attr-defined]
    assert fields["path"] == "/api/v1/health" and fields["status"] == 200
    assert response.status_code == 200


def test_public_token_paths_are_redacted_in_logs() -> None:
    assert (
        redact_path("/api/v1/public/delivery-confirmations/SECRETTOKEN/submit")
        == "/api/v1/public/delivery-confirmations/[redacted]"
    )
    assert redact_path("/api/v1/admin/employees") == "/api/v1/admin/employees"
