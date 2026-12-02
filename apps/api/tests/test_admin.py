"""Employee/role administration: permissions, audit, idempotency and optimistic concurrency."""

from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from conftest import Seeder, as_employee, idem_key

ADMIN = as_employee("ADMIN")


@pytest.fixture
def admin(seed: Seeder) -> uuid.UUID:
    return seed.employee("ADMIN", roles=("super_admin",))


def create_employee(client: TestClient, key: str | None = None, **body: object) -> object:
    payload = {"full_name": "Asha Patel (test)", "employee_code": "T-001", **body}
    return client.post(
        "/api/v1/admin/employees",
        json=payload,
        headers={**ADMIN, "Idempotency-Key": key or idem_key()},
    )


# --- authorisation --------------------------------------------------------------


def test_permission_denied_is_403_and_audited(client: TestClient, seed: Seeder) -> None:
    seed.employee("SALES", roles=("sales_executive",))
    response = client.get("/api/v1/admin/employees", headers=as_employee("SALES"))
    assert response.status_code == 403
    denials = seed.audit_rows(action="deny")
    assert len(denials) == 1 and "admin.employees.read" in denials[0].reason


def test_territory_scoped_grant_cannot_use_company_admin(client: TestClient, seed: Seeder) -> None:
    territory = seed.territory()
    seed.employee("AUD-T", roles=("auditor",), scope=("territory", territory))
    response = client.get("/api/v1/admin/audit-events", headers=as_employee("AUD-T"))
    assert response.status_code == 403


def test_auditor_can_read_but_not_manage(client: TestClient, seed: Seeder) -> None:
    seed.employee("AUD", roles=("auditor",))
    headers = as_employee("AUD")
    assert client.get("/api/v1/admin/employees", headers=headers).status_code == 200
    response = client.post(
        "/api/v1/admin/employees",
        json={"full_name": "X"},
        headers={**headers, "Idempotency-Key": idem_key()},
    )
    assert response.status_code == 403


# --- create + idempotency ---------------------------------------------------------


def test_create_employee_is_audited_with_request_id(
    client: TestClient, seed: Seeder, admin: uuid.UUID
) -> None:
    response = create_employee(client)
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["row_version"] == 1
    assert response.headers["ETag"] == '"1"'
    assert response.headers["Location"].endswith(body["id"])

    rows = seed.audit_rows(action="insert", table_name="employees")
    assert len(rows) == 1
    assert rows[0].actor_employee_id == admin
    assert str(rows[0].record_id) == body["id"]
    assert str(rows[0].correlation_id) == response.headers["X-Request-ID"]
    assert rows[0].new_values["employee_code"] == "T-001"


def test_idempotent_retry_creates_one_record(
    client: TestClient, seed: Seeder, admin: uuid.UUID
) -> None:
    key = idem_key()
    first = create_employee(client, key)
    second = create_employee(client, key)
    assert first.status_code == second.status_code == 201
    assert first.json()["id"] == second.json()["id"]
    assert second.headers["Idempotent-Replayed"] == "true"
    assert len(seed.audit_rows(action="insert", table_name="employees")) == 1


def test_idempotency_key_reuse_with_different_body_is_409(
    client: TestClient, admin: uuid.UUID
) -> None:
    key = idem_key()
    assert create_employee(client, key).status_code == 201
    response = create_employee(client, key, full_name="Someone Else")
    assert response.status_code == 409
    assert response.json()["code"] == "IDEMPOTENCY_KEY_REUSED"


def test_concurrent_retries_create_one_record(
    client: TestClient, seed: Seeder, admin: uuid.UUID
) -> None:
    key = idem_key()
    with ThreadPoolExecutor(max_workers=4) as pool:
        responses = list(pool.map(lambda _: create_employee(client, key), range(4)))
    assert {r.status_code for r in responses} == {201}
    assert len({r.json()["id"] for r in responses}) == 1
    assert len(seed.audit_rows(action="insert", table_name="employees")) == 1


def test_missing_idempotency_key_is_422(client: TestClient, admin: uuid.UUID) -> None:
    response = client.post("/api/v1/admin/employees", json={"full_name": "X"}, headers=ADMIN)
    assert response.status_code == 422
    assert any(e["field"] == "header.Idempotency-Key" for e in response.json()["field_errors"])


def test_unknown_fields_are_rejected(client: TestClient, admin: uuid.UUID) -> None:
    response = create_employee(client, row_version=99, employment_status="active")
    assert response.status_code == 422
    fields = {e["field"] for e in response.json()["field_errors"]}
    assert {"row_version", "employment_status"} <= fields


def test_duplicate_employee_code_is_409(client: TestClient, admin: uuid.UUID) -> None:
    assert create_employee(client).status_code == 201
    response = create_employee(client)
    assert response.status_code == 409
    assert response.json()["details"]["field"] == "employee_code"


def test_idp_pair_must_be_complete(client: TestClient, admin: uuid.UUID) -> None:
    response = create_employee(client, idp_subject="abc")
    assert response.status_code == 422


# --- update + optimistic concurrency ----------------------------------------------


def test_patch_with_if_match(client: TestClient, seed: Seeder, admin: uuid.UUID) -> None:
    employee_id = create_employee(client).json()["id"]
    url = f"/api/v1/admin/employees/{employee_id}"

    ok = client.patch(url, json={"phone": "+91 00000 00000"}, headers={**ADMIN, "If-Match": '"1"'})
    assert ok.status_code == 200, ok.text
    assert ok.json()["row_version"] == 2
    assert ok.headers["ETag"] == '"2"'
    assert ok.json()["updated_at"] > ok.json()["created_at"]

    stale = client.patch(url, json={"phone": "x"}, headers={**ADMIN, "If-Match": '"1"'})
    assert stale.status_code == 412
    assert stale.json()["details"]["current_etag"] == '"2"'

    updates = seed.audit_rows(action="update", table_name="employees")
    assert len(updates) == 1
    assert updates[0].old_values == {"phone": None}
    assert updates[0].new_values == {"phone": "+91 00000 00000"}


def test_cannot_deactivate_self(client: TestClient, admin: uuid.UUID) -> None:
    response = client.patch(
        f"/api/v1/admin/employees/{admin}", json={"employment_status": "exited"}, headers=ADMIN
    )
    assert response.status_code == 409
    assert response.json()["code"] == "SELF_DEACTIVATION"


def test_get_unknown_employee_is_404(client: TestClient, admin: uuid.UUID) -> None:
    response = client.get(f"/api/v1/admin/employees/{uuid.uuid4()}", headers=ADMIN)
    assert response.status_code == 404


# --- role assignment --------------------------------------------------------------


def assign(
    client: TestClient, employee_id: str, headers: dict[str, str] = ADMIN, **body: object
) -> object:
    return client.post(
        f"/api/v1/admin/employees/{employee_id}/role-assignments",
        json=body,
        headers={**headers, "Idempotency-Key": idem_key()},
    )


def test_assign_and_revoke_role_audited(client: TestClient, seed: Seeder, admin: uuid.UUID) -> None:
    employee_id = create_employee(client).json()["id"]
    territory = seed.territory()
    response = assign(
        client,
        employee_id,
        role_code="sales_executive",
        scope_type="territory",
        scope_id=str(territory),
    )
    assert response.status_code == 201, response.text
    assignment = response.json()
    assert assignment["role_code"] == "sales_executive"
    assert assignment["granted_by"] == str(admin)

    # The new grant takes effect on the employee's next request.
    me = client.get("/api/v1/me", headers=as_employee("T-001")).json()
    assert me["grants"][0]["scope_type"] == "territory"

    revoke = client.delete(
        f"/api/v1/admin/employees/{employee_id}/role-assignments/{assignment['id']}", headers=ADMIN
    )
    assert revoke.status_code == 204
    actions = [r.action for r in seed.audit_rows(table_name="employee_roles")]
    assert actions == ["insert", "delete"]


def test_duplicate_grant_is_409(client: TestClient, admin: uuid.UUID) -> None:
    employee_id = create_employee(client).json()["id"]
    assert assign(client, employee_id, role_code="auditor").status_code == 201
    response = assign(client, employee_id, role_code="auditor")
    assert response.status_code == 409
    assert response.json()["code"] == "DUPLICATE_GRANT"


def test_scope_must_reference_existing_record(client: TestClient, admin: uuid.UUID) -> None:
    employee_id = create_employee(client).json()["id"]
    response = assign(
        client,
        employee_id,
        role_code="warehouse_operator",
        scope_type="facility",
        scope_id=str(uuid.uuid4()),
    )
    assert response.status_code == 422


def test_scope_id_required_for_territory(client: TestClient, admin: uuid.UUID) -> None:
    employee_id = create_employee(client).json()["id"]
    assert (
        assign(client, employee_id, role_code="auditor", scope_type="territory").status_code == 422
    )


def test_non_super_admin_cannot_grant_super_admin(client: TestClient, seed: Seeder) -> None:
    seed.employee("HR", roles=())
    # A role with admin.roles.assign but not super_admin: grant permission via a custom role.
    with seed.engine.begin() as conn:
        conn.exec_driver_sql(
            "INSERT INTO security.roles (code, name) VALUES ('role_admin', 'Role Admin');"
            "INSERT INTO security.role_permissions (role_id, permission_id) "
            "SELECT r.id, p.id FROM security.roles r, security.permissions p "
            "WHERE r.code = 'role_admin' AND p.code = 'admin.roles.assign';"
            "INSERT INTO security.employee_roles (employee_id, role_id, scope_type) "
            "SELECT e.id, r.id, 'company' FROM core.employees e, security.roles r "
            "WHERE e.employee_code = 'HR' AND r.code = 'role_admin';"
        )
    target = seed.employee("TARGET")
    response = assign(client, str(target), headers=as_employee("HR"), role_code="super_admin")
    assert response.status_code == 403
    assert response.json()["code"] == "PRIVILEGE_ESCALATION"


def test_cannot_revoke_last_super_admin(client: TestClient, admin: uuid.UUID) -> None:
    detail = client.get(f"/api/v1/admin/employees/{admin}", headers=ADMIN).json()
    assignment_id = detail["role_assignments"][0]["id"]
    response = client.delete(
        f"/api/v1/admin/employees/{admin}/role-assignments/{assignment_id}", headers=ADMIN
    )
    assert response.status_code == 409
    assert response.json()["code"] == "LAST_SUPER_ADMIN"


# --- audit search -----------------------------------------------------------------


def test_audit_search_filters_and_paginates(client: TestClient, admin: uuid.UUID) -> None:
    employee_id = create_employee(client).json()["id"]
    assign(client, employee_id, role_code="auditor")
    response = client.get(
        "/api/v1/admin/audit-events",
        params={"entity_type": "core.employees", "entity_id": employee_id, "page_size": 1},
        headers=ADMIN,
    )
    assert response.status_code == 200
    body = response.json()
    assert body["meta"] == {"page": 1, "page_size": 1, "total": 1, "has_more": False}
    event = body["items"][0]
    assert event["action"] == "insert" and event["actor_id"] == str(admin)

    too_big = client.get("/api/v1/admin/audit-events", params={"page_size": 101}, headers=ADMIN)
    assert too_big.status_code == 422


def test_roles_listing(client: TestClient, admin: uuid.UUID) -> None:
    body = client.get("/api/v1/admin/roles", headers=ADMIN).json()
    auditor = next(r for r in body["items"] if r["code"] == "auditor")
    assert "audit.read" in auditor["permissions"]
    assert "admin.roles.assign" not in auditor["permissions"]


def test_scope_targets_feed_scoped_grants(
    client: TestClient, seed: Seeder, admin: uuid.UUID
) -> None:
    state = seed.territory("Test State")
    district = seed.territory("Test District", parent=state, kind="district")
    targets = client.get("/api/v1/admin/scope-targets", headers=ADMIN)
    assert targets.status_code == 200
    territories = {t["name"]: t for t in targets.json()["territories"]}
    assert territories["Test District"]["parent_id"] == str(state)
    assert territories["Test District"]["kind"] == "district"
    assert {"departments", "facilities"} <= targets.json().keys()

    employee_id = create_employee(client).json()["id"]  # type: ignore[attr-defined]
    url = f"/api/v1/admin/employees/{employee_id}/role-assignments"
    for scope in (
        {"scope_type": "territory", "scope_id": str(district)},
        {"scope_type": "assigned_records"},
    ):
        granted = client.post(
            url,
            json={"role_code": "sales_executive", **scope},
            headers={**ADMIN, "Idempotency-Key": idem_key()},
        )
        assert granted.status_code == 201, granted.text
    seed.employee("SALES", roles=("sales_executive",))
    assert (
        client.get("/api/v1/admin/scope-targets", headers=as_employee("SALES")).status_code == 403
    )
