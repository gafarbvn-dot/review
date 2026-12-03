# 0006: Provisional sales rules (D1, D6, D7)

- Status: **provisional**. GBO has not answered decisions D1, D6 and D7 in `docs/spec-review.md` §9. Phase 3 applies the safe defaults below, as agreed on 2026-12-03, so pilot users can test quote-to-order. Each rule is a small, contained change if GBO decides differently.
- Date: 2026-12-03

## D1: what is sold and stocked

**Default: variant (pack) level.** A product (`products.products`) is the master, such as "Bio-NPK liquid". Each pack it is sold in is a variant (`products.product_variants`) with its own SKU, pack size and unit, and the unit it is counted in on an order (`sales_unit`: bag, bottle, pack…). Quotation and order lines reference a variant and count whole sales units. Batches stay at product level (phase 4).

**Spec difference.** The OpenAPI `OrderItemInput` names a `product_id`. Lines here take a `variant_id`; responses carry both `variant_id` and the parent `product_id`.

**Product type.** The SQL `product_type` is the inventory nature (finished good, raw material, packing material, service). The OpenAPI `product_type` is a commercial class (fertilizer, biostimulant…). They are different attributes, so both are kept: the API's `product_type` is stored in a new `product_class` column and the SQL column is exposed as `stock_type`.

## D6: approvals

**Default: any discount needs a manager's approval.** A quotation or order line needs approval when:
- its discount is above the policy's free limit (default **0%**, so any discount), or
- its net unit price is below the customer's list price, or
- the variant has no list price for that customer and currency (the policy can turn this off).

There is no amount threshold, because none has been agreed. The policy lives in one row of `sales.approval_policy`. Only Super Admin can change it, and every change is audited. GBO can set the free discount limit and the no-list-price rule without a code change.

**How it works.** Submitting a quotation (or confirming a direct order) that needs approval moves it to `pending_approval` and opens a row in `sales.approval_requests`. The row records the reasons, the lines and totals as submitted, and who asked. A holder of `sales.approvals.decide` approves or rejects it with a note.
- Approving moves the quotation to `approved`, or the order to `confirmed`.
- Rejecting returns the quotation or order to `draft` for revision.
- Nobody can decide their own request.
- Both decisions are audited and kept.

**Not covered yet.**
- **Credit-limit approvals** need receivables, which come from Tally in phase 5.
- **Stock-adjustment approvals** belong to phase 4.

## D7: tax

**Default: the tax rate comes from the product master, with no tax rules applied.** Products get an optional `gst_rate` (percent) beside the existing `hsn_sac`. GBO finance fills it in; nothing is seeded or guessed.

When a line is added, the product's rate is copied onto it. The line's tax is then the net amount times that rate, rounded to paise. There is no IGST/CGST/SGST split, place-of-supply logic, cess or exemption handling.

Quotations show this tax as **indicative**. The Tally invoice remains the tax document of record.

A line whose product has no rate shows "tax not set" and adds nothing to the tax total. The quotation shows a warning, but it can still be issued.

## Quotation flow

`draft` → submit → `pending_approval` (only if approval is needed) → `approved` → `sent` → `accepted` → `converted`

- **Draft.** Only drafts can be edited. Editing replaces the whole set of lines.
- **Sent.** Recording a quotation as sent does not message the customer; it only records that it was sent.
- **Customer answer.** Acceptance or refusal is recorded by staff with a reference (`accepted` or `rejected`).
- **Expiry.** A quotation past its `valid_until` date cannot be submitted, sent or accepted (409 `QUOTATION_EXPIRED`). Expiry is worked out from the date and shown as an `expired` flag; the stored status does not change, so nothing has to run at midnight. To use it again, revise it (or, while it is a draft, move the date).
- **Revising.** Revising a quotation that is awaiting approval, approved, sent or rejected (including an expired one) creates a new revision.
  - The previous revision is frozen in `sales.quotation_revisions`, with lines, totals and approval.
  - The number stays the same, the revision count goes up, and the quotation returns to `draft`.
  - A pending approval request is cancelled.
- **Status names.** The SQL status list is used; the API's `submitted` maps to `pending_approval`.
- **Numbering.** Quotations are numbered `QT/2026-27/000001`, with the same per-financial-year counter as leads.

## Order flow

`draft` → confirm → `pending_approval` (only if approval is needed) → `confirmed` ⇄ `on_hold`; `cancelled` from any state before fulfilment.

- **From a quotation.** Converting an accepted quotation creates a `draft` order with the same lines and prices. Those prices were already approved, so confirming it needs no new approval unless the lines are changed.
- **Editing.** Drafts are fully editable. After confirmation only the delivery date, delivery address and internal notes can change, as the spec requires.
- **Amending.** Changing prices or quantities on a confirmed order needs `sales.orders.amend` (sales managers). Amending returns the order to `draft` with a reason, so it goes through confirmation and approval again.
- **History.** Every status change is written to `sales.order_status_history`.
- **Fulfilment.** `partially_fulfilled` and `fulfilled` belong to dispatch (phase 4).
- **Numbering.** Orders are numbered `SO/2026-27/000001`.

## Money

- **Storage.** Amounts are `numeric` in the database and `Decimal` in Python.
- **API format.** The API sends amounts as decimal strings (`Money`).
- **Rounding.** Each line total is rounded half-up to 2 decimals: quantity × unit price × (1 − discount%). The order total is the sum of the rounded lines, so the stored totals always equal the sum of the lines.
- **Discount format.** `discount_percent` is accepted as a number or a string. It is returned as a JSON number, as the spec defines, and has at most 2 decimals.

## Price lists

- A price list has a name, an optional customer type, a currency and a validity window.
- The list price for a customer is taken from the active list valid today in that currency. A list for the customer's organisation type wins over a general list (no customer type).
- If several lists qualify, the most recently started one wins.

## Record scope

Quotations and orders follow their customer account. A territory-scoped grant reaches the accounts in that territory and its child territories. An `assigned_records` grant reaches the accounts the person owns, plus the quotations and orders they created. Out-of-scope records answer 404.

## Consequences

If GBO decides differently, the change stays in one place:
- Selling at product level: a migration plus the line input.
- Thresholds: the policy row, or new columns on it for amount limits.
- Tax rules: `modules/sales/pricing.py`.

Recorded quotations keep their copied rates and approvals.
