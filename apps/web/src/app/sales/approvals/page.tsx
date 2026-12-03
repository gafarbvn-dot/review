"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import { StatusBadge } from "@/components/Sales";
import { Empty, ErrorNotice, Loading, NoAccess } from "@/components/States";
import { ApiError, api } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { approvalReasons, isDecimal, type ApprovalRequest, type Paged, type Policy } from "@/lib/sales";
import { useSession } from "@/lib/session";

type Load = { status: "loading" } | { status: "error"; error: ApiError } | { status: "ok"; data: Paged<ApprovalRequest> };

const FILTERS = [
  { label: "Waiting", statuses: ["pending"] },
  { label: "Decided", statuses: ["approved", "rejected"] },
  { label: "All", statuses: [] as string[] },
];

export default function ApprovalsPage() {
  const { can } = useSession();
  const canDecide = can("sales.approvals.decide");
  const canPolicy = can("sales.approval_policy.manage");
  const [filter, setFilter] = useState(0);
  const [page, setPage] = useState(1);
  const [load, setLoad] = useState<Load>({ status: "loading" });

  const refresh = useCallback(async () => {
    setLoad({ status: "loading" });
    try {
      const { data } = await api<Paged<ApprovalRequest>>("/approval-requests", {
        query: { status: FILTERS[filter]?.statuses, page, page_size: 25 },
      });
      setLoad({ status: "ok", data });
    } catch (error) {
      if (error instanceof ApiError) setLoad({ status: "error", error });
      else throw error;
    }
  }, [filter, page]);

  useEffect(() => {
    if (!canDecide) return;
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void refresh();
  }, [refresh, canDecide]);

  if (!canDecide && !canPolicy) return <NoAccess what="sales approvals" />;

  return (
    <>
      <div className="page-header">
        <div>
          <h1>Sales approvals</h1>
          <p className="muted">Discounts and prices that need a manager’s decision. You cannot approve your own request.</p>
        </div>
      </div>
      <div className="split">
        <div className="stack">
          {canDecide ? (
            <>
              <div className="segmented" role="group" aria-label="Filter approvals">
                {FILTERS.map((f, i) => (
                  <button
                    key={f.label}
                    type="button"
                    aria-pressed={filter === i}
                    onClick={() => {
                      setPage(1);
                      setFilter(i);
                    }}
                  >
                    {f.label}
                  </button>
                ))}
              </div>
              {load.status === "loading" ? <Loading /> : null}
              {load.status === "error" ? <ErrorNotice error={load.error} onRetry={() => void refresh()} /> : null}
              {load.status === "ok" && load.data.items.length === 0 ? <Empty title="Nothing waiting for a decision." /> : null}
              {load.status === "ok"
                ? load.data.items.map((r) => <RequestCard key={`${r.id}-${r.version}`} request={r} onDecided={() => void refresh()} />)
                : null}
              {load.status === "ok" && (load.data.meta.has_more || page > 1) ? (
                <div className="row" style={{ alignItems: "center" }}>
                  <button className="btn btn-secondary" disabled={page <= 1} onClick={() => setPage(page - 1)}>
                    Previous
                  </button>
                  <span className="muted small">Page {load.data.meta.page}</span>
                  <button className="btn btn-secondary" disabled={!load.data.meta.has_more} onClick={() => setPage(page + 1)}>
                    Next
                  </button>
                </div>
              ) : null}
            </>
          ) : null}
        </div>
        <div className="stack">
          <PolicyCard canEdit={canPolicy} />
        </div>
      </div>
    </>
  );
}

function RequestCard({ request: r, onDecided }: { request: ApprovalRequest; onDecided: () => void }) {
  const { state } = useSession();
  const myId = state.status === "signed-in" ? state.me.employee_id : undefined;
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const own = myId !== undefined && r.requested_by?.id === myId;
  const href = r.document_type === "quotation" ? `/sales/quotations/${r.document_id}` : `/sales/orders/${r.document_id}`;

  async function decide(decision: "approve" | "reject") {
    setBusy(true);
    setError(null);
    try {
      await api(`/approval-requests/${r.id}/decide`, {
        method: "POST",
        body: { decision, note: note.trim() || undefined },
        ifMatch: `"${r.version}"`,
      });
      onDecided();
    } catch (err) {
      if (!(err instanceof ApiError)) throw err;
      setError(err);
      setBusy(false);
    }
  }

  const s = r.snapshot;
  return (
    <section className="card stack-sm">
      <div className="row" style={{ justifyContent: "space-between", alignItems: "baseline" }}>
        <div>
          <strong>
            <Link href={href}>{r.document_number}</Link>
          </strong>
          {r.document_revision && r.document_revision > 1 ? <span className="muted small"> · rev {r.document_revision}</span> : null}
          <span className="muted small"> · {r.document_type === "quotation" ? "Quotation" : "Sales order"}</span>
          <div className="small">
            <Link href={`/crm/customers/${r.organisation_id}`}>{r.organisation_name}</Link>
          </div>
        </div>
        <StatusBadge status={r.status === "pending" ? "pending_approval" : r.status} label={r.status === "pending" ? "Waiting" : r.status[0]!.toUpperCase() + r.status.slice(1)} />
      </div>
      <p className="small">
        <strong>Why:</strong> {approvalReasons(r.reasons)}
      </p>
      {s.lines?.length ? (
        <div className="table-wrap">
          <table className="small">
            <thead>
              <tr>
                <th>SKU</th>
                <th style={{ textAlign: "right" }}>Qty</th>
                <th style={{ textAlign: "right" }}>Price</th>
                <th style={{ textAlign: "right" }}>Disc.</th>
                <th style={{ textAlign: "right" }}>Line</th>
              </tr>
            </thead>
            <tbody>
              {s.lines.map((l) => (
                <tr key={l.line_no}>
                  <td>{l.sku}</td>
                  <td style={{ textAlign: "right" }}>
                    {l.quantity} {l.unit}
                  </td>
                  <td style={{ textAlign: "right" }}>{l.unit_price}</td>
                  <td style={{ textAlign: "right" }}>{Number(l.discount_percent) ? `${l.discount_percent}%` : "—"}</td>
                  <td style={{ textAlign: "right" }}>{l.line_total}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
      <p className="small">
        Total {s.currency} {s.total ?? "—"} · requested by {r.requested_by?.full_name ?? "—"} on {formatDateTime(r.requested_at)}
      </p>
      {r.status === "pending" ? (
        own ? (
          <p className="muted small">This is your own request; another approver must decide it.</p>
        ) : (
          <>
            <label>
              Note <span className="muted small">(required to reject)</span>
              <textarea rows={2} maxLength={1000} value={note} onChange={(e) => setNote(e.target.value)} />
            </label>
            <div className="row">
              <button className="btn btn-primary" disabled={busy} onClick={() => void decide("approve")}>
                Approve
              </button>
              <button className="btn btn-danger" disabled={busy || !note.trim()} onClick={() => void decide("reject")}>
                Reject
              </button>
            </div>
          </>
        )
      ) : (
        <p className="small">
          {r.decided_by?.full_name ?? "—"} · {r.decided_at ? formatDateTime(r.decided_at) : "—"}
          {r.decision_note ? ` · ${r.decision_note}` : ""}
        </p>
      )}
      {error ? <ErrorNotice error={error} /> : null}
    </section>
  );
}

function PolicyCard({ canEdit }: { canEdit: boolean }) {
  const [policy, setPolicy] = useState<Policy | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [editing, setEditing] = useState(false);
  const [limit, setLimit] = useState("");
  const [noList, setNoList] = useState(true);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api<Policy>("/approval-policy")
      .then(({ data }) => setPolicy(data))
      .catch((err) => {
        if (err instanceof ApiError) setError(err);
      });
  }, []);

  if (error && !policy) return <ErrorNotice error={error} />;
  if (!policy) return <Loading />;
  return (
    <section className="card stack-sm">
      <h2 className="section">Approval policy</h2>
      {!editing ? (
        <>
          <dl className="kv">
            <dt>Discount allowed without approval</dt>
            <dd>{Number(policy.discount_free_limit_percent)}%</dd>
            <dt>Lines with no list price</dt>
            <dd>{policy.require_approval_without_list_price ? "Need approval" : "Allowed"}</dd>
            <dt>Below list price</dt>
            <dd>Always needs approval</dd>
            <dt>Last changed</dt>
            <dd>
              {formatDateTime(policy.updated_at)}
              {policy.updated_by ? ` · ${policy.updated_by.full_name}` : ""}
            </dd>
          </dl>
          <p className="muted small">Provisional defaults (ADR 0006) until GBO confirms its discount thresholds.</p>
          {canEdit ? (
            <button
              className="btn btn-secondary"
              onClick={() => {
                setLimit(String(Number(policy.discount_free_limit_percent)));
                setNoList(policy.require_approval_without_list_price);
                setEditing(true);
              }}
            >
              Change policy
            </button>
          ) : null}
        </>
      ) : (
        <form
          className="stack-sm"
          onSubmit={async (e) => {
            e.preventDefault();
            setBusy(true);
            setError(null);
            try {
              const { data } = await api<Policy>("/approval-policy", {
                method: "PATCH",
                body: { discount_free_limit_percent: limit.trim(), require_approval_without_list_price: noList },
                ifMatch: `"${policy.version}"`,
              });
              setPolicy(data);
              setEditing(false);
            } catch (err) {
              if (!(err instanceof ApiError)) throw err;
              setError(err);
            } finally {
              setBusy(false);
            }
          }}
        >
          <label>
            Discount allowed without approval (%)
            <input inputMode="decimal" value={limit} onChange={(e) => setLimit(e.target.value)} />
          </label>
          <label className="row" style={{ alignItems: "center" }}>
            <input type="checkbox" checked={noList} onChange={(e) => setNoList(e.target.checked)} />
            Lines with no list price need approval
          </label>
          <div className="row">
            <button className="btn btn-primary" type="submit" disabled={busy || !isDecimal(limit, 2) || Number(limit) > 100}>
              {busy ? "Saving…" : "Save policy"}
            </button>
            <button className="btn btn-secondary" type="button" onClick={() => setEditing(false)}>
              Back
            </button>
          </div>
          {error ? <ErrorNotice error={error} /> : null}
        </form>
      )}
    </section>
  );
}
