"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { ErrorNotice } from "@/components/States";
import { ApiError, api, newIdempotencyKey } from "@/lib/api";
import {
  LEAD_STATUS_LABELS,
  ORGANISATION_TYPES,
  fromLocalInput,
  isOverdue,
  matchReasons,
  type CaptureResult,
  type EmployeeRef,
  type Lead,
  type LeadSource,
  type LeadStatus,
} from "@/lib/crm";
import { formatDateTime } from "@/lib/format";
import { useSession } from "@/lib/session";

export function LeadStatusBadge({ status }: { status: LeadStatus }) {
  const tone =
    status === "converted" || status === "qualified"
      ? "badge-ok"
      : status === "lost" || status === "junk"
        ? "badge-danger"
        : "";
  return <span className={`badge ${tone}`}>{LEAD_STATUS_LABELS[status]}</span>;
}

export function FollowUp({ at }: { at?: string }) {
  if (!at) return <span className="muted">—</span>;
  return isOverdue(at) ? (
    <span className="badge badge-warn" title="Overdue">
      {formatDateTime(at)}
    </span>
  ) : (
    <span>{formatDateTime(at)}</span>
  );
}

/** Active lead sources, loaded once per mount. */
export function useLeadSources(): LeadSource[] {
  const [sources, setSources] = useState<LeadSource[]>([]);
  useEffect(() => {
    api<{ items: LeadSource[] }>("/lead-sources")
      .then(({ data }) => setSources(data.items.filter((s) => s.is_active)))
      .catch(() => setSources([]));
  }, []);
  return sources;
}

/** Employees a lead can be assigned to; empty unless the viewer may assign leads. */
export function useAssignees(enabled: boolean): EmployeeRef[] {
  const [people, setPeople] = useState<EmployeeRef[]>([]);
  useEffect(() => {
    if (!enabled) return;
    api<{ items: EmployeeRef[] }>("/lead-assignees")
      .then(({ data }) => setPeople(data.items))
      .catch(() => setPeople([]));
  }, [enabled]);
  return people;
}

export function LeadTable({ leads, showFollowUp = true }: { leads: Lead[]; showFollowUp?: boolean }) {
  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>
            <th>Lead</th>
            <th>Status</th>
            <th>Owner</th>
            {showFollowUp ? <th>Next follow-up</th> : null}
            <th>Source</th>
            <th>Captured</th>
          </tr>
        </thead>
        <tbody>
          {leads.map((lead) => (
            <tr key={lead.id}>
              <td>
                <Link className="row-link" href={`/crm/leads/${lead.id}`}>
                  <strong>{lead.name ?? lead.organisation_name ?? lead.lead_number}</strong>
                </Link>
                <div className="muted small">
                  {lead.lead_number}
                  {lead.organisation_name && lead.name ? ` · ${lead.organisation_name}` : ""}
                  {lead.phone ? ` · ${lead.phone}` : ""}
                </div>
                {lead.duplicate_check === "possible_duplicate" ? (
                  <span className="badge badge-warn small">Possible duplicate</span>
                ) : null}
              </td>
              <td>
                <LeadStatusBadge status={lead.status} />
              </td>
              <td className="small">{lead.owner?.full_name ?? <span className="muted">Unassigned</span>}</td>
              {showFollowUp ? (
                <td className="small">
                  <FollowUp at={lead.next_follow_up_at} />
                </td>
              ) : null}
              <td className="small">{lead.source_name ?? "—"}</td>
              <td className="small" style={{ whiteSpace: "nowrap" }}>
                {formatDateTime(lead.created_at)}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

const EMPTY_CAPTURE = {
  name: "",
  phone: "",
  email: "",
  organisation_name: "",
  organisation_type: "",
  source: "",
  crop_interest: "",
  priority: "normal",
  next_follow_up_at: "",
  owner_id: "",
  notes: "",
};

/** Fast lead capture (build prompt section 10). Duplicates are flagged, never merged. */
export function CaptureLead({ onCaptured }: { onCaptured: (result: CaptureResult) => void }) {
  const { can } = useSession();
  const canAssign = can("crm.leads.assign");
  const sources = useLeadSources();
  const assignees = useAssignees(canAssign);
  const [form, setForm] = useState(EMPTY_CAPTURE);
  // One key per intended capture: a retry after a network failure reuses it.
  const [key, setKey] = useState(newIdempotencyKey);
  const [error, setError] = useState<ApiError | null>(null);
  const [busy, setBusy] = useState(false);
  const set = (field: keyof typeof EMPTY_CAPTURE) => (e: { target: { value: string } }) =>
    setForm({ ...form, [field]: e.target.value });

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    const body: Record<string, unknown> = {
      name: form.name,
      source: form.source,
      priority: form.priority,
      crop_interest: form.crop_interest
        .split(",")
        .map((c) => c.trim())
        .filter(Boolean),
    };
    for (const field of ["phone", "email", "organisation_name", "organisation_type", "owner_id", "notes"] as const) {
      if (form[field].trim()) body[field] = form[field].trim();
    }
    const followUp = fromLocalInput(form.next_follow_up_at);
    if (followUp) body.next_follow_up_at = followUp;
    try {
      const { data } = await api<CaptureResult>("/leads", { method: "POST", body, idempotencyKey: key });
      setForm({ ...EMPTY_CAPTURE, source: form.source });
      setKey(newIdempotencyKey());
      onCaptured(data);
    } catch (err) {
      if (!(err instanceof ApiError)) throw err;
      setError(err);
      if (err.code !== "NETWORK_ERROR") setKey(newIdempotencyKey());
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="stack" onSubmit={submit} aria-label="Capture a lead">
      <div className="row">
        <label style={{ flex: "2 1 200px" }}>
          Contact name
          <input required maxLength={200} value={form.name} onChange={set("name")} autoComplete="off" />
        </label>
        <label style={{ flex: "1 1 160px" }}>
          Phone
          <input type="tel" inputMode="tel" maxLength={30} value={form.phone} onChange={set("phone")} />
        </label>
        <label style={{ flex: "1 1 200px" }}>
          Email
          <input type="email" value={form.email} onChange={set("email")} />
        </label>
        <label style={{ flex: "1 1 160px" }}>
          Source
          <select required value={form.source} onChange={set("source")}>
            <option value="">Choose…</option>
            {sources.map((s) => (
              <option key={s.code} value={s.code}>
                {s.name}
              </option>
            ))}
          </select>
        </label>
      </div>
      <details>
        <summary className="small" style={{ cursor: "pointer" }}>
          More details (business, interest, follow-up{canAssign ? ", owner" : ""})
        </summary>
        <div className="row" style={{ marginTop: 8 }}>
          <label style={{ flex: "2 1 200px" }}>
            Business name
            <input maxLength={200} value={form.organisation_name} onChange={set("organisation_name")} />
          </label>
          <label style={{ flex: "1 1 160px" }}>
            Customer type
            <select value={form.organisation_type} onChange={set("organisation_type")}>
              <option value="">Not known</option>
              {ORGANISATION_TYPES.map((t) => (
                <option key={t.value} value={t.value}>
                  {t.label}
                </option>
              ))}
            </select>
          </label>
          <label style={{ flex: "2 1 200px" }}>
            Crop interest <span className="muted small">(comma-separated)</span>
            <input value={form.crop_interest} onChange={set("crop_interest")} />
          </label>
          <label style={{ flex: "1 1 120px" }}>
            Priority
            <select value={form.priority} onChange={set("priority")}>
              <option value="low">Low</option>
              <option value="normal">Normal</option>
              <option value="high">High</option>
              <option value="urgent">Urgent</option>
            </select>
          </label>
          <label style={{ flex: "1 1 200px" }}>
            Next follow-up
            <input type="datetime-local" value={form.next_follow_up_at} onChange={set("next_follow_up_at")} />
          </label>
          {canAssign ? (
            <label style={{ flex: "1 1 200px" }}>
              Owner
              <select value={form.owner_id} onChange={set("owner_id")}>
                <option value="">Unassigned</option>
                {assignees.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.full_name}
                  </option>
                ))}
              </select>
            </label>
          ) : null}
          <label style={{ flex: "1 1 100%" }}>
            Notes
            <textarea rows={2} maxLength={4000} value={form.notes} onChange={set("notes")} />
          </label>
        </div>
      </details>
      {error ? <ErrorNotice error={error} /> : null}
      <div className="row" style={{ alignItems: "center" }}>
        <button
          className="btn btn-primary"
          type="submit"
          disabled={busy || !form.name.trim() || !form.source || !(form.phone.trim() || form.email.trim())}
        >
          {busy ? "Saving…" : "Capture lead"}
        </button>
        <span className="muted small">A phone number or email is required so duplicates can be found.</span>
      </div>
    </form>
  );
}

export function CaptureOutcome({ result }: { result: CaptureResult }) {
  const href = `/crm/leads/${result.lead.id}`;
  if (result.duplicate_check === "new_record") {
    return (
      <p className="notice notice-ok" role="status">
        Captured <Link href={href}>{result.lead.lead_number}</Link>. No existing customer or open lead matched.
      </p>
    );
  }
  return (
    <div className="notice notice-warn" role="status">
      <strong>
        Captured <Link href={href}>{result.lead.lead_number}</Link>, flagged as a possible duplicate.
      </strong>
      <p>Nothing was merged. A sales manager reviews these matches on the lead before it can be converted:</p>
      <ul>
        {result.possible_matches.map((m) => (
          <li key={`${m.organisation_id ?? ""}${m.lead_id ?? ""}`}>
            {m.label || "Existing record"} — {matchReasons(m.match_reason)}
          </li>
        ))}
      </ul>
    </div>
  );
}
