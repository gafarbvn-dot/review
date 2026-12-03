"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";

import { ApprovalBox, DocumentEditor, LinesTable, ReasonButton, StatusBadge } from "@/components/Sales";
import { ErrorNotice, Loading, NoAccess } from "@/components/States";
import { ApiError, api, newIdempotencyKey } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import {
  QUOTATION_STATUS_LABELS,
  formatDate,
  type Quotation,
  type Revision,
  type SalesOrder,
} from "@/lib/sales";
import { useSession } from "@/lib/session";

type Load = { status: "loading" } | { status: "error"; error: ApiError } | { status: "ok"; quotation: Quotation };

export default function QuotationPage() {
  const { id } = useParams<{ id: string }>();
  const { can } = useSession();
  const canRead = can("sales.quotations.read");
  const [load, setLoad] = useState<Load>({ status: "loading" });

  const refresh = useCallback(async () => {
    try {
      const { data } = await api<Quotation>(`/quotations/${id}`);
      setLoad({ status: "ok", quotation: data });
    } catch (error) {
      if (error instanceof ApiError) setLoad({ status: "error", error });
      else throw error;
    }
  }, [id]);

  useEffect(() => {
    if (!canRead) return;
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void refresh();
  }, [refresh, canRead]);

  if (!canRead) return <NoAccess what="quotations" />;
  if (load.status === "loading") return <Loading />;
  if (load.status === "error") {
    return load.error.status === 404 ? (
      <div className="notice notice-warn" role="alert">
        <strong>Quotation not found.</strong>
        <p>
          It may not exist, or it belongs to a customer outside your scope. <Link href="/sales/quotations">Back to quotations</Link>
        </p>
      </div>
    ) : (
      <ErrorNotice error={load.error} onRetry={() => void refresh()} />
    );
  }
  return <QuotationView key={load.quotation.version} quotation={load.quotation} onChange={setLoadOk(setLoad)} refresh={refresh} />;
}

function setLoadOk(setLoad: (l: Load) => void) {
  return (quotation: Quotation) => setLoad({ status: "ok", quotation });
}

function QuotationView({
  quotation: q,
  onChange,
  refresh,
}: {
  quotation: Quotation;
  onChange: (q: Quotation) => void;
  refresh: () => Promise<void>;
}) {
  const { can } = useSession();
  const router = useRouter();
  const canManage = can("sales.quotations.manage");
  const canConvert = can("sales.orders.manage");
  const [editing, setEditing] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const [busy, setBusy] = useState(false);
  const [convertKey] = useState(newIdempotencyKey);

  async function act(path: string, body?: unknown) {
    setBusy(true);
    setError(null);
    try {
      const { data } = await api<Quotation>(`/quotations/${q.id}/${path}`, { method: "POST", body, ifMatch: `"${q.version}"` });
      onChange(data);
    } catch (err) {
      if (!(err instanceof ApiError)) throw err;
      setError(err);
      if (err.status === 412) await refresh();
    } finally {
      setBusy(false);
    }
  }

  async function convert() {
    setBusy(true);
    setError(null);
    try {
      const { data } = await api<SalesOrder>(`/quotations/${q.id}/convert-to-order`, { method: "POST", idempotencyKey: convertKey });
      router.push(`/sales/orders/${data.id}`);
    } catch (err) {
      if (!(err instanceof ApiError)) throw err;
      setError(err);
      setBusy(false);
    }
  }

  const live = ["draft", "pending_approval", "approved", "sent"].includes(q.status);
  return (
    <>
      <div className="page-header">
        <div>
          <p className="small">
            <Link href="/sales/quotations">Quotations</Link>
          </p>
          <h1>
            {q.quotation_number}
            {q.revision > 1 ? <span className="muted"> · revision {q.revision}</span> : null}
          </h1>
          <p className="muted">
            <Link href={`/crm/customers/${q.organisation_id}`}>{q.organisation_name}</Link> ·{" "}
            <StatusBadge status={q.status} label={QUOTATION_STATUS_LABELS[q.status]} />
            {q.expired ? <span className="badge badge-warn"> Expired {formatDate(q.valid_until)}</span> : null}
          </p>
        </div>
        <button type="button" className="btn btn-secondary no-print" onClick={() => window.print()}>
          Print
        </button>
      </div>
      <div className="split">
        <div className="stack">
          <section className="card">
            <h2 className="section">Lines</h2>
            {editing ? (
              <DocumentEditor
                kind="quotation"
                customer={null}
                existing={q}
                onSaved={(doc) => {
                  setEditing(false);
                  onChange(doc as Quotation);
                }}
                onCancel={() => setEditing(false)}
              />
            ) : (
              <LinesTable items={q.items} subtotal={q.subtotal} taxTotal={q.tax_total} total={q.total} linesWithoutTax={q.lines_without_tax_rate}
                showReasons={(q.status === "draft" && q.needs_approval) || q.status === "pending_approval"}
              />
            )}
          </section>
          {q.revision > 1 ? <Revisions quotationId={q.id} /> : null}
        </div>
        <div className="stack">
          {live || q.approval ? (
            <ApprovalBox approval={q.approval} needsApproval={q.status === "draft" && q.needs_approval} reasons={q.approval_reasons} />
          ) : null}
          {canManage || canConvert ? (
            <section className="card no-print">
              <h2 className="section">Next step</h2>
              <div className="row">
                {q.status === "draft" && canManage && !editing ? (
                  <>
                    <button className="btn btn-primary" disabled={busy || q.expired} onClick={() => void act("submit")}>
                      {q.needs_approval ? "Submit for approval" : "Submit"}
                    </button>
                    <button className="btn btn-secondary" onClick={() => setEditing(true)}>
                      Edit
                    </button>
                  </>
                ) : null}
                {q.status === "approved" && canManage ? (
                  <button className="btn btn-primary" disabled={busy || q.expired} onClick={() => void act("send", {})}>
                    Mark as sent to customer
                  </button>
                ) : null}
                {["approved", "sent"].includes(q.status) && canManage && !q.expired ? (
                  <ReasonButton
                    label="Record acceptance"
                    prompt="Customer reference (PO number, message, or who confirmed)"
                    required={false}
                    onConfirm={(ref) => act("accept", ref ? { customer_reference: ref.slice(0, 200) } : {})}
                  />
                ) : null}
                {["approved", "sent"].includes(q.status) && canManage ? (
                  <ReasonButton label="Customer declined" prompt="Why did the customer decline?" danger onConfirm={(reason) => act("reject", { reason })} />
                ) : null}
                {q.status === "accepted" && canConvert ? (
                  <button className="btn btn-primary" disabled={busy} onClick={() => void convert()}>
                    Convert to sales order
                  </button>
                ) : null}
                {["pending_approval", "approved", "sent", "rejected"].includes(q.status) && canManage ? (
                  <ReasonButton label="Revise" prompt="What is changing? The current version is kept as a revision." onConfirm={(reason) => act("revise", { reason })} />
                ) : null}
              </div>
              {q.status === "draft" && q.expired ? <p className="muted small">The validity date has passed; edit it before submitting.</p> : null}
              {q.status === "sent" ? <p className="muted small">Marking as sent records it only; GBO-IP does not message the customer.</p> : null}
              {q.status === "converted" && q.sales_order_id ? (
                <p>
                  Converted to order <Link href={`/sales/orders/${q.sales_order_id}`}>{q.sales_order_number}</Link>.
                </p>
              ) : null}
              {error ? <ErrorNotice error={error} /> : null}
            </section>
          ) : null}
          <section className="card">
            <h2 className="section">Details</h2>
            <dl className="kv">
              <dt>Valid until</dt>
              <dd>{formatDate(q.valid_until)}</dd>
              <dt>Payment terms</dt>
              <dd>{q.payment_terms ?? "—"}</dd>
              <dt>Delivery terms</dt>
              <dd>{q.delivery_terms ?? "—"}</dd>
              <dt>Created</dt>
              <dd>
                {formatDateTime(q.created_at)} · {q.created_by?.full_name ?? "—"}
              </dd>
              {q.sent_at ? (
                <>
                  <dt>Sent</dt>
                  <dd>{formatDateTime(q.sent_at)}</dd>
                </>
              ) : null}
              {q.decided_at ? (
                <>
                  <dt>Customer answer</dt>
                  <dd>
                    {formatDateTime(q.decided_at)}
                    {q.customer_reference ? ` · ${q.customer_reference}` : ""}
                    {q.customer_decision_note ? ` · ${q.customer_decision_note}` : ""}
                  </dd>
                </>
              ) : null}
            </dl>
            {q.notes ? <p style={{ whiteSpace: "pre-wrap" }}>{q.notes}</p> : null}
          </section>
        </div>
      </div>
    </>
  );
}

function Revisions({ quotationId }: { quotationId: string }) {
  const [items, setItems] = useState<Revision[] | null>(null);
  useEffect(() => {
    api<{ items: Revision[] }>(`/quotations/${quotationId}/revisions`)
      .then(({ data }) => setItems(data.items))
      .catch(() => setItems([]));
  }, [quotationId]);
  return (
    <section className="card">
      <h2 className="section">Earlier revisions</h2>
      {items === null ? <Loading /> : null}
      <ol className="timeline">
        {items?.map((r) => (
          <li key={r.revision}>
            <strong>Revision {r.revision}</strong>
            <span className="muted small">
              {QUOTATION_STATUS_LABELS[r.status as keyof typeof QUOTATION_STATUS_LABELS] ?? r.status} · total{" "}
              {r.snapshot.total ? `${r.snapshot.currency ?? ""} ${r.snapshot.total}` : "—"}
            </span>
            <div className="small">
              Revised {formatDateTime(r.revised_at)} by {r.revised_by?.full_name ?? "—"}: {r.reason}
            </div>
            {r.snapshot.lines?.length ? (
              <div className="muted small">
                {r.snapshot.lines.map((l) => `${l.sku} × ${l.quantity} @ ${l.unit_price}${Number(l.discount_percent) ? ` −${l.discount_percent}%` : ""}`).join("; ")}
              </div>
            ) : null}
          </li>
        ))}
      </ol>
    </section>
  );
}
