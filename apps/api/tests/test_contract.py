"""Contract tests against the supplied OpenAPI v1.0 (docs/specs/).

Operations taken from the supplied spec are validated against the spec's own
schemas. Endpoints the spec lacks are proposed additions documented in
docs/api/openapi-changes.md. Path parameter names are compared positionally
(the spec says {leadId}, the code says {lead_id}).
"""

from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
import yaml
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator

from conftest import REPO_ROOT, Seeder, as_employee

SPEC_PATH = REPO_ROOT / "docs" / "specs" / "GBO_IP_API_Specification_v1.0.yaml"
IMPLEMENTED_FROM_SPEC = {
    ("get", "/health"),
    ("get", "/ready"),
    ("get", "/admin/audit-events"),
    # Phase 2 - CRM
    ("get", "/organisations"),
    ("post", "/organisations"),
    ("get", "/organisations/{}"),
    ("patch", "/organisations/{}"),
    ("get", "/organisations/{}/contacts"),
    ("post", "/organisations/{}/contacts"),
    ("get", "/leads"),
    ("post", "/leads"),
    ("get", "/leads/{}"),
    ("patch", "/leads/{}"),
    ("get", "/leads/{}/activities"),
    ("post", "/leads/{}/activities"),
    ("post", "/leads/{}/convert"),
}
PROPOSED_ADDITIONS = {
    ("get", "/me"),
    ("get", "/admin/roles"),
    ("get", "/admin/employees"),
    ("post", "/admin/employees"),
    ("get", "/admin/employees/{}"),
    ("patch", "/admin/employees/{}"),
    ("post", "/admin/employees/{}/role-assignments"),
    ("delete", "/admin/employees/{}/role-assignments/{}"),
    ("get", "/admin/scope-targets"),
    # Phase 2 - CRM
    ("get", "/lead-sources"),
    ("get", "/territories"),
    ("post", "/territories"),
    ("get", "/lead-assignees"),
    ("get", "/organisations/{}/360"),
    ("get", "/organisations/{}/addresses"),
    ("post", "/organisations/{}/addresses"),
    ("patch", "/contacts/{}"),
    ("post", "/leads/{}/duplicate-matches/{}/resolve"),
    ("post", "/leads/{}/duplicate-check"),
}


@pytest.fixture(scope="module")
def spec() -> dict[str, Any]:
    return yaml.safe_load(Path(SPEC_PATH).read_text())


def validator(spec: dict[str, Any], schema_name: str) -> Draft202012Validator:
    root = {"components": spec["components"], "$ref": f"#/components/schemas/{schema_name}"}
    return Draft202012Validator(root)


def operations(paths: dict[str, Any]) -> set[tuple[str, str]]:
    methods = {"get", "post", "put", "patch", "delete"}
    return {
        (m, re.sub(r"\{[^}]+\}", "{}", p))
        for p, item in paths.items()
        for m in item
        if m in methods
    }


def test_route_inventory(client: TestClient, spec: dict[str, Any]) -> None:
    implemented = {
        (m, p.removeprefix("/api/v1"))
        for m, p in operations(client.get("/api/v1/openapi.json").json()["paths"])
    }
    assert operations(spec["paths"]) >= IMPLEMENTED_FROM_SPEC
    assert implemented == IMPLEMENTED_FROM_SPEC | PROPOSED_ADDITIONS
    # Nothing outside the agreed set slips in undocumented.
    assert not PROPOSED_ADDITIONS & operations(spec["paths"])


def test_health_matches_spec(client: TestClient, spec: dict[str, Any]) -> None:
    for path in ("/api/v1/health", "/api/v1/ready"):
        validator(spec, "Health").validate(client.get(path).json())


def test_error_matches_spec(client: TestClient, spec: dict[str, Any]) -> None:
    validator(spec, "Error").validate(client.get("/api/v1/me").json())
    validator(spec, "ValidationError").validate(
        client.get("/api/v1/admin/audit-events", params={"page": 0}).json()
    )


def test_audit_page_matches_spec(client: TestClient, seed: Seeder, spec: dict[str, Any]) -> None:
    seed.employee("ADMIN", roles=("super_admin",))
    client.post(
        "/api/v1/admin/employees",
        json={"full_name": "Contract Test"},
        headers={**as_employee("ADMIN"), "Idempotency-Key": uuid.uuid4().hex},
    )
    body = client.get("/api/v1/admin/audit-events", headers=as_employee("ADMIN")).json()
    assert body["items"]
    validator(spec, "AuditEventPage").validate(body)


def test_crm_responses_match_spec(client: TestClient, seed: Seeder, spec: dict[str, Any]) -> None:
    seed.employee("MGR", roles=("sales_manager",))
    mgr = as_employee("MGR")

    def post(path: str, body: dict[str, Any]) -> Any:
        response = client.post(
            f"/api/v1{path}", json=body, headers={**mgr, "Idempotency-Key": uuid.uuid4().hex}
        )
        assert response.status_code in (200, 201), response.text
        return response.json()

    org = post("/organisations", {"name": "Contract Test Co", "organisation_type": "dealer"})
    validator(spec, "Organisation").validate(org)
    validator(spec, "OrganisationPage").validate(
        client.get("/api/v1/organisations", headers=mgr).json()
    )
    validator(spec, "Contact").validate(
        post(f"/organisations/{org['id']}/contacts", {"name": "Contract Contact"})
    )
    validator(spec, "ContactList").validate(
        client.get(f"/api/v1/organisations/{org['id']}/contacts", headers=mgr).json()
    )
    captured = post("/leads", {"name": "Contract Lead", "phone": "9000000999", "source": "manual"})
    validator(spec, "LeadCaptureResult").validate(captured)
    lead_id = captured["lead"]["id"]
    validator(spec, "Lead").validate(client.get(f"/api/v1/leads/{lead_id}", headers=mgr).json())
    validator(spec, "LeadPage").validate(client.get("/api/v1/leads", headers=mgr).json())
    activity = post(
        f"/leads/{lead_id}/activities",
        {"activity_type": "call", "occurred_at": datetime.now(UTC).isoformat()},
    )
    validator(spec, "Activity").validate(activity)
    validator(spec, "ActivityList").validate(
        client.get(f"/api/v1/leads/{lead_id}/activities", headers=mgr).json()
    )
    client.patch(f"/api/v1/leads/{lead_id}", json={"status": "qualified"}, headers=mgr)
    result = post(f"/leads/{lead_id}/convert", {"existing_organisation_id": org["id"]})
    validator(spec, "LeadConvertResult").validate(result)
