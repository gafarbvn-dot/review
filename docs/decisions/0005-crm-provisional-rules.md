# 0005: Provisional CRM rules (D2–D5)

- Status: **provisional**. GBO has not yet answered decisions D2–D5 in `docs/spec-review.md` §9. The phase 2 CRM slice applies the safe defaults below so pilot users can test. Each one is a small, contained change if GBO decides differently.
- Date: 2026-12-02

## D2: duplicate detection

**Match keys.** A new lead or account is compared with existing customer accounts (and their contacts) and with *open* leads. "Open" means any lead not `converted`, `lost` or `junk`. It matches when any of these are exactly equal after normalising:

| Key | Normalisation |
|---|---|
| Phone | Digits only. Numbers treated as Indian (`91` + 10 digits, `0` + 10 digits, or a plain 10-digit number without `+`) become their 10-digit form; others become `+` plus digits. Fewer than 7 digits is ignored. Checked against account phones and contact phone/WhatsApp. |
| Email | Trimmed and lower-cased. Checked against account and contact emails. |
| GSTIN | Upper-cased, spaces removed; must match the GSTIN pattern. |
| Business name | Lower-cased; punctuation and the legal words `m/s`, `pvt`, `private`, `ltd`, `limited`, `llp`, `co`, `company`, `the`, `and` removed. So "M/s Test Agro Farm Pvt Ltd" matches "Test Agro Farm". |

There is no fuzzy or phonetic matching yet. Exact matches are explainable to sales staff and give no false merges. Fuzzy matching can be added once GBO has real data to tune it on.

**Never auto-merge.** A match only flags the lead `possible_duplicate` and records each candidate with its reasons. The lead is still captured, so nothing typed by a salesperson is lost. The capture API never returns `matched_existing`.

**Review.** Holders of `crm.duplicates.review` (draft: sales managers) confirm or dismiss each match, with an optional note. Both are audited.
- Confirming an **account** match links the lead to that account. Conversion then links to it instead of creating a new one, and the lead's other account matches are dismissed.
- Confirming an **open lead** match closes this lead as `junk` with reason "Duplicate of LD/…".
- A lead with pending matches cannot be converted.

**Race safety.** Captures and account creates take a transaction-scoped advisory lock on each normalised key before checking. Two people entering the same phone at the same moment are therefore serialised, and the second one sees the first.

**Accounts.** Creating an account directly that matches another returns 409 `POSSIBLE_DUPLICATE` with the matches. The user can retry with `acknowledge_duplicates=true`, and that override is written to the audit log. Changing an account's phone, email, GSTIN or name to another account's value is refused (409).

**Conversion re-check.** Converting a lead into a *new* account re-checks the account against existing accounts. Any new match is recorded on the lead and conversion stops (409) until it is reviewed. Matches already dismissed are not raised again.

## D3: organisation types

These are the union of the SQL `CHECK` values and the API enum: farmer, retailer, dealer, distributor, super stockist, OEM, private label, institutional buyer, institution, export buyer, exporter, importer, supplier, transporter, other. Roles (customer, distributor, supplier, and so on) are kept separately in `crm.organisation_roles`, so one business can hold several roles.

## D4: lead sources and territories

**Lead sources** are the ones named in the build prompt, plus manual entry and other: website, WhatsApp, Facebook, telephone, exhibition, referral, dealer, email, manual, other. They are rows in `crm.lead_sources` (with a stable `code`), so GBO can rename or deactivate them without a code change.

**Territories** are a self-referencing tree (`parent_id`, `territory_type`). Any depth is allowed, so state → district is enough for now and taluka or zone can be added later. A territory-scoped grant covers that territory and all its children. Only Super Admin can create territories (`crm.territories.manage`), and only through the API; there is no admin screen yet.

## D5: lead numbering

Lead numbers look like `LD/2026-27/000001`: a prefix, the Indian financial year (April–March, Asia/Kolkata time) and a 6-digit counter that restarts each financial year. Numbers come from `core.document_sequences` through a single upsert, which is safe under concurrency; because the counter moves in the same transaction as the lead, a failed capture does not use up a number. The same helper will be used for quotation and order numbers in phase 3, each with its own prefix.

## Other rules adopted in this slice

- **Ownership.** A person capturing a lead who cannot assign leads becomes its owner if they could not otherwise see it, as with `assigned_records` scope. Otherwise it stays unassigned (`new`). An owner must be an active employee who holds `crm.leads.manage`; read-only roles cannot own leads or accounts. Unassigned leads can be claimed by anyone who can see and manage them. Assigning to someone else, or changing an account owner, needs `crm.leads.assign`.
- **Status flow.** `new` → `assigned` → `contacted` → `qualified` → `converted`. `lost` and `junk` need a reason and can only be reopened to `contacted`. `converted` is final. Changes need `If-Match`; a stale version gets 412.
- **Conversion** needs status `qualified` and no pending duplicate matches. It either links to an existing account (the confirmed match, or one the user can see) or creates a new account and primary contact. The new account's owner is the lead's owner. An existing contact with the same phone, WhatsApp or email is reused rather than duplicated. The lead's activities are also linked to the account, so they appear on its timeline (they stay on the lead too), and a `prospect` account becomes `active`. Blocked accounts cannot receive conversions.
- **Customer 360** shows account details, contacts, addresses, leads and activity. Orders, pricing, dispatches, Tally balances and support cases are listed as "not yet available" with the phase that adds them. Nothing is estimated.

## Consequences

If GBO picks different rules, the change is local:
- Match keys: `modules/crm/normalise.py` and `duplicates.py`.
- Types, sources and permissions: a new migration.
- Numbering: `shared/numbering.py`.

Existing leads keep their numbers and recorded matches.
