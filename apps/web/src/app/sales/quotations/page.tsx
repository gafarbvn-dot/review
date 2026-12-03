"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import { StatusBadge } from "@/components/Sales";
import { Empty, ErrorNotice, Loading, NoAccess } from "@/components/States";
import { ApiError, api } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { QUOTATION_STATUS_LABELS, formatDate, formatMoney, type Paged, type Quotation, type QuotationStatus } from "@/lib/sales";
import { useSession } from "@/lib/session";

type Load = { status: "loading" } | { status: "error"; error: ApiError } | { status: "ok"; data: Paged<Quotation> };

const FILTERS: { label: string; statuses: QuotationStatus[] }[] = [
  { label: "Open", statuses: ["draft", "pending_approval", "approved", "sent"] },
  { label: "Accepted", statuses: ["accepted"] },
  { label: "Closed", statuses: ["converted", "rejected"] },
  { label: "All", statuses: [] },
];

export default function QuotationsPage() {
  const { can } = useSession();
  const canRead = can("sales.quotations.read");
  const [filter, setFilter] = useState(0);
  const [query, setQuery] = useState("");
  const [applied, setApplied] = useState("");
  const [page, setPage] = useState(1);
  const [load, setLoad] = useState<Load>({ status: "loading" });

  const refresh = useCallback(async () => {
    setLoad({ status: "loading" });
    try {
      const { data } = await api<Paged<Quotation>>("/quotations", {
        query: { status: FILTERS[filter]?.statuses, q: applied, page, page_size: 25 },
      });
      setLoad({ status: "ok", data });
    } catch (error) {
      if (error instanceof ApiError) setLoad({ status: "error", error });
      else throw error;
    }
  }, [filter, applied, page]);

  useEffect(() => {
    if (!canRead) return;
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void refresh();
  }, [refresh, canRead]);

  if (!canRead) return <NoAccess what="quotations" />;

  return (
    <>
      <div className="page-header">
        <div>
          <h1>Quotations</h1>
          <p className="muted">Draft, get approval, send, record the customer’s answer, then convert to an order.</p>
        </div>
        {can("sales.quotations.manage") ? (
          <Link className="btn btn-primary" href="/sales/quotations/new">
            New quotation
          </Link>
        ) : null}
      </div>
      <div className="row" style={{ marginBottom: 12 }}>
        <div className="segmented" role="group" aria-label="Filter quotations">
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
        <form
          className="row"
          style={{ flex: "1 1 260px" }}
          onSubmit={(e) => {
            e.preventDefault();
            setPage(1);
            setApplied(query.trim());
          }}
        >
          <label style={{ flex: "1 1 200px" }}>
            <span className="sr-only">Search</span>
            <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Number or customer" />
          </label>
          <button className="btn btn-secondary" type="submit">
            Search
          </button>
        </form>
      </div>
      {load.status === "loading" ? <Loading /> : null}
      {load.status === "error" ? <ErrorNotice error={load.error} onRetry={() => void refresh()} /> : null}
      {load.status === "ok" && load.data.items.length === 0 ? <Empty title="No quotations here." /> : null}
      {load.status === "ok" && load.data.items.length > 0 ? (
        <>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Quotation</th>
                  <th>Status</th>
                  <th style={{ textAlign: "right" }}>Total</th>
                  <th>Valid until</th>
                  <th>Created</th>
                </tr>
              </thead>
              <tbody>
                {load.data.items.map((q) => (
                  <tr key={q.id}>
                    <td>
                      <Link className="row-link" href={`/sales/quotations/${q.id}`}>
                        <strong>{q.quotation_number}</strong>
                      </Link>
                      {q.revision > 1 ? <span className="muted small"> · rev {q.revision}</span> : null}
                      <div className="muted small">{q.organisation_name}</div>
                    </td>
                    <td>
                      <StatusBadge status={q.status} label={QUOTATION_STATUS_LABELS[q.status]} />
                      {q.expired ? <span className="badge badge-warn small"> Expired</span> : null}
                    </td>
                    <td style={{ textAlign: "right", whiteSpace: "nowrap" }}>{formatMoney(q.total)}</td>
                    <td className="small">{formatDate(q.valid_until)}</td>
                    <td className="small" style={{ whiteSpace: "nowrap" }}>
                      {formatDateTime(q.created_at)}
                      <div className="muted">{q.created_by?.full_name}</div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="row" style={{ marginTop: 12, alignItems: "center" }}>
            <button className="btn btn-secondary" disabled={page <= 1} onClick={() => setPage(page - 1)}>
              Previous
            </button>
            <span className="muted small">
              Page {load.data.meta.page} · {load.data.meta.total} quotations
            </span>
            <button className="btn btn-secondary" disabled={!load.data.meta.has_more} onClick={() => setPage(page + 1)}>
              Next
            </button>
          </div>
        </>
      ) : null}
    </>
  );
}
