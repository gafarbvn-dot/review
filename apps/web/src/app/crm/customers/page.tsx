"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import { Empty, ErrorNotice, Loading, NoAccess } from "@/components/States";
import { ApiError, api, newIdempotencyKey, type PageMeta } from "@/lib/api";
import { ORGANISATION_TYPES, humanise, matchReasons, type Organisation } from "@/lib/crm";
import { useSession } from "@/lib/session";

type Load =
  | { status: "loading" }
  | { status: "error"; error: ApiError }
  | { status: "ok"; items: Organisation[]; meta: PageMeta };

export default function CustomersPage() {
  const { can } = useSession();
  const [query, setQuery] = useState("");
  const [applied, setApplied] = useState("");
  const [type, setType] = useState("");
  const [page, setPage] = useState(1);
  const [load, setLoad] = useState<Load>({ status: "loading" });
  const canRead = can("crm.organisations.read");

  const fetchOrgs = useCallback(async () => {
    setLoad({ status: "loading" });
    try {
      const { data } = await api<{ items: Organisation[]; meta: PageMeta }>("/organisations", {
        query: { q: applied, organisation_type: type, page, page_size: 25 },
      });
      setLoad({ status: "ok", ...data });
    } catch (error) {
      if (error instanceof ApiError) setLoad({ status: "error", error });
      else throw error;
    }
  }, [applied, type, page]);

  useEffect(() => {
    if (!canRead) return;
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void fetchOrgs();
  }, [fetchOrgs, canRead]);

  if (!canRead) return <NoAccess what="customers" />;

  return (
    <>
      <div className="page-header">
        <div>
          <h1>Customers</h1>
          <p className="muted">Farmers, dealers, distributors and other accounts. Most are created by converting a lead.</p>
        </div>
      </div>
      {can("crm.organisations.manage") ? <CreateCustomer /> : null}
      <form
        className="row"
        style={{ margin: "16px 0 12px" }}
        onSubmit={(e) => {
          e.preventDefault();
          setPage(1);
          setApplied(query.trim());
        }}
      >
        <label style={{ flex: "2 1 220px" }}>
          Search
          <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Name, phone, email or GSTIN" />
        </label>
        <label style={{ flex: "1 1 160px" }}>
          Type
          <select
            value={type}
            onChange={(e) => {
              setPage(1);
              setType(e.target.value);
            }}
          >
            <option value="">All types</option>
            {ORGANISATION_TYPES.map((t) => (
              <option key={t.value} value={t.value}>
                {t.label}
              </option>
            ))}
          </select>
        </label>
        <button className="btn btn-secondary" type="submit">
          Search
        </button>
      </form>
      {load.status === "loading" ? <Loading /> : null}
      {load.status === "error" ? <ErrorNotice error={load.error} onRetry={() => void fetchOrgs()} /> : null}
      {load.status === "ok" && load.items.length === 0 ? <Empty title="No customers match." /> : null}
      {load.status === "ok" && load.items.length > 0 ? (
        <>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Customer</th>
                  <th>Type</th>
                  <th>Status</th>
                  <th>Account owner</th>
                </tr>
              </thead>
              <tbody>
                {load.items.map((o) => (
                  <tr key={o.id}>
                    <td>
                      <Link className="row-link" href={`/crm/customers/${o.id}`}>
                        <strong>{o.name}</strong>
                      </Link>
                      <div className="muted small">
                        {[o.phone, o.email, o.gstin].filter(Boolean).join(" · ") || "No contact details"}
                      </div>
                    </td>
                    <td className="small">{humanise(o.organisation_type)}</td>
                    <td>
                      <span className={`badge ${o.status === "active" ? "badge-ok" : o.status === "blocked" ? "badge-danger" : ""}`}>
                        {humanise(o.status)}
                      </span>
                    </td>
                    <td className="small">{o.owner?.full_name ?? <span className="muted">—</span>}</td>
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
              Page {load.meta.page} · {load.meta.total} customers
            </span>
            <button className="btn btn-secondary" disabled={!load.meta.has_more} onClick={() => setPage(page + 1)}>
              Next
            </button>
          </div>
        </>
      ) : null}
    </>
  );
}

type Match = { organisation_id?: string; label: string; match_reason: string };

function CreateCustomer() {
  const [form, setForm] = useState({ name: "", organisation_type: "", phone: "", email: "", gstin: "" });
  const [key, setKey] = useState(newIdempotencyKey);
  const [matches, setMatches] = useState<Match[] | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [busy, setBusy] = useState(false);
  const [created, setCreated] = useState<Organisation | null>(null);

  async function submit(acknowledge: boolean) {
    setBusy(true);
    setError(null);
    const body = Object.fromEntries(Object.entries(form).filter(([, v]) => v.trim() !== ""));
    try {
      const { data } = await api<Organisation>(`/organisations${acknowledge ? "?acknowledge_duplicates=true" : ""}`, {
        method: "POST",
        body,
        idempotencyKey: key,
      });
      setCreated(data);
      setMatches(null);
      setForm({ name: "", organisation_type: "", phone: "", email: "", gstin: "" });
      setKey(newIdempotencyKey());
    } catch (err) {
      if (!(err instanceof ApiError)) throw err;
      if (err.code !== "NETWORK_ERROR") setKey(newIdempotencyKey());
      if (err.code === "POSSIBLE_DUPLICATE") {
        setMatches((err.details?.possible_matches as Match[] | undefined) ?? []);
      } else {
        setError(err);
      }
    } finally {
      setBusy(false);
    }
  }

  const set = (field: keyof typeof form) => (e: { target: { value: string } }) => {
    setMatches(null);
    setForm({ ...form, [field]: e.target.value });
  };

  return (
    <details className="card">
      <summary style={{ cursor: "pointer", fontWeight: 600 }}>Add customer directly</summary>
      <form
        className="stack"
        style={{ marginTop: 12 }}
        onSubmit={(e) => {
          e.preventDefault();
          void submit(false);
        }}
      >
        <div className="row">
          <label style={{ flex: "2 1 220px" }}>
            Name
            <input required maxLength={200} value={form.name} onChange={set("name")} />
          </label>
          <label style={{ flex: "1 1 160px" }}>
            Type
            <select required value={form.organisation_type} onChange={set("organisation_type")}>
              <option value="">Choose…</option>
              {ORGANISATION_TYPES.map((t) => (
                <option key={t.value} value={t.value}>
                  {t.label}
                </option>
              ))}
            </select>
          </label>
          <label style={{ flex: "1 1 150px" }}>
            Phone
            <input type="tel" value={form.phone} onChange={set("phone")} />
          </label>
          <label style={{ flex: "1 1 200px" }}>
            Email
            <input type="email" value={form.email} onChange={set("email")} />
          </label>
          <label style={{ flex: "1 1 180px" }}>
            GSTIN
            <input maxLength={15} value={form.gstin} onChange={set("gstin")} />
          </label>
        </div>
        {matches ? (
          <div className="notice notice-warn" role="alert">
            <strong>This may already be a customer.</strong>
            <ul>
              {matches.map((m) => (
                <li key={m.organisation_id}>
                  <Link href={`/crm/customers/${m.organisation_id}`}>{m.label}</Link> — {matchReasons(m.match_reason)}
                </li>
              ))}
            </ul>
            <button className="btn btn-secondary" type="button" disabled={busy} onClick={() => void submit(true)}>
              It is a different business — create anyway
            </button>
            <p className="muted small">Creating anyway is recorded in the audit log.</p>
          </div>
        ) : null}
        {error ? <ErrorNotice error={error} /> : null}
        {created ? (
          <p className="notice notice-ok" role="status">
            Created <Link href={`/crm/customers/${created.id}`}>{created.name}</Link>.
          </p>
        ) : null}
        <div>
          <button className="btn btn-primary" type="submit" disabled={busy || !form.name.trim() || !form.organisation_type}>
            {busy ? "Saving…" : "Create customer"}
          </button>
        </div>
      </form>
    </details>
  );
}
