"use client";

import { useCallback, useEffect, useState } from "react";

import { CaptureLead, CaptureOutcome, LeadTable } from "@/components/Crm";
import { Empty, ErrorNotice, Loading, NoAccess } from "@/components/States";
import { ApiError, api } from "@/lib/api";
import type { CaptureResult, LeadPage, LeadStatus } from "@/lib/crm";
import { useSession } from "@/lib/session";

const OPEN: LeadStatus[] = ["new", "assigned", "contacted", "qualified"];
const STATUS_FILTERS: { value: string; label: string; statuses?: LeadStatus[] }[] = [
  { value: "open", label: "Open", statuses: OPEN },
  { value: "new", label: "New", statuses: ["new"] },
  { value: "qualified", label: "Qualified", statuses: ["qualified"] },
  { value: "converted", label: "Converted", statuses: ["converted"] },
  { value: "closed", label: "Lost or junk", statuses: ["lost", "junk"] },
  { value: "all", label: "All" },
];
type Owner = "mine" | "anyone" | "unassigned";
type Load = { status: "loading" } | { status: "error"; error: ApiError } | { status: "ok"; page: LeadPage };

export default function LeadsPage() {
  const { can, state: session } = useSession();
  const me = session.status === "signed-in" ? session.me : null;
  // An executive limited to their own records only ever sees "mine".
  const ownOnly = Boolean(me?.grants.every((g) => g.permission !== "crm.leads.read" || g.scope_type === "assigned_records"));
  const [query, setQuery] = useState("");
  const [applied, setApplied] = useState("");
  const [statusFilter, setStatusFilter] = useState("open");
  const [owner, setOwner] = useState<Owner>("anyone");
  const [reviewOnly, setReviewOnly] = useState(false);
  const [page, setPage] = useState(1);
  const [load, setLoad] = useState<Load>({ status: "loading" });
  const [captured, setCaptured] = useState<CaptureResult | null>(null);
  const canRead = can("crm.leads.read");
  const myId = me?.employee_id;

  const fetchLeads = useCallback(async () => {
    setLoad({ status: "loading" });
    try {
      const { data } = await api<LeadPage>("/leads", {
        query: {
          q: applied,
          status: STATUS_FILTERS.find((f) => f.value === statusFilter)?.statuses,
          owner_id: owner === "mine" ? myId : undefined,
          unassigned: owner === "unassigned",
          duplicate_check: reviewOnly ? "possible_duplicate" : undefined,
          page,
          page_size: 25,
        },
      });
      setLoad({ status: "ok", page: data });
    } catch (error) {
      if (error instanceof ApiError) setLoad({ status: "error", error });
      else throw error;
    }
  }, [applied, statusFilter, owner, reviewOnly, page, myId]);

  useEffect(() => {
    if (!canRead) return;
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void fetchLeads();
  }, [fetchLeads, canRead]);

  if (!canRead) return <NoAccess what="leads" />;

  return (
    <>
      <div className="page-header">
        <div>
          <h1>Leads</h1>
          <p className="muted">Capture, assign and follow up enquiries until they become customers.</p>
        </div>
      </div>

      {can("crm.leads.capture") ? (
        <section className="card" aria-labelledby="capture-h" style={{ marginBottom: 16 }}>
          <h2 id="capture-h" className="section">
            Capture a lead
          </h2>
          <CaptureLead
            onCaptured={(result) => {
              setCaptured(result);
              setPage(1);
              void fetchLeads();
            }}
          />
          {captured ? (
            <div style={{ marginTop: 12 }}>
              <CaptureOutcome result={captured} />
            </div>
          ) : null}
        </section>
      ) : null}

      <form
        className="row"
        style={{ marginBottom: 12 }}
        onSubmit={(e) => {
          e.preventDefault();
          setPage(1);
          setApplied(query.trim());
        }}
      >
        <label style={{ flex: "2 1 220px" }}>
          Search
          <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Name, phone, email, lead no." />
        </label>
        <label style={{ flex: "1 1 140px" }}>
          Status
          <select
            value={statusFilter}
            onChange={(e) => {
              setPage(1);
              setStatusFilter(e.target.value);
            }}
          >
            {STATUS_FILTERS.map((f) => (
              <option key={f.value} value={f.value}>
                {f.label}
              </option>
            ))}
          </select>
        </label>
        {!ownOnly ? (
          <label style={{ flex: "1 1 140px" }}>
            Owner
            <select
              value={owner}
              onChange={(e) => {
                setPage(1);
                setOwner(e.target.value as Owner);
              }}
            >
              <option value="anyone">Anyone</option>
              <option value="mine">Mine</option>
              <option value="unassigned">Unassigned</option>
            </select>
          </label>
        ) : null}
        <label className="small" style={{ flexDirection: "row", alignItems: "center", gap: 6, display: "flex" }}>
          <input
            type="checkbox"
            checked={reviewOnly}
            onChange={(e) => {
              setPage(1);
              setReviewOnly(e.target.checked);
            }}
          />
          Needs duplicate review
        </label>
        <button className="btn btn-secondary" type="submit">
          Search
        </button>
      </form>

      {load.status === "loading" ? <Loading /> : null}
      {load.status === "error" ? <ErrorNotice error={load.error} onRetry={() => void fetchLeads()} /> : null}
      {load.status === "ok" && load.page.items.length === 0 ? <Empty title="No leads match these filters." /> : null}
      {load.status === "ok" && load.page.items.length > 0 ? (
        <>
          <LeadTable leads={load.page.items} />
          <div className="row" style={{ marginTop: 12, alignItems: "center" }}>
            <button className="btn btn-secondary" disabled={page <= 1} onClick={() => setPage(page - 1)}>
              Previous
            </button>
            <span className="muted small">
              Page {load.page.meta.page} · {load.page.meta.total} leads
            </span>
            <button className="btn btn-secondary" disabled={!load.page.meta.has_more} onClick={() => setPage(page + 1)}>
              Next
            </button>
          </div>
        </>
      ) : null}
    </>
  );
}
