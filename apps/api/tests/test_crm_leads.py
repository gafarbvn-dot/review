"""Lead-to-customer workflow (build prompt 8A; phase 2 exit condition).

All names, numbers and companies here are fictional test data.
"""

from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from conftest import Seeder, as_employee, idem_key

MGR = as_employee("MGR")
EXEC1 = as_employee("EXEC1")
EXEC2 = as_employee("EXEC2")
API = "/api/v1"


@pytest.fixture
def people(seed: Seeder) -> dict[str, uuid.UUID]:
    return {
        "MGR": seed.employee("MGR", roles=("sales_manager",)),
        "EXEC1": seed.employee(
            "EXEC1", roles=("sales_executive",), scope=("assigned_records", None)
        ),
        "EXEC2": seed.employee(
            "EXEC2", roles=("sales_executive",), scope=("assigned_records", None)
        ),
    }


def capture(
    client: TestClient, who: dict[str, str], key: str | None = None, **overrides: Any
) -> Any:
    body = {"name": "Test Farmer One", "phone": "+91 90000 00001", "source": "phone", **overrides}
    return client.post(
        f"{API}/leads", json=body, headers={**who, "Idempotency-Key": key or idem_key()}
    )


def patch_lead(client: TestClient, who: dict[str, str], lead_id: str, **body: Any) -> Any:
    return client.patch(f"{API}/leads/{lead_id}", json=body, headers=who)


def qualify(client: TestClient, who: dict[str, str], lead_id: str) -> None:
    assert patch_lead(client, who, lead_id, status="qualified").status_code == 200


def convert(
    client: TestClient, who: dict[str, str], lead_id: str, key: str | None = None, **body: Any
) -> Any:
    return client.post(
        f"{API}/leads/{lead_id}/convert",
        json=body,
        headers={**who, "Idempotency-Key": key or idem_key()},
    )


NEW_ORG = {
    "create_organisation": {"name": "Test Agro Traders", "organisation_type": "dealer"},
    "primary_contact": {"name": "Test Farmer One", "phone": "9000000001"},
}


# --- capture ------------------------------------------------------------------------------
def test_capture_numbers_and_audits_a_new_lead(
    client: TestClient, seed: Seeder, people: dict[str, uuid.UUID]
) -> None:
    response = capture(client, MGR, crop_interest=["cotton", " ", "groundnut"])
    assert response.status_code == 201, response.text
    body = response.json()
    lead = body["lead"]
    assert body["duplicate_check"] == "new_record"
    assert body["possible_matches"] == []
    assert lead["lead_number"].startswith("LD/") and lead["lead_number"].endswith("/000001")
    assert lead["status"] == "new" and "owner_id" not in lead
    assert lead["source"] == "phone" and lead["crop_interest"] == ["cotton", "groundnut"]
    assert response.headers["Location"] == f"/api/v1/leads/{lead['id']}"
    assert len(seed.audit_rows(table_name="leads", action="insert")) == 1


def test_capture_requires_phone_or_email_and_known_source(
    client: TestClient, people: dict[str, uuid.UUID]
) -> None:
    assert capture(client, MGR, phone=None).status_code == 422
    response = capture(client, MGR, source="carrier-pigeon")
    assert response.status_code == 422 and response.json()["details"]["field"] == "source"


def test_capture_retry_replays_without_consuming_a_number(
    client: TestClient, seed: Seeder, people: dict[str, uuid.UUID]
) -> None:
    key = idem_key()
    first, second = capture(client, MGR, key), capture(client, MGR, key)
    assert first.json() == second.json()
    assert second.headers["Idempotent-Replayed"] == "true"
    assert seed.scalar("SELECT count(*) FROM crm.leads") == 1
    assert capture(client, MGR, phone="9000000002").json()["lead"]["lead_number"].endswith("000002")


def test_executive_owns_what_they_capture_and_cannot_assign_others(
    client: TestClient, people: dict[str, uuid.UUID]
) -> None:
    lead = capture(client, EXEC1).json()["lead"]
    assert lead["owner_id"] == str(people["EXEC1"]) and lead["status"] == "assigned"
    response = capture(client, EXEC1, phone="9000000003", owner_id=str(people["EXEC2"]))
    assert response.status_code == 403


def test_manager_can_assign_on_capture(client: TestClient, people: dict[str, uuid.UUID]) -> None:
    lead = capture(client, MGR, owner_id=str(people["EXEC2"])).json()["lead"]
    assert lead["owner"]["full_name"] == "Test EXEC2" and lead["status"] == "assigned"


# --- duplicate detection --------------------------------------------------------------------
def test_same_phone_in_another_format_is_a_possible_duplicate(
    client: TestClient, people: dict[str, uuid.UUID]
) -> None:
    first = capture(client, MGR).json()["lead"]
    body = capture(client, MGR, name="Someone Else", phone="09000000001").json()
    assert body["duplicate_check"] == "possible_duplicate"
    assert body["possible_matches"] == [
        {
            "lead_id": first["id"],
            "match_reason": "phone",
            "label": f"{first['lead_number']} · Test Farmer One",
        }
    ]
    detail = client.get(f"{API}/leads/{body['lead']['id']}", headers=MGR).json()
    assert detail["duplicate_check"] == "possible_duplicate"
    assert detail["possible_matches"][0]["status"] == "pending"


def test_existing_customer_contact_and_gstin_are_matched(
    client: TestClient, people: dict[str, uuid.UUID]
) -> None:
    org = client.post(
        f"{API}/organisations",
        json={
            "name": "Test Krishi Kendra Pvt Ltd",
            "organisation_type": "retailer",
            "gstin": "24AAACT1234C1Z5",
        },
        headers={**MGR, "Idempotency-Key": idem_key()},
    ).json()
    client.post(
        f"{API}/organisations/{org['id']}/contacts",
        json={"name": "Owner", "whatsapp": "+91 90000 00009"},
        headers=MGR,
    )
    by_phone = capture(client, MGR, phone="9000000009").json()
    assert by_phone["possible_matches"][0]["organisation_id"] == org["id"]
    assert by_phone["possible_matches"][0]["match_reason"] == "contact_phone"
    by_gstin_and_name = capture(
        client,
        MGR,
        phone="9000000010",
        gstin="24aaact1234c1z5",
        organisation_name="M/s Test Krishi Kendra",
    ).json()
    assert by_gstin_and_name["possible_matches"][0]["match_reason"] == "gstin, organisation_name"


def test_concurrent_captures_of_one_phone_flag_each_other(
    client: TestClient, seed: Seeder, people: dict[str, uuid.UUID]
) -> None:
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda _: capture(client, MGR).json(), range(4)))
    checks = sorted(r["duplicate_check"] for r in results)
    # Exactly one capture saw no match; every later one saw the earlier ones.
    assert checks == [
        "new_record",
        "possible_duplicate",
        "possible_duplicate",
        "possible_duplicate",
    ]
    numbers = {r["lead"]["lead_number"] for r in results}
    assert len(numbers) == 4


def test_only_reviewers_resolve_and_confirming_a_lead_closes_it_as_duplicate(
    client: TestClient, people: dict[str, uuid.UUID]
) -> None:
    first = capture(client, EXEC1).json()["lead"]
    second = capture(client, EXEC1, phone="9000000001").json()["lead"]
    match_id = client.get(f"{API}/leads/{second['id']}", headers=EXEC1).json()["possible_matches"][
        0
    ]["id"]
    url = f"{API}/leads/{second['id']}/duplicate-matches/{match_id}/resolve"
    assert client.post(url, json={"decision": "confirmed"}, headers=EXEC1).status_code == 403
    response = client.post(url, json={"decision": "confirmed", "note": "same caller"}, headers=MGR)
    assert response.status_code == 200
    detail = response.json()
    assert detail["status"] == "junk"
    assert detail["lost_reason"] == f"Duplicate of {first['lead_number']}"
    assert detail["duplicate_check"] == "reviewed"
    assert detail["possible_matches"][0]["resolved_by"]["full_name"] == "Test MGR"
    assert client.post(url, json={"decision": "dismissed"}, headers=MGR).status_code == 409


# --- record scope -----------------------------------------------------------------------------
def test_executives_only_see_their_own_leads(
    client: TestClient, people: dict[str, uuid.UUID]
) -> None:
    mine = capture(client, EXEC1).json()["lead"]
    capture(client, EXEC2, phone="9000000002")
    listing = client.get(f"{API}/leads", headers=EXEC1).json()
    assert [lead["id"] for lead in listing["items"]] == [mine["id"]]
    assert client.get(f"{API}/leads/{mine['id']}", headers=EXEC2).status_code == 404
    assert patch_lead(client, EXEC2, mine["id"], priority="high").status_code == 404
    assert client.get(f"{API}/leads", headers=MGR).json()["meta"]["total"] == 2


def test_territory_scope_includes_child_territories(
    client: TestClient, seed: Seeder, people: dict[str, uuid.UUID]
) -> None:
    state = seed.territory("Test State")
    district = seed.territory("Test District", parent=state, kind="district")
    other = seed.territory("Other State")
    seed.employee("AREA", roles=("sales_executive",), scope=("territory", state))
    inside = capture(client, MGR, territory_id=str(district)).json()["lead"]
    capture(client, MGR, phone="9000000002", territory_id=str(other))
    items = client.get(f"{API}/leads", headers=as_employee("AREA")).json()["items"]
    assert [lead["id"] for lead in items] == [inside["id"]]


def test_unauthorised_roles_get_403(
    client: TestClient, seed: Seeder, people: dict[str, uuid.UUID]
) -> None:
    seed.employee("WH", roles=("warehouse_operator",))
    assert client.get(f"{API}/leads", headers=as_employee("WH")).status_code == 403
    assert capture(client, as_employee("WH")).status_code == 403


# --- status, follow-up and activities ---------------------------------------------------------
def test_status_rules(client: TestClient, people: dict[str, uuid.UUID]) -> None:
    lead = capture(client, MGR).json()["lead"]
    assert patch_lead(client, MGR, lead["id"], status="assigned").status_code == 422
    response = patch_lead(client, MGR, lead["id"], status="lost")
    assert response.status_code == 422 and response.json()["details"]["field"] == "lost_reason"
    assert (
        patch_lead(
            client, MGR, lead["id"], status="lost", lost_reason="Bought elsewhere"
        ).status_code
        == 200
    )
    response = patch_lead(client, MGR, lead["id"], status="qualified")
    assert response.status_code == 409 and response.json()["details"]["allowed"] == ["contacted"]
    reopened = patch_lead(client, MGR, lead["id"], status="contacted").json()
    assert reopened["status"] == "contacted" and "lost_reason" not in reopened


def test_assignment_and_claiming(client: TestClient, people: dict[str, uuid.UUID]) -> None:
    lead = capture(client, MGR).json()["lead"]
    assigned = patch_lead(client, MGR, lead["id"], owner_id=str(people["EXEC1"])).json()
    assert assigned["status"] == "assigned" and assigned["owner"]["full_name"] == "Test EXEC1"
    # The new owner sees it; another executive cannot take it over.
    assert client.get(f"{API}/leads/{lead['id']}", headers=EXEC1).status_code == 200
    assert patch_lead(client, EXEC1, lead["id"], owner_id=str(people["EXEC2"])).status_code == 403


def test_if_match_prevents_lost_updates(client: TestClient, people: dict[str, uuid.UUID]) -> None:
    lead = capture(client, MGR).json()["lead"]
    etag = client.get(f"{API}/leads/{lead['id']}", headers=MGR).headers["ETag"]
    assert (
        client.patch(
            f"{API}/leads/{lead['id']}",
            json={"priority": "high"},
            headers={**MGR, "If-Match": etag},
        ).status_code
        == 200
    )
    stale = client.patch(
        f"{API}/leads/{lead['id']}", json={"priority": "low"}, headers={**MGR, "If-Match": etag}
    )
    assert stale.status_code == 412


def test_activity_sets_follow_up_and_feeds_the_queue(
    client: TestClient, people: dict[str, uuid.UUID]
) -> None:
    lead = capture(client, EXEC1).json()["lead"]
    now = datetime.now(UTC)
    follow_up = now + timedelta(days=1)
    response = client.post(
        f"{API}/leads/{lead['id']}/activities",
        json={
            "activity_type": "call",
            "occurred_at": now.isoformat(),
            "outcome": "Interested in samples",
            "next_follow_up_at": follow_up.isoformat(),
        },
        headers=EXEC1,
    )
    assert response.status_code == 201, response.text
    activity = response.json()
    assert activity["subject"] == "Call" and activity["status"] == "completed"
    assert activity["created_by_name"] == "Test EXEC1"
    queue = client.get(
        f"{API}/leads",
        params={
            "due_before": (now + timedelta(days=2)).isoformat(),
            "owner_id": str(people["EXEC1"]),
        },
        headers=EXEC1,
    ).json()
    assert [item["id"] for item in queue["items"]] == [lead["id"]]
    not_yet = client.get(
        f"{API}/leads", params={"due_before": now.isoformat()}, headers=EXEC1
    ).json()
    assert not_yet["items"] == []
    timeline = client.get(f"{API}/leads/{lead['id']}/activities", headers=EXEC1).json()["items"]
    assert [a["id"] for a in timeline] == [activity["id"]]


def test_activity_in_the_future_is_rejected(
    client: TestClient, people: dict[str, uuid.UUID]
) -> None:
    lead = capture(client, MGR).json()["lead"]
    response = client.post(
        f"{API}/leads/{lead['id']}/activities",
        json={
            "activity_type": "visit",
            "occurred_at": (datetime.now(UTC) + timedelta(days=1)).isoformat(),
        },
        headers=MGR,
    )
    assert response.status_code == 422


# --- conversion ----------------------------------------------------------------------------------
def test_conversion_requires_qualification_and_review(
    client: TestClient, people: dict[str, uuid.UUID]
) -> None:
    capture(client, MGR)
    lead = capture(client, MGR, phone="9000000001").json()["lead"]
    assert convert(client, MGR, lead["id"], **NEW_ORG).json()["code"] == "LEAD_NOT_QUALIFIED"
    qualify(client, MGR, lead["id"])
    assert convert(client, MGR, lead["id"], **NEW_ORG).json()["code"] == "DUPLICATE_REVIEW_PENDING"


def test_convert_to_new_customer_end_to_end(
    client: TestClient, seed: Seeder, people: dict[str, uuid.UUID]
) -> None:
    lead = capture(client, EXEC1).json()["lead"]
    client.post(
        f"{API}/leads/{lead['id']}/activities",
        json={"activity_type": "visit", "occurred_at": datetime.now(UTC).isoformat()},
        headers=EXEC1,
    )
    qualify(client, EXEC1, lead["id"])
    key = idem_key()
    first = convert(client, EXEC1, lead["id"], key, **NEW_ORG)
    assert first.status_code == 200, first.text
    result = first.json()
    assert result["result"] == "created_new"
    # A retry with the same key replays; nothing new is created.
    assert convert(client, EXEC1, lead["id"], key, **NEW_ORG).json() == result
    assert seed.scalar("SELECT count(*) FROM core.organisations") == 1
    assert seed.scalar("SELECT count(*) FROM core.contacts") == 1
    again = convert(client, EXEC1, lead["id"], **NEW_ORG)
    assert again.status_code == 409 and again.json()["code"] == "LEAD_ALREADY_CONVERTED"

    converted = client.get(f"{API}/leads/{lead['id']}", headers=EXEC1).json()
    assert (
        converted["status"] == "converted"
        and converted["organisation_id"] == result["organisation_id"]
    )
    view = client.get(f"{API}/organisations/{result['organisation_id']}/360", headers=EXEC1)
    assert view.status_code == 200
    body = view.json()
    assert body["organisation"]["owner"]["id"] == str(people["EXEC1"])
    assert body["contacts"][0]["is_primary"] is True
    assert [item["id"] for item in body["leads"]] == [lead["id"]]
    assert [a["activity_type"] for a in body["activities"]] == ["visit"]
    assert body["not_yet_available"]
    assert patch_lead(client, MGR, lead["id"], priority="high").json()["code"] == "LEAD_CONVERTED"


def test_conversion_blocks_a_new_account_that_already_exists(
    client: TestClient, seed: Seeder, people: dict[str, uuid.UUID]
) -> None:
    lead = capture(client, MGR, phone="9000000005").json()["lead"]
    qualify(client, MGR, lead["id"])
    # Someone else creates the same business after the lead was captured.
    existing = client.post(
        f"{API}/organisations",
        json={"name": "Test Agro Traders Pvt Ltd", "organisation_type": "dealer"},
        headers={**MGR, "Idempotency-Key": idem_key()},
    ).json()
    response = convert(client, MGR, lead["id"], **NEW_ORG)
    assert response.status_code == 409 and response.json()["code"] == "POSSIBLE_DUPLICATE"
    assert response.json()["details"]["possible_matches"][0]["organisation_id"] == existing["id"]
    assert seed.scalar("SELECT count(*) FROM core.organisations") == 1
    # The match was recorded for review, so the next attempt is blocked until resolved.
    detail = client.get(f"{API}/leads/{lead['id']}", headers=MGR).json()
    assert detail["possible_matches"][0]["status"] == "pending"
    assert convert(client, MGR, lead["id"], **NEW_ORG).json()["code"] == "DUPLICATE_REVIEW_PENDING"
    # After a reviewer dismisses it, a genuinely different business can be created.
    match_id = detail["possible_matches"][0]["id"]
    client.post(
        f"{API}/leads/{lead['id']}/duplicate-matches/{match_id}/resolve",
        json={"decision": "dismissed", "note": "different town"},
        headers=MGR,
    )
    assert convert(client, MGR, lead["id"], **NEW_ORG).json()["result"] == "created_new"


def test_convert_to_confirmed_existing_customer_reuses_contact(
    client: TestClient, seed: Seeder, people: dict[str, uuid.UUID]
) -> None:
    org = client.post(
        f"{API}/organisations",
        json={"name": "Test Dealer Co", "organisation_type": "dealer"},
        headers={**MGR, "Idempotency-Key": idem_key()},
    ).json()
    client.post(
        f"{API}/organisations/{org['id']}/contacts",
        json={"name": "Dealer Owner", "phone": "9000000007"},
        headers=MGR,
    )
    lead = capture(client, EXEC1, phone="+91 9000000007").json()["lead"]
    detail = client.get(f"{API}/leads/{lead['id']}", headers=EXEC1).json()
    match = detail["possible_matches"][0]
    assert match["organisation_id"] == org["id"]
    # The executive cannot open the account (not theirs) ...
    assert client.get(f"{API}/organisations/{org['id']}", headers=EXEC1).status_code == 404
    client.post(
        f"{API}/leads/{lead['id']}/duplicate-matches/{match['id']}/resolve",
        json={"decision": "confirmed"},
        headers=MGR,
    )
    qualify(client, EXEC1, lead["id"])
    # ... but can link the lead to the confirmed match.
    result = convert(client, EXEC1, lead["id"], existing_organisation_id=org["id"]).json()
    assert result["result"] == "linked_existing" and result["organisation_id"] == org["id"]
    assert seed.scalar("SELECT count(*) FROM core.contacts") == 1
    assert seed.scalar("SELECT count(*) FROM core.organisations") == 1


def test_cannot_link_to_an_unrelated_account_outside_scope(
    client: TestClient, people: dict[str, uuid.UUID]
) -> None:
    org = client.post(
        f"{API}/organisations",
        json={"name": "Unrelated Test Co", "organisation_type": "retailer"},
        headers={**MGR, "Idempotency-Key": idem_key()},
    ).json()
    lead = capture(client, EXEC1).json()["lead"]
    qualify(client, EXEC1, lead["id"])
    response = convert(client, EXEC1, lead["id"], existing_organisation_id=org["id"])
    assert response.status_code == 404


def test_convert_request_must_choose_one_route(
    client: TestClient, people: dict[str, uuid.UUID]
) -> None:
    lead = capture(client, MGR).json()["lead"]
    assert convert(client, MGR, lead["id"]).status_code == 422
    assert (
        convert(
            client, MGR, lead["id"], create_organisation=NEW_ORG["create_organisation"]
        ).status_code
        == 422
    )


# --- correcting contact details ----------------------------------------------------------
def test_correcting_a_phone_rematches_duplicates(
    client: TestClient, seed: Seeder, people: dict[str, uuid.UUID]
) -> None:
    first = capture(client, MGR).json()["lead"]
    typo = capture(client, MGR, name="Test Farmer Typo").json()
    assert typo["duplicate_check"] == "possible_duplicate"
    lead_id = typo["lead"]["id"]

    # The phone was mistyped: the match with the first lead no longer applies.
    fixed = patch_lead(client, MGR, lead_id, phone="+91 90000 00009", name="Test Farmer Two")
    assert fixed.status_code == 200, fixed.text
    body = fixed.json()
    assert body["name"] == "Test Farmer Two" and body["phone"] == "+91 90000 00009"
    assert body["duplicate_check"] == "reviewed"
    [old] = body["possible_matches"]
    assert old["lead_id"] == first["id"] and old["status"] == "dismissed"
    assert "corrected" in old["resolution_note"]

    # A correction that now matches another open lead is flagged again.
    other = capture(client, MGR, name="Test Farmer Three", phone="9000000003").json()["lead"]
    again = patch_lead(client, MGR, lead_id, phone="9000000003").json()
    assert again["duplicate_check"] == "possible_duplicate"
    pending = [m for m in again["possible_matches"] if m["status"] == "pending"]
    assert [m["lead_id"] for m in pending] == [other["id"]]
    changes = seed.audit_rows(table_name="leads", action="update")
    assert any((row.new_values or {}).get("phone") == "9000000003" for row in changes)


def test_contact_detail_rules(client: TestClient, people: dict[str, uuid.UUID]) -> None:
    lead = capture(client, EXEC1, email="farmer.one@example.com").json()["lead"]
    # The owner can fix their own lead; GSTIN and email are normalised.
    ok = patch_lead(
        client,
        EXEC1,
        lead["id"],
        organisation_name="Test Agro Farm",
        gstin="24aaact9999c1z5",
        crop_interest=["cotton", " "],
        phone=None,
    )
    assert ok.status_code == 200, ok.text
    assert ok.json()["gstin"] == "24AAACT9999C1Z5" and ok.json()["crop_interest"] == ["cotton"]
    assert "phone" not in ok.json()
    # Removing the last way to reach them, or blanking the name, is refused.
    assert patch_lead(client, EXEC1, lead["id"], email=None).status_code == 422
    assert patch_lead(client, EXEC1, lead["id"], name=None).status_code == 422
    assert patch_lead(client, EXEC1, lead["id"], gstin="BAD").status_code == 422
