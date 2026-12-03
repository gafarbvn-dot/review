"""Products, pricing, quotations, approvals and sales orders (phase 3).

Fictional test data only. Tax rates and prices here are test values, not GBO's.
"""

from __future__ import annotations

import uuid
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient

from conftest import Seeder, as_employee, idem_key
from gbo_api.modules.sales import pricing

API = "/api/v1"
ADMIN = as_employee("ADMIN")
MGR = as_employee("MGR")
MGR2 = as_employee("MGR2")
EXEC1 = as_employee("EXEC1")
EXEC2 = as_employee("EXEC2")


@pytest.fixture
def people(seed: Seeder) -> dict[str, uuid.UUID]:
    return {
        "ADMIN": seed.employee("ADMIN", roles=("super_admin",)),
        "MGR": seed.employee("MGR", roles=("sales_manager",)),
        "MGR2": seed.employee("MGR2", roles=("sales_manager",)),
        "EXEC1": seed.employee(
            "EXEC1", roles=("sales_executive",), scope=("assigned_records", None)
        ),
        "EXEC2": seed.employee(
            "EXEC2", roles=("sales_executive",), scope=("assigned_records", None)
        ),
        "AUDIT": seed.employee("AUDIT", roles=("auditor",)),
    }


def post(client: TestClient, path: str, body: Any, who: dict[str, str], **kw: Any) -> Any:
    return client.post(
        f"{API}{path}", json=body, headers={**who, "Idempotency-Key": idem_key()}, **kw
    )


def ok(response: Any, status: int = 200) -> Any:
    assert response.status_code == status, response.text
    return response.json()


@pytest.fixture
def catalogue(client: TestClient, people: dict[str, uuid.UUID]) -> dict[str, Any]:
    """Two test products: one with a test GST rate and a list price, one with neither."""
    priced = ok(
        post(
            client,
            "/products",
            {
                "sku": "TEST-NPK",
                "name": "Test Bio-NPK",
                "product_type": "biofertilizer",
                "base_unit": "litre",
                "hsn_sac": "31010099",
                "gst_rate": "5",
            },
            ADMIN,
        ),
        201,
    )
    one_litre = ok(
        post(
            client,
            f"/products/{priced['id']}/variants",
            {
                "sku": "TEST-NPK-1L",
                "name": "1 litre",
                "pack_size": "1",
                "pack_uom": "litre",
                "sales_unit": "bottle",
            },
            ADMIN,
        ),
        201,
    )
    unpriced = ok(
        post(
            client,
            "/products",
            {"sku": "TEST-SOIL", "name": "Test Soil Mix", "base_unit": "kg"},
            ADMIN,
        ),
        201,
    )
    bag = ok(
        post(
            client,
            f"/products/{unpriced['id']}/variants",
            {
                "sku": "TEST-SOIL-25",
                "name": "25 kg bag",
                "pack_size": "25",
                "pack_uom": "kg",
                "sales_unit": "bag",
            },
            ADMIN,
        ),
        201,
    )
    price_list = ok(
        post(
            client,
            "/price-lists",
            {
                "name": "Test general list",
                "valid_from": (date.today() - timedelta(days=30)).isoformat(),
            },
            MGR,
        ),
        201,
    )
    ok(
        client.put(
            f"{API}/price-lists/{price_list['id']}/items/{one_litre['id']}",
            json={"unit_price": "100.00"},
            headers=MGR,
        )
    )
    return {"npk": one_litre["id"], "soil": bag["id"], "price_list": price_list["id"]}


def make_customer(client: TestClient, who: dict[str, str] = MGR, **overrides: Any) -> str:
    body = {"name": f"Test Agro {uuid.uuid4().hex[:6]}", "organisation_type": "dealer", **overrides}
    return str(ok(post(client, "/organisations", body, who), 201)["id"])


def line(variant: str, qty: str = "3", **extra: Any) -> dict[str, Any]:
    return {"variant_id": variant, "quantity": {"value": qty}, **extra}


def quote(
    client: TestClient, customer: str, items: list[dict[str, Any]], who: dict[str, str] = MGR
) -> Any:
    return post(client, "/quotations", {"organisation_id": customer, "items": items}, who)


# --- arithmetic -----------------------------------------------------------------------------
def test_line_arithmetic_rounds_half_up_to_paise() -> None:
    amounts = pricing.line_amounts(Decimal("3"), Decimal("33.335"), Decimal("0"), Decimal("18"))
    assert amounts.line_total == Decimal("100.01")  # 100.005 rounds up
    assert amounts.tax_amount == Decimal("18.00")
    discounted = pricing.line_amounts(Decimal("2"), Decimal("100"), Decimal("12.5"), None)
    assert discounted.line_total == Decimal("175.00") and discounted.tax_amount == Decimal("0.00")


def test_approval_reasons_follow_policy() -> None:
    strict = pricing.Policy(Decimal(0), True)
    assert (
        pricing.line_reasons(
            strict, unit_price=Decimal(100), discount_percent=Decimal(0), list_price=Decimal(100)
        )
        == []
    )
    assert pricing.line_reasons(
        strict, unit_price=Decimal(90), discount_percent=Decimal(0), list_price=Decimal(100)
    ) == ["below_list_price"]
    assert pricing.line_reasons(
        strict, unit_price=Decimal(100), discount_percent=Decimal(1), list_price=Decimal(100)
    ) == ["discount"]
    assert pricing.line_reasons(
        strict, unit_price=Decimal(50), discount_percent=Decimal(0), list_price=None
    ) == ["no_list_price"]
    relaxed = pricing.Policy(Decimal(5), False)
    assert (
        pricing.line_reasons(
            relaxed, unit_price=Decimal(100), discount_percent=Decimal(5), list_price=Decimal(100)
        )
        == []
    )
    assert (
        pricing.line_reasons(
            relaxed, unit_price=Decimal(50), discount_percent=Decimal(0), list_price=None
        )
        == []
    )


# --- product master --------------------------------------------------------------------------
def test_product_master_is_admin_only_and_skus_unique(
    client: TestClient, seed: Seeder, catalogue: dict[str, Any]
) -> None:
    body = {"sku": "TEST-X", "name": "X", "base_unit": "kg"}
    assert post(client, "/products", body, EXEC1).status_code == 403
    assert post(client, "/products", body, MGR).status_code == 403
    duplicate = post(client, "/products", {**body, "sku": "TEST-NPK-1L"}, ADMIN)
    assert duplicate.status_code == 409 and duplicate.json()["code"] == "DUPLICATE_SKU"
    found = ok(client.get(f"{API}/products", params={"q": "npk-1l"}, headers=EXEC1))
    assert [p["sku"] for p in found["items"]] == ["TEST-NPK"]
    product = found["items"][0]
    assert product["gst_rate"] == "5" and product["variants"][0]["sales_unit"] == "bottle"
    changed = client.patch(
        f"{API}/products/{product['id']}",
        json={"gst_rate": "12"},
        headers={**ADMIN, "If-Match": f'"{product["version"]}"'},
    )
    assert ok(changed)["gst_rate"] == "12"
    rows = seed.audit_rows(table_name="products", action="update")
    assert rows[-1].reason and "copied rate" in rows[-1].reason


def test_list_price_prefers_customer_type_list(
    client: TestClient, catalogue: dict[str, Any]
) -> None:
    dealer = make_customer(client)
    farmer = make_customer(client, organisation_type="farmer")
    dealer_list = ok(
        post(
            client,
            "/price-lists",
            {
                "name": "Test dealer list",
                "customer_type": "dealer",
                "valid_from": date.today().isoformat(),
            },
            MGR,
        ),
        201,
    )
    ok(
        client.put(
            f"{API}/price-lists/{dealer_list['id']}/items/{catalogue['npk']}",
            json={"unit_price": "90"},
            headers=MGR,
        )
    )

    def price(customer: str) -> Any:
        items = ok(
            client.get(
                f"{API}/sellable-variants", params={"organisation_id": customer}, headers=MGR
            )
        )["items"]
        return {i["sku"]: i.get("list_price") for i in items}

    assert price(dealer)["TEST-NPK-1L"]["amount"] == "90.0000"
    assert price(farmer)["TEST-NPK-1L"]["amount"] == "100.0000"
    assert price(dealer)["TEST-SOIL-25"] is None


# --- quotation flow ---------------------------------------------------------------------------
def test_quote_to_order_at_list_price_needs_no_approval(
    client: TestClient, seed: Seeder, catalogue: dict[str, Any]
) -> None:
    customer = make_customer(client)
    q = ok(quote(client, customer, [line(catalogue["npk"], "3")]), 201)
    assert q["quotation_number"].startswith("QT/") and q["status"] == "draft"
    first = q["items"][0]
    assert first["unit_price"]["amount"] == "100.0000" and first["quantity"] == {
        "value": "3",
        "unit": "bottle",
    }
    assert (q["subtotal"]["amount"], q["tax_total"]["amount"], q["total"]["amount"]) == (
        "300.00",
        "15.00",
        "315.00",
    )
    assert q["needs_approval"] is False

    q = ok(post(client, f"/quotations/{q['id']}/submit", None, MGR))
    assert q["status"] == "approved"
    q = ok(post(client, f"/quotations/{q['id']}/send", {}, MGR))
    assert q["status"] == "sent" and q["sent_at"]
    q = ok(post(client, f"/quotations/{q['id']}/accept", {"customer_reference": "PO-TEST-1"}, MGR))
    assert q["status"] == "accepted"

    key = idem_key()
    convert = client.post(
        f"{API}/quotations/{q['id']}/convert-to-order", headers={**MGR, "Idempotency-Key": key}
    )
    order = ok(convert, 201)
    replay = client.post(
        f"{API}/quotations/{q['id']}/convert-to-order", headers={**MGR, "Idempotency-Key": key}
    )
    assert ok(replay, 201)["id"] == order["id"]
    assert order["order_number"].startswith("SO/") and order["status"] == "draft"
    assert (
        order["quotation_number"] == q["quotation_number"]
        and order["customer_po_number"] == "PO-TEST-1"
    )
    assert order["total"]["amount"] == "315.00"

    order = ok(post(client, f"/sales-orders/{order['id']}/confirm", None, MGR))
    assert order["status"] == "confirmed"
    history = ok(client.get(f"{API}/sales-orders/{order['id']}/status-history", headers=MGR))[
        "items"
    ]
    assert [(h.get("old_status"), h["new_status"]) for h in history] == [
        (None, "draft"),
        ("draft", "confirmed"),
    ]
    assert (
        ok(client.get(f"{API}/quotations/{q['id']}", headers=MGR))["sales_order_number"]
        == order["order_number"]
    )
    second = client.post(
        f"{API}/quotations/{q['id']}/convert-to-order",
        headers={**MGR, "Idempotency-Key": idem_key()},
    )
    assert second.status_code == 409


def test_discount_needs_another_managers_approval(
    client: TestClient, seed: Seeder, catalogue: dict[str, Any]
) -> None:
    customer = make_customer(client)
    q = ok(quote(client, customer, [line(catalogue["npk"], "2", discount_percent=10)]), 201)
    assert q["needs_approval"] and q["approval_reasons"] == ["discount"]
    assert q["items"][0]["discount_percent"] == 10.0 and q["subtotal"]["amount"] == "180.00"
    q = ok(post(client, f"/quotations/{q['id']}/submit", None, MGR))
    assert q["status"] == "pending_approval" and q["approval"]["status"] == "pending"
    assert post(client, f"/quotations/{q['id']}/send", {}, MGR).status_code == 409

    queue = ok(client.get(f"{API}/approval-requests", params={"status": "pending"}, headers=MGR2))[
        "items"
    ]
    assert [r["document_number"] for r in queue] == [q["quotation_number"]]
    request = queue[0]
    assert request["snapshot"]["total"] == "189.00"
    assert (
        post(
            client, f"/approval-requests/{request['id']}/decide", {"decision": "approve"}, EXEC1
        ).status_code
        == 403
    )
    own = post(client, f"/approval-requests/{request['id']}/decide", {"decision": "approve"}, MGR)
    assert own.status_code == 403 and own.json()["code"] == "SELF_APPROVAL"
    assert (
        post(
            client, f"/approval-requests/{request['id']}/decide", {"decision": "reject"}, MGR2
        ).status_code
        == 422
    )

    ok(
        post(
            client,
            f"/approval-requests/{request['id']}/decide",
            {"decision": "reject", "note": "Too deep"},
            MGR2,
        )
    )
    q = ok(client.get(f"{API}/quotations/{q['id']}", headers=MGR))
    assert q["status"] == "draft" and q["approval"]["status"] == "rejected"

    q = ok(
        client.patch(
            f"{API}/quotations/{q['id']}",
            json={"items": [line(catalogue["npk"], "2", discount_percent=5)]},
            headers=MGR,
        )
    )
    q = ok(post(client, f"/quotations/{q['id']}/submit", None, MGR))
    request = ok(
        client.get(f"{API}/approval-requests", params={"status": "pending"}, headers=MGR2)
    )["items"][0]
    ok(
        post(
            client,
            f"/approval-requests/{request['id']}/decide",
            {"decision": "approve", "note": "OK"},
            MGR2,
        )
    )
    q = ok(client.get(f"{API}/quotations/{q['id']}", headers=MGR))
    assert q["status"] == "approved" and q["approval"]["decided_by"]["employee_code"] == "MGR2"
    assert len(seed.audit_rows(table_name="approval_requests", action="status_change")) == 2


def test_revision_freezes_previous_version(client: TestClient, catalogue: dict[str, Any]) -> None:
    customer = make_customer(client)
    q = ok(quote(client, customer, [line(catalogue["npk"], "1")]), 201)
    q = ok(post(client, f"/quotations/{q['id']}/submit", None, MGR))
    q = ok(post(client, f"/quotations/{q['id']}/send", {}, MGR))
    blocked = client.patch(f"{API}/quotations/{q['id']}", json={"notes": "x"}, headers=MGR)
    assert blocked.status_code == 409
    assert post(client, f"/quotations/{q['id']}/revise", {"reason": ""}, MGR).status_code == 422
    q = ok(post(client, f"/quotations/{q['id']}/revise", {"reason": "Customer wants 5"}, MGR))
    assert q["status"] == "draft" and q["revision"] == 2 and "sent_at" not in q
    q = ok(
        client.patch(
            f"{API}/quotations/{q['id']}",
            json={"items": [line(catalogue["npk"], "5")]},
            headers=MGR,
        )
    )
    assert q["total"]["amount"] == "525.00"
    revisions = ok(client.get(f"{API}/quotations/{q['id']}/revisions", headers=MGR))["items"]
    assert [(r["revision"], r["status"]) for r in revisions] == [(1, "sent")]
    assert revisions[0]["snapshot"]["total"] == "105.00"


def test_customer_decline_and_expiry(
    client: TestClient, seed: Seeder, catalogue: dict[str, Any]
) -> None:
    customer = make_customer(client)
    past = (date.today() - timedelta(days=1)).isoformat()
    assert (
        post(
            client,
            "/quotations",
            {"organisation_id": customer, "valid_until": past, "items": [line(catalogue["npk"])]},
            MGR,
        ).status_code
        == 422
    )
    q = ok(quote(client, customer, [line(catalogue["npk"])]), 201)
    q = ok(post(client, f"/quotations/{q['id']}/submit", None, MGR))
    with seed.engine.begin() as conn:
        conn.exec_driver_sql(
            f"UPDATE sales.quotations SET valid_until = '{past}' WHERE id = '{q['id']}'"
        )
    q2 = ok(client.get(f"{API}/quotations/{q['id']}", headers=MGR))
    assert q2["expired"] is True
    expired = post(client, f"/quotations/{q['id']}/accept", {}, MGR)
    assert expired.status_code == 409 and expired.json()["code"] == "QUOTATION_EXPIRED"
    declined = ok(
        post(client, f"/quotations/{q['id']}/reject", {"reason": "Bought elsewhere"}, MGR)
    )
    assert (
        declined["status"] == "rejected"
        and declined["customer_decision_note"] == "Bought elsewhere"
    )


def test_blocked_customer_cannot_be_quoted(client: TestClient, catalogue: dict[str, Any]) -> None:
    customer = make_customer(client)
    org = ok(client.get(f"{API}/organisations/{customer}", headers=MGR))
    ok(
        client.patch(
            f"{API}/organisations/{customer}",
            json={"status": "blocked"},
            headers={**MGR, "If-Match": f'"{org["version"]}"'},
        )
    )
    response = quote(client, customer, [line(catalogue["npk"])])
    assert response.status_code == 409 and response.json()["code"] == "ACCOUNT_NOT_ACTIVE"


def test_line_validation(client: TestClient, catalogue: dict[str, Any]) -> None:
    customer = make_customer(client)
    no_price = quote(client, customer, [line(catalogue["soil"])])
    assert (
        no_price.status_code == 422 and no_price.json()["details"]["field"] == "items.0.unit_price"
    )
    wrong_unit = quote(
        client,
        customer,
        [{"variant_id": catalogue["npk"], "quantity": {"value": "1", "unit": "kg"}}],
    )
    assert wrong_unit.status_code == 422
    assert quote(client, customer, [line(catalogue["npk"], "0")]).status_code == 422
    assert (
        quote(client, customer, [line(catalogue["npk"], discount_percent=101)]).status_code == 422
    )
    assert quote(client, customer, [line(str(uuid.uuid4()))]).status_code == 422
    assert quote(client, customer, []).status_code == 422


# --- direct orders -----------------------------------------------------------------------------
def test_direct_order_lifecycle(
    client: TestClient, seed: Seeder, catalogue: dict[str, Any]
) -> None:
    customer = make_customer(client)
    body = {
        "organisation_id": customer,
        "items": [line(catalogue["soil"], "4", unit_price={"amount": "250"})],
        "customer_po_number": "PO-TEST-9",
    }
    order = ok(post(client, "/sales-orders", body, MGR), 201)
    assert order["approval_reasons"] == ["no_list_price"] and order["lines_without_tax_rate"] == 1
    assert (order["subtotal"]["amount"], order["tax_total"]["amount"]) == ("1000.00", "0.00")
    order = ok(post(client, f"/sales-orders/{order['id']}/confirm", None, MGR))
    assert order["status"] == "pending_approval"
    request = ok(
        client.get(
            f"{API}/approval-requests", params={"document_type": "sales_order"}, headers=MGR2
        )
    )["items"][0]
    ok(post(client, f"/approval-requests/{request['id']}/decide", {"decision": "approve"}, MGR2))
    order = ok(client.get(f"{API}/sales-orders/{order['id']}", headers=MGR))
    assert order["status"] == "confirmed"

    locked = client.patch(
        f"{API}/sales-orders/{order['id']}",
        json={"items": [line(catalogue["soil"], "5", unit_price={"amount": "250"})]},
        headers=MGR,
    )
    assert locked.status_code == 409 and locked.json()["code"] == "AMENDMENT_REQUIRED"
    order = ok(
        client.patch(
            f"{API}/sales-orders/{order['id']}",
            json={"internal_notes": "Call before delivery"},
            headers=MGR,
        )
    )
    stale = client.post(
        f"{API}/sales-orders/{order['id']}/hold",
        json={"reason": "x"},
        headers={**MGR, "If-Match": '"1"'},
    )
    assert stale.status_code == 412
    order = ok(
        post(client, f"/sales-orders/{order['id']}/hold", {"reason": "Awaiting payment"}, MGR)
    )
    assert order["status"] == "on_hold"
    order = ok(post(client, f"/sales-orders/{order['id']}/release", None, MGR))
    assert (
        post(
            client, f"/sales-orders/{order['id']}/amend", {"reason": "More bags"}, EXEC1
        ).status_code
        == 403
    )
    order = ok(post(client, f"/sales-orders/{order['id']}/amend", {"reason": "More bags"}, MGR))
    assert order["status"] == "draft"
    order = ok(
        post(client, f"/sales-orders/{order['id']}/cancel", {"reason": "Customer cancelled"}, MGR)
    )
    assert order["status"] == "cancelled"
    assert post(client, f"/sales-orders/{order['id']}/confirm", None, MGR).status_code == 409
    history = ok(client.get(f"{API}/sales-orders/{order['id']}/status-history", headers=MGR))[
        "items"
    ]
    assert [h["new_status"] for h in history] == [
        "draft",
        "pending_approval",
        "confirmed",
        "on_hold",
        "confirmed",
        "draft",
        "cancelled",
    ]
    assert history[-1]["reason"] == "Customer cancelled"


# --- scope and policy ------------------------------------------------------------------------------
def test_assigned_records_scope(client: TestClient, catalogue: dict[str, Any]) -> None:
    mine = make_customer(client, EXEC1)
    theirs = make_customer(client, EXEC2)
    q = ok(quote(client, mine, [line(catalogue["npk"])], EXEC1), 201)
    assert quote(client, theirs, [line(catalogue["npk"])], EXEC1).status_code == 422
    assert client.get(f"{API}/quotations/{q['id']}", headers=EXEC2).status_code == 404
    assert ok(client.get(f"{API}/quotations", headers=EXEC2))["meta"]["total"] == 0
    assert ok(client.get(f"{API}/quotations", headers=EXEC1))["meta"]["total"] == 1
    assert ok(client.get(f"{API}/quotations", headers=as_employee("AUDIT")))["meta"]["total"] == 1
    assert (
        post(client, f"/quotations/{q['id']}/submit", None, as_employee("AUDIT")).status_code == 403
    )


def test_policy_is_configurable_by_super_admin_only(
    client: TestClient, seed: Seeder, catalogue: dict[str, Any]
) -> None:
    policy = ok(client.get(f"{API}/approval-policy", headers=EXEC1))
    assert policy["discount_free_limit_percent"] == "0.00"
    assert (
        client.patch(
            f"{API}/approval-policy", json={"discount_free_limit_percent": "5"}, headers=MGR
        ).status_code
        == 403
    )
    ok(
        client.patch(
            f"{API}/approval-policy", json={"discount_free_limit_percent": "5"}, headers=ADMIN
        )
    )
    customer = make_customer(client)
    q = ok(quote(client, customer, [line(catalogue["npk"], discount_percent=5)]), 201)
    assert q["needs_approval"] is False
    assert ok(post(client, f"/quotations/{q['id']}/submit", None, MGR))["status"] == "approved"
    assert len(seed.audit_rows(table_name="approval_policy", action="update")) == 1
