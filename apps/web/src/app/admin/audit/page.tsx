"use client";

import { useCallback, useEffect, useState } from "react";

import { Empty, ErrorNotice, Loading, NoAccess } from "@/components/States";
import { ApiError, api, type AuditEvent, type PageMeta } from "@/lib/api";
import { formatDateTime, shortId } from "@/lib/format";
import { useSession } from "@/lib/session";

type Filters = { entity_type: string; action: string };
type LoadState =
  | { status: "loading" }
  | { status: "error"; error: ApiError }
  | { status: "ok"; items: AuditEvent[]; meta: PageMeta };

const ACTIONS = ["", "insert", "update", "delete", "status_change", "access", "deny"];

export default function AuditPage() {
  const [filters, setFilters] = useState<Filters>({ entity_type: "", action: "" });
  const [applied, setApplied] = useState<Filters>(filters);
  const [page, setPage] = useState(1);
  const [state, setState] = useState<LoadState>({ status: "loading" });
  const canRead = useSession().can("audit.read");

  const load = useCallback(async () => {
    setState({ status: "loading" });
    try {
      const { data } = await api<{ items: AuditEvent[]; meta: PageMeta }>("/admin/audit-events", {
        query: { ...applied, page, page_size: 25 },
      });
      setState({ status: "ok", ...data });
    } catch (error) {
      if (error instanceof ApiError) setState({ status: "error", error });
      else throw error;
    }
  }, [applied, page]);

  useEffect(() => {
    if (!canRead) return;
    // Fetch on mount and whenever filters/page change.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void load();
  }, [load, canRead]);

  if (!canRead) return <NoAccess what="the audit log" />;

  return (
    <>
      <div className="page-header">
        <div>
          <h1>Audit log</h1>
          <p className="muted">Append-only record of security events and changes. Newest first.</p>
        </div>
      </div>

      <form
        className="row card"
        style={{ marginBottom: 16 }}
        onSubmit={(e) => {
          e.preventDefault();
          setPage(1);
          setApplied(filters);
        }}
      >
        <label>
          Entity (schema.table)
          <input
            value={filters.entity_type}
            onChange={(e) => setFilters({ ...filters, entity_type: e.target.value })}
            placeholder="core.employees"
          />
        </label>
        <label>
          Action
          <select value={filters.action} onChange={(e) => setFilters({ ...filters, action: e.target.value })}>
            {ACTIONS.map((a) => (
              <option key={a} value={a}>
                {a || "Any"}
              </option>
            ))}
          </select>
        </label>
        <button className="btn btn-secondary" type="submit">
          Apply filters
        </button>
      </form>

      {state.status === "loading" ? <Loading /> : null}
      {state.status === "error" ? <ErrorNotice error={state.error} onRetry={() => void load()} /> : null}
      {state.status === "ok" && state.items.length === 0 ? <Empty title="No audit events match these filters." /> : null}
      {state.status === "ok" && state.items.length > 0 ? (
        <>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>When</th>
                  <th>Action</th>
                  <th>Entity</th>
                  <th>Actor</th>
                  <th>Details</th>
                  <th>Request</th>
                </tr>
              </thead>
              <tbody>
                {state.items.map((e) => (
                  <tr key={e.id}>
                    <td style={{ whiteSpace: "nowrap" }}>{formatDateTime(e.occurred_at)}</td>
                    <td>
                      <span className={`badge ${e.action === "deny" ? "badge-warn" : ""}`}>{e.action}</span>
                    </td>
                    <td>
                      <code>{e.entity_type}</code>
                      <div className="muted small">{shortId(e.entity_id)}</div>
                    </td>
                    <td className="small">{e.actor_id ? shortId(e.actor_id) : e.actor_type}</td>
                    <td className="small">
                      {e.reason ? <div>{e.reason}</div> : null}
                      {e.change_summary.after ? <code>{JSON.stringify(e.change_summary.after)}</code> : null}
                      {!e.change_summary.after && e.change_summary.before ? (
                        <code>removed {JSON.stringify(e.change_summary.before)}</code>
                      ) : null}
                    </td>
                    <td className="small muted">{shortId(e.request_id)}</td>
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
              Page {state.meta.page} · {state.meta.total} events
            </span>
            <button className="btn btn-secondary" disabled={!state.meta.has_more} onClick={() => setPage(page + 1)}>
              Next
            </button>
          </div>
        </>
      ) : null}
    </>
  );
}
