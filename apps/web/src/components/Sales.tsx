"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";

import { ErrorNotice } from "@/components/States";
import { ApiError, api, newIdempotencyKey } from "@/lib/api";
import { humanise, type Address, type Organisation } from "@/lib/crm";
import { formatDateTime } from "@/lib/format";
import {
  APPROVAL_REASON_LABELS,
  approvalReasons,
  emptyLine,
  formatMoney,
  lineBody,
  lineProblem,
  linesFrom,
  previewTotal,
  statusTone,
  type ApprovalSummary,
  type DraftLine,
  type Line,
  type Money,
  type Quotation,
  type SalesOrder,
  type SellableVariant,
} from "@/lib/sales";

export function StatusBadge({ status, label }: { status: string; label: string }) {
  return <span className={`badge ${statusTone(status)}`}>{label}</span>;
}

/** Read-only lines with totals. Tax is indicative: the Tally invoice is the tax document. */
export function LinesTable({
  items,
  subtotal,
  taxTotal,
  total,
  linesWithoutTax,
  showReasons = true,
}: {
  items: Line[];
  /** Hide per-line approval reasons once the document's approval is settled. */
  showReasons?: boolean;
  subtotal: Money;
  taxTotal: Money;
  total: Money;
  linesWithoutTax: number;
}) {
  return (
    <>
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>#</th>
              <th>Item</th>
              <th style={{ textAlign: "right" }}>Qty</th>
              <th style={{ textAlign: "right" }}>Unit price</th>
              <th style={{ textAlign: "right" }}>Disc.</th>
              <th style={{ textAlign: "right" }}>GST</th>
              <th style={{ textAlign: "right" }}>Amount</th>
            </tr>
          </thead>
          <tbody>
            {items.map((line) => (
              <tr key={line.id}>
                <td className="small">{line.line_no}</td>
                <td style={{ minWidth: 180 }}>
                  <strong>{line.description ?? line.sku}</strong>
                  <div className="muted small">{line.sku}</div>
                  {showReasons && line.approval_reasons.length ? (
                    <span className="badge badge-warn small">{approvalReasons(line.approval_reasons)}</span>
                  ) : null}
                </td>
                <td style={{ textAlign: "right", whiteSpace: "nowrap" }}>
                  {line.quantity.value} {line.quantity.unit}
                </td>
                <td style={{ textAlign: "right", whiteSpace: "nowrap" }}>
                  {formatMoney(line.unit_price)}
                  {line.list_price && line.list_price.amount !== line.unit_price.amount ? (
                    <div className="muted small">List {formatMoney(line.list_price)}</div>
                  ) : null}
                </td>
                <td style={{ textAlign: "right" }}>{line.discount_percent ? `${line.discount_percent}%` : "—"}</td>
                <td style={{ textAlign: "right", whiteSpace: "nowrap" }}>
                  {line.tax_rate !== undefined ? (
                    <>
                      {line.tax_rate}%<div className="muted small">{formatMoney(line.tax_amount)}</div>
                    </>
                  ) : (
                    <span className="muted small">not set</span>
                  )}
                </td>
                <td style={{ textAlign: "right", whiteSpace: "nowrap" }}>{formatMoney(line.line_total)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <dl className="kv" style={{ marginTop: 12, marginLeft: "auto", width: "fit-content" }}>
        <dt>Subtotal</dt>
        <dd style={{ textAlign: "right" }}>{formatMoney(subtotal)}</dd>
        <dt>GST (indicative)</dt>
        <dd style={{ textAlign: "right" }}>{formatMoney(taxTotal)}</dd>
        <dt>
          <strong>Total</strong>
        </dt>
        <dd style={{ textAlign: "right" }}>
          <strong>{formatMoney(total)}</strong>
        </dd>
      </dl>
      {linesWithoutTax > 0 ? (
        <p className="notice notice-warn small" role="note">
          {linesWithoutTax === 1 ? "One line has" : `${linesWithoutTax} lines have`} no GST rate on the product master, so
          no tax is included for {linesWithoutTax === 1 ? "it" : "them"}. Finance sets the rates; the Tally invoice is the
          tax document of record.
        </p>
      ) : null}
    </>
  );
}

export function ApprovalBox({ approval, needsApproval, reasons }: { approval?: ApprovalSummary; needsApproval: boolean; reasons: string[] }) {
  if (!approval && !needsApproval) return null;
  return (
    <div className={`notice ${approval?.status === "rejected" ? "notice-error" : approval?.status === "approved" ? "notice-ok" : "notice-warn"}`} role="status">
      {approval ? (
        <>
          <strong>
            {{ pending: "Waiting for approval", approved: "Approved", rejected: "Rejected", cancelled: "Approval request withdrawn" }[approval.status]}
            {approval.decided_by ? ` by ${approval.decided_by.full_name}` : ""}
          </strong>
          <p className="small">
            {approvalReasons(approval.reasons)} · requested by {approval.requested_by?.full_name ?? "—"},{" "}
            {formatDateTime(approval.requested_at)}
            {approval.decided_at ? ` · decided ${formatDateTime(approval.decided_at)}` : ""}
          </p>
          {approval.decision_note ? <p>“{approval.decision_note}”</p> : null}
        </>
      ) : (
        <>
          <strong>Needs a manager’s approval</strong>
          <p className="small">{approvalReasons(reasons)}. Submitting sends it to the approval queue.</p>
        </>
      )}
    </div>
  );
}

/** A button that asks for a reason (or optional note) and then runs the action. */
export function ReasonButton({
  label,
  prompt,
  required = true,
  danger = false,
  onConfirm,
}: {
  label: string;
  prompt: string;
  required?: boolean;
  danger?: boolean;
  onConfirm: (reason: string) => Promise<void>;
}) {
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  if (!open) {
    return (
      <button type="button" className={`btn ${danger ? "btn-danger" : "btn-secondary"}`} onClick={() => setOpen(true)}>
        {label}
      </button>
    );
  }
  return (
    <form
      className="card stack-sm"
      style={{ flex: "1 1 100%" }}
      onSubmit={async (e) => {
        e.preventDefault();
        setBusy(true);
        try {
          await onConfirm(reason.trim());
          setOpen(false);
          setReason("");
        } finally {
          setBusy(false);
        }
      }}
    >
      <label>
        {prompt}
        <textarea rows={2} maxLength={1000} required={required} value={reason} onChange={(e) => setReason(e.target.value)} autoFocus />
      </label>
      <div className="row">
        <button className={`btn ${danger ? "btn-danger" : "btn-primary"}`} type="submit" disabled={busy || (required && !reason.trim())}>
          {busy ? "Saving…" : label}
        </button>
        <button className="btn btn-secondary" type="button" onClick={() => setOpen(false)}>
          Back
        </button>
      </div>
    </form>
  );
}

// ---- customer picker ---------------------------------------------------------------

export function CustomerPicker({ value, onChange }: { value: Organisation | null; onChange: (org: Organisation | null) => void }) {
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<Organisation[]>([]);
  const [error, setError] = useState<ApiError | null>(null);

  useEffect(() => {
    if (value || query.trim().length < 2) return;
    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      api<{ items: Organisation[] }>("/organisations", { query: { q: query.trim(), page_size: 10 }, signal: controller.signal })
        .then(({ data }) => {
          setResults(data.items);
          setError(null);
        })
        .catch((err) => {
          if (err instanceof ApiError) setError(err);
        });
    }, 250);
    return () => {
      controller.abort();
      window.clearTimeout(timer);
    };
  }, [query, value]);

  if (value) {
    return (
      <div className="row" style={{ alignItems: "center" }}>
        <span>
          <strong>{value.name}</strong> <span className="muted small">{humanise(value.organisation_type)}</span>
        </span>
        <button type="button" className="btn-link" onClick={() => onChange(null)}>
          Change
        </button>
      </div>
    );
  }
  return (
    <div className="stack-sm">
      <label>
        Customer
        <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search by name, phone or GSTIN" autoComplete="off" />
      </label>
      {error ? <ErrorNotice error={error} /> : null}
      {query.trim().length >= 2 && results.length > 0 ? (
        <ul className="stack-sm" style={{ listStyle: "none", padding: 0, margin: 0 }}>
          {results.map((org) => (
            <li key={org.id}>
              <button
                type="button"
                className="btn btn-secondary"
                style={{ width: "100%", textAlign: "left" }}
                disabled={org.status === "blocked" || org.status === "inactive"}
                onClick={() => onChange(org)}
              >
                {org.name} <span className="muted small">· {humanise(org.organisation_type)}{org.status !== "active" ? ` · ${humanise(org.status)}` : ""}</span>
              </button>
            </li>
          ))}
        </ul>
      ) : null}
      {query.trim().length >= 2 && results.length === 0 && !error ? <p className="muted small">No matching customers.</p> : null}
    </div>
  );
}

function useSellable(organisationId: string | undefined, currency: string): SellableVariant[] {
  const [items, setItems] = useState<SellableVariant[]>([]);
  useEffect(() => {
    if (!organisationId) return;
    api<{ items: SellableVariant[] }>("/sellable-variants", { query: { organisation_id: organisationId, currency } })
      .then(({ data }) => setItems(data.items))
      .catch(() => setItems([]));
  }, [organisationId, currency]);
  return organisationId ? items : [];
}

function useAddresses(organisationId: string | undefined): Address[] {
  const [items, setItems] = useState<Address[]>([]);
  useEffect(() => {
    if (!organisationId) return;
    api<{ items: Address[] }>(`/organisations/${organisationId}/addresses`)
      .then(({ data }) => setItems(data.items.filter((a) => a.is_active)))
      .catch(() => setItems([]));
  }, [organisationId]);
  return organisationId ? items : [];
}

// ---- document editor ---------------------------------------------------------------

type Kind = "quotation" | "order";

type HeaderForm = {
  valid_until: string;
  requested_delivery_date: string;
  payment_terms: string;
  delivery_terms: string;
  freight_terms: string;
  customer_po_number: string;
  notes: string;
  billing_address_id: string;
  delivery_address_id: string;
};

function headerFrom(kind: Kind, doc?: Quotation | SalesOrder): HeaderForm {
  const q = kind === "quotation" ? (doc as Quotation | undefined) : undefined;
  const o = kind === "order" ? (doc as SalesOrder | undefined) : undefined;
  return {
    valid_until: q?.valid_until ?? "",
    requested_delivery_date: o?.requested_delivery_date ?? "",
    payment_terms: doc?.payment_terms ?? "",
    delivery_terms: q?.delivery_terms ?? "",
    freight_terms: o?.freight_terms ?? "",
    customer_po_number: o?.customer_po_number ?? "",
    notes: (q ? q.notes : o?.internal_notes) ?? "",
    billing_address_id: doc?.billing_address_id ?? "",
    delivery_address_id: doc?.delivery_address_id ?? "",
  };
}

/**
 * Create a quotation or order, or edit a draft one. Lines are replaced as a whole;
 * prices default to the customer's list price and the server recalculates everything.
 */
export function DocumentEditor({
  kind,
  customer: initialCustomer,
  existing,
  onSaved,
  onCancel,
}: {
  kind: Kind;
  customer: Organisation | null;
  existing?: Quotation | SalesOrder;
  onSaved: (doc: Quotation | SalesOrder) => void;
  onCancel?: () => void;
}) {
  const [customer, setCustomer] = useState<Organisation | null>(initialCustomer);
  const organisationId = existing?.organisation_id ?? customer?.id;
  const currency = existing?.currency ?? "INR";
  const variants = useSellable(organisationId, currency);
  const addresses = useAddresses(organisationId);
  const byId = useMemo(() => new Map(variants.map((v) => [v.variant_id, v])), [variants]);
  const [header, setHeader] = useState<HeaderForm>(() => headerFrom(kind, existing));
  const [lines, setLines] = useState<DraftLine[]>(() => (existing ? linesFrom(existing.items) : [emptyLine()]));
  const [key, setKey] = useState(newIdempotencyKey);
  const [error, setError] = useState<ApiError | null>(null);
  const [busy, setBusy] = useState(false);
  const [showErrors, setShowErrors] = useState(false);

  const problems = lines.map((line) => lineProblem(line, byId.get(line.variant_id)));
  const preview = lines.reduce<number | null>((sum, line) => {
    const total = previewTotal(line, byId.get(line.variant_id));
    return sum === null || total === null ? null : sum + total;
  }, 0);
  const set = (field: keyof HeaderForm) => (e: { target: { value: string } }) => setHeader({ ...header, [field]: e.target.value });
  const setLine = (index: number, patch: Partial<DraftLine>) => setLines(lines.map((l, i) => (i === index ? { ...l, ...patch } : l)));

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    if (!organisationId || problems.some(Boolean)) {
      setShowErrors(true);
      return;
    }
    const body: Record<string, unknown> = { items: lines.map((l) => lineBody(l, currency)) };
    const fields: (keyof HeaderForm)[] =
      kind === "quotation"
        ? ["valid_until", "payment_terms", "delivery_terms", "billing_address_id", "delivery_address_id"]
        : ["requested_delivery_date", "payment_terms", "freight_terms", "customer_po_number", "billing_address_id", "delivery_address_id"];
    const initial = headerFrom(kind, existing);
    for (const field of fields) {
      const value = header[field].trim();
      if (existing ? value !== initial[field] : value) body[field] = value || null;
    }
    const notesField = kind === "quotation" ? "notes" : "internal_notes";
    if (existing ? header.notes.trim() !== initial.notes : header.notes.trim()) body[notesField] = header.notes.trim() || null;
    setBusy(true);
    setError(null);
    try {
      const path = kind === "quotation" ? "/quotations" : "/sales-orders";
      const { data } = existing
        ? await api<Quotation | SalesOrder>(`${path}/${existing.id}`, { method: "PATCH", body, ifMatch: `"${existing.version}"` })
        : await api<Quotation | SalesOrder>(path, {
            method: "POST",
            body: { organisation_id: organisationId, currency, ...body },
            idempotencyKey: key,
          });
      onSaved(data);
    } catch (err) {
      if (!(err instanceof ApiError)) throw err;
      setError(err);
      if (err.code !== "NETWORK_ERROR") setKey(newIdempotencyKey());
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="stack" onSubmit={submit} aria-label={kind === "quotation" ? "Quotation" : "Sales order"}>
      {existing ? null : <CustomerPicker value={customer} onChange={setCustomer} />}
      {organisationId ? (
        <>
          <fieldset className="stack-sm" style={{ border: 0, padding: 0, margin: 0 }}>
            <legend className="small" style={{ fontWeight: 600 }}>
              Lines
            </legend>
            {variants.length === 0 ? <p className="muted small">No active products to sell yet.</p> : null}
            {lines.map((line, index) => {
              const variant = byId.get(line.variant_id);
              const total = previewTotal(line, variant);
              return (
                <div key={line.key} className="card stack-sm" style={{ padding: 12 }}>
                  <div className="row">
                    <label style={{ flex: "3 1 240px" }}>
                      Product
                      <select value={line.variant_id} onChange={(e) => setLine(index, { variant_id: e.target.value })}>
                        <option value="">Choose…</option>
                        {variants.map((v) => (
                          <option key={v.variant_id} value={v.variant_id}>
                            {v.product_name} — {v.variant_name} ({v.sku})
                          </option>
                        ))}
                      </select>
                    </label>
                    <label style={{ flex: "1 1 90px" }}>
                      Qty{variant ? ` (${variant.sales_unit})` : ""}
                      <input inputMode="decimal" value={line.quantity} onChange={(e) => setLine(index, { quantity: e.target.value })} />
                    </label>
                    <label style={{ flex: "1 1 120px" }}>
                      Unit price
                      <input
                        inputMode="decimal"
                        value={line.unit_price}
                        placeholder={variant?.list_price ? `List ${variant.list_price.amount.replace(/\.?0+$/, "")}` : "No list price"}
                        onChange={(e) => setLine(index, { unit_price: e.target.value })}
                      />
                    </label>
                    <label style={{ flex: "1 1 80px" }}>
                      Disc. %
                      <input inputMode="decimal" value={line.discount_percent} onChange={(e) => setLine(index, { discount_percent: e.target.value })} />
                    </label>
                  </div>
                  <div className="row small" style={{ alignItems: "center" }}>
                    <span className="muted">
                      {variant ? `GST ${variant.gst_rate !== undefined ? `${variant.gst_rate}%` : "not set"}` : ""}
                      {total !== null ? ` · ≈ ${formatMoney({ amount: total.toFixed(2), currency })} before tax` : ""}
                    </span>
                    {showErrors && problems[index] ? <span className="badge badge-danger">{problems[index]}</span> : null}
                    {lines.length > 1 ? (
                      <button type="button" className="btn-link" style={{ marginLeft: "auto" }} onClick={() => setLines(lines.filter((_, i) => i !== index))}>
                        Remove line
                      </button>
                    ) : null}
                  </div>
                </div>
              );
            })}
            <div>
              <button type="button" className="btn btn-secondary" onClick={() => setLines([...lines, emptyLine()])}>
                Add line
              </button>
            </div>
            <p className="muted small">
              Leave the price blank to use the customer’s list price. {APPROVAL_REASON_LABELS.discount}, a price below list,
              or a product without a list price sends the document for a manager’s approval.
              {preview !== null && lines.length ? ` Indicative subtotal ${formatMoney({ amount: preview.toFixed(2), currency })}.` : ""}
            </p>
          </fieldset>
          <details open={!!existing}>
            <summary className="small" style={{ cursor: "pointer" }}>
              Terms, addresses and notes
            </summary>
            <div className="row" style={{ marginTop: 8 }}>
              {kind === "quotation" ? (
                <label style={{ flex: "1 1 160px" }}>
                  Valid until
                  <input type="date" value={header.valid_until} onChange={set("valid_until")} />
                </label>
              ) : (
                <>
                  <label style={{ flex: "1 1 160px" }}>
                    Requested delivery
                    <input type="date" value={header.requested_delivery_date} onChange={set("requested_delivery_date")} />
                  </label>
                  <label style={{ flex: "1 1 160px" }}>
                    Customer PO number
                    <input maxLength={100} value={header.customer_po_number} onChange={set("customer_po_number")} />
                  </label>
                </>
              )}
              <label style={{ flex: "2 1 220px" }}>
                Payment terms
                <input maxLength={4000} value={header.payment_terms} onChange={set("payment_terms")} />
              </label>
              <label style={{ flex: "2 1 220px" }}>
                {kind === "quotation" ? "Delivery terms" : "Freight terms"}
                <input
                  maxLength={4000}
                  value={kind === "quotation" ? header.delivery_terms : header.freight_terms}
                  onChange={set(kind === "quotation" ? "delivery_terms" : "freight_terms")}
                />
              </label>
              {(["billing_address_id", "delivery_address_id"] as const).map((field) => (
                <label key={field} style={{ flex: "1 1 220px" }}>
                  {field === "billing_address_id" ? "Billing address" : "Delivery address"}
                  <select value={header[field]} onChange={set(field)}>
                    <option value="">Not set</option>
                    {addresses.map((a) => (
                      <option key={a.id} value={a.id}>
                        {[a.label, a.line1, a.village_city].filter(Boolean).join(", ")}
                      </option>
                    ))}
                  </select>
                </label>
              ))}
              <label style={{ flex: "1 1 100%" }}>
                {kind === "quotation" ? "Notes" : "Internal notes"}
                <textarea rows={2} maxLength={4000} value={header.notes} onChange={set("notes")} />
              </label>
            </div>
          </details>
        </>
      ) : null}
      {error ? <ErrorNotice error={error} /> : null}
      <div className="row">
        <button className="btn btn-primary" type="submit" disabled={busy || !organisationId}>
          {busy ? "Saving…" : existing ? "Save changes" : kind === "quotation" ? "Create draft quotation" : "Create draft order"}
        </button>
        {onCancel ? (
          <button className="btn btn-secondary" type="button" onClick={onCancel}>
            Cancel
          </button>
        ) : null}
      </div>
    </form>
  );
}

export function DocumentLink({ kind, id, number }: { kind: Kind; id: string; number: string }) {
  return <Link href={kind === "quotation" ? `/sales/quotations/${id}` : `/sales/orders/${id}`}>{number}</Link>;
}
