"""Customer accounts, contacts, addresses and reference data. Fictional test data only."""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient

from conftest import Seeder, as_employee, idem_key

MGR = as_employee("MGR")
EXEC1 = as_employee("EXEC1")
API = "/api/v1"


@pytest.fixture
def people(seed: Seeder) -> dict[str, uuid.UUID]:
    return {
        "MGR": seed.employee("MGR", roles=("sales_manager",)),
        "EXEC1": seed.employee(
            "EXEC1", roles=("sales_executive",), scope=("assigned_records", None)
        ),
    }


def create_org(
    client: TestClient, who: dict[str, str] = MGR, query: str = "", **overrides: Any
) -> Any:
    body = {
        "name": "Test Bio Inputs",
        "organisation_type": "distributor",
        "phone": "9000000100",
        **overrides,
    }
    return client.post(
        f"{API}/organisations{query}", json=body, headers={**who, "Idempotency-Key": idem_key()}
    )


def test_create_and_search(client: TestClient, seed: Seeder, people: dict[str, uuid.UUID]) -> None:
    response = create_org(client, roles=["distributor", "customer"], gstin="24aaact9999c1z5")
    assert response.status_code == 201, response.text
    org = response.json()
    assert org["roles"] == ["customer", "distributor"] and org["gstin"] == "24AAACT9999C1Z5"
    assert org["status"] == "active" and org["version"] == 1
    for q in ("bio inputs", "+91 90000 00100", "24aaact9999c1z5"):
        found = client.get(f"{API}/organisations", params={"q": q}, headers=MGR).json()
        assert [o["id"] for o in found["items"]] == [org["id"]], q
    assert len(seed.audit_rows(table_name="organisations", action="insert")) == 1


def test_invalid_gstin_and_unknown_type_are_422(
    client: TestClient, people: dict[str, uuid.UUID]
) -> None:
    assert create_org(client, gstin="NOT-A-GSTIN").status_code == 422
    assert create_org(client, organisation_type="alien").status_code == 422


def test_duplicate_account_needs_acknowledgement(
    client: TestClient, seed: Seeder, people: dict[str, uuid.UUID]
) -> None:
    first = create_org(client).json()
    response = create_org(client, name="Another Name", phone="+91-90000-00100")
    assert response.status_code == 409 and response.json()["code"] == "POSSIBLE_DUPLICATE"
    assert response.json()["details"]["possible_matches"][0]["organisation_id"] == first["id"]
    forced = create_org(
        client, query="?acknowledge_duplicates=true", name="Another Name", phone="9000000100"
    )
    assert forced.status_code == 201
    overrides = seed.audit_rows(table_name="organisations", action="access")
    assert len(overrides) == 1 and "acknowledged" in overrides[0].reason


def test_update_cannot_take_another_accounts_phone(
    client: TestClient, people: dict[str, uuid.UUID]
) -> None:
    create_org(client)
    other = create_org(client, name="Second Test Co", phone="9000000200").json()
    response = client.patch(
        f"{API}/organisations/{other['id']}", json={"phone": "9000000100"}, headers=MGR
    )
    assert response.status_code == 409


def test_update_with_if_match_and_status_audit(
    client: TestClient, seed: Seeder, people: dict[str, uuid.UUID]
) -> None:
    org = create_org(client).json()
    url = f"{API}/organisations/{org['id']}"
    updated = client.patch(url, json={"status": "on_hold"}, headers={**MGR, "If-Match": '"1"'})
    assert updated.status_code == 200 and updated.json()["version"] == 2
    assert (
        client.patch(url, json={"notes": "x"}, headers={**MGR, "If-Match": '"1"'}).status_code
        == 412
    )
    assert seed.audit_rows(table_name="organisations", action="status_change")


def test_executive_sees_only_accounts_they_own(
    client: TestClient, people: dict[str, uuid.UUID]
) -> None:
    theirs = create_org(client, EXEC1).json()
    create_org(client, name="Manager Test Co", phone="9000000300")
    listing = client.get(f"{API}/organisations", headers=EXEC1).json()
    assert [o["id"] for o in listing["items"]] == [theirs["id"]]
    assert theirs["owner"]["full_name"] == "Test EXEC1"
    # Only lead-assigners may change the account owner.
    response = client.patch(
        f"{API}/organisations/{theirs['id']}", json={"owner_id": str(people["MGR"])}, headers=EXEC1
    )
    assert response.status_code == 403


def test_one_primary_contact(client: TestClient, people: dict[str, uuid.UUID]) -> None:
    org = create_org(client).json()
    url = f"{API}/organisations/{org['id']}/contacts"
    first = client.post(
        url, json={"name": "First Contact", "preferred_language": "gu"}, headers=MGR
    ).json()
    assert first["is_primary"] is True  # the first contact becomes primary
    second = client.post(
        url, json={"name": "Second Contact", "is_primary": True}, headers=MGR
    ).json()
    contacts = {c["id"]: c for c in client.get(url, headers=MGR).json()["items"]}
    assert contacts[second["id"]]["is_primary"] and not contacts[first["id"]]["is_primary"]
    response = client.patch(f"{API}/contacts/{first['id']}", json={"is_primary": True}, headers=MGR)
    assert response.status_code == 200 and response.json()["is_primary"]
    contacts = {c["id"]: c for c in client.get(url, headers=MGR).json()["items"]}
    assert not contacts[second["id"]]["is_primary"]
    assert (
        client.post(url, json={"name": "X", "preferred_language": "fr"}, headers=MGR).status_code
        == 422
    )


def test_addresses_keep_one_default_per_type(
    client: TestClient, people: dict[str, uuid.UUID]
) -> None:
    org = create_org(client).json()
    url = f"{API}/organisations/{org['id']}/addresses"
    base = {"address_type": "delivery", "line1": "Plot 1, Test Estate", "district": "Test District"}
    first = client.post(url, json={**base, "is_default": True}, headers=MGR).json()
    client.post(url, json={**base, "line1": "Plot 2", "is_default": True}, headers=MGR)
    items = client.get(url, headers=MGR).json()["items"]
    assert sum(a["is_default"] for a in items) == 1
    assert next(a for a in items if a["id"] == first["id"])["is_default"] is False
    assert (
        client.post(url, json={**base, "gst_state_code": "Gujarat"}, headers=MGR).status_code == 422
    )


def test_reference_data(client: TestClient, seed: Seeder, people: dict[str, uuid.UUID]) -> None:
    sources = client.get(f"{API}/lead-sources", headers=EXEC1).json()["items"]
    assert {
        "website",
        "whatsapp",
        "facebook",
        "phone",
        "exhibition",
        "referral",
        "dealer",
        "email",
    } <= {s["code"] for s in sources}
    seed.employee("ADMIN", roles=("super_admin",))
    admin = as_employee("ADMIN")
    state = client.post(
        f"{API}/territories",
        json={"name": "Test State", "territory_type": "state"},
        headers={**admin, "Idempotency-Key": idem_key()},
    )
    assert state.status_code == 201
    assert (
        client.post(
            f"{API}/territories",
            json={"name": "Nope", "territory_type": "state"},
            headers={**MGR, "Idempotency-Key": idem_key()},
        ).status_code
        == 403
    )
    names = [t["name"] for t in client.get(f"{API}/territories", headers=EXEC1).json()["items"]]
    assert names == ["Test State"]
    auditor = seed.employee("AUD", roles=("auditor",))
    assignees = client.get(f"{API}/lead-assignees", headers=MGR).json()["items"]
    codes = {a["employee_code"] for a in assignees}
    assert {"MGR", "EXEC1"} <= codes and "AUD" not in codes  # read-only roles cannot own leads
    org = create_org(client).json()
    response = client.patch(
        f"{API}/organisations/{org['id']}", json={"owner_id": str(auditor)}, headers=MGR
    )
    assert response.status_code == 422
    assert client.get(f"{API}/lead-assignees", headers=EXEC1).status_code == 403
