"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";

import { FollowUp, LeadStatusBadge, useAssignees } from "@/components/Crm";
import { ErrorNotice, Loading, NoAccess } from "@/components/States";
import { ApiError, api, newIdempotencyKey } from "@/lib/api";
import {
  ACTIVITY_TYPES,
  LEAD_STATUS_LABELS,
  LEAD_TRANSITIONS,
  ORGANISATION_TYPES,
  fromLocalInput,
  humanise,
  matchReasons,
  toLocalInput,
  type Activity,
  type LeadDetail,
  type LeadStatus,
  type Organisation,
} from "@/lib/crm";
import { formatDateTime } from "@/lib/format";
import { useSession } from "@/lib/session";

type Load = { status: "loading" } | { status: "error"; error: ApiError } | { status: "ok"; lead: LeadDetail };

const etagOf = (lead: LeadDetail) => `"${lead.version}"`;

export default function LeadDetailPage() {
  const { id } = useParams<{ id: string }>();
  const { can } = useSession();
  const [load, setLoad] = useState<Load>({ status: "loading" });
  const [activities, setActivities] = useState<Activity[]>([]);
  const [notice, setNotice] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    try {
      const [lead, acts] = await Promise.all([
        api<LeadDetail>(`/leads/${id}`),
        api<{ items: Activity[] }>(`/leads/${id}/activities`),
      ]);
      setLoad({ status: "ok", lead: lead.data });
      setActivities(acts.data.items);
    } catch (error) {
      if (error instanceof ApiError) setLoad({ status: "error", error });
      else throw error;
    }
  }, [id]);

  useEffect(() => {
    if (!can("crm.leads.read")) return;
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void refresh();
  }, [refresh, can]);

  if (!can("crm.leads.read")) return <NoAccess what="leads" />;
  if (load.status === "loading") return <Loading />;
  if (load.status === "error") return <ErrorNotice error={load.error} onRetry={() => void refresh()} />;
  const { lead } = load;
  const closed = lead.status === "converted";
  const pending = lead.possible_matches.filter((m) => m.status === "pending");

  const changed = (message: string) => {
    setNotice(message);
    void refresh();
  };

  return (
    <>
      <p className="small" style={{ margin: "0 0 8px" }}>
        <Link href="/crm/leads">← Leads</Link>
      </p>
      <div className="page-header">
        <div>
          <h1 style={{ marginBottom: 4 }}>{lead.name ?? lead.organisation_name ?? lead.lead_number}</h1>
          <p className="muted" style={{ margin: 0 }}>
            {lead.lead_number} · <LeadStatusBadge status={lead.status} /> · Owner:{" "}
            {lead.owner?.full_name ?? "unassigned"}
          </p>
        </div>
      </div>

      {notice ? (
        <p className="notice notice-ok" role="status">
          {notice}
        </p>
      ) : null}
      {closed && lead.organisation_id ? (
        <p className="notice notice-ok">
          Converted {lead.converted_at ? formatDateTime(lead.converted_at) : ""}.{" "}
          <Link href={`/crm/customers/${lead.organisation_id}`}>Open the customer</Link>
        </p>
      ) : null}

      {lead.possible_matches.length ? (
        <DuplicateReview lead={lead} canReview={can("crm.duplicates.review")} onChanged={changed} />
      ) : null}

      <div className="split">
        <div className="stack">
          <section className="card" aria-labelledby="details-h">
            <h2 id="details-h" className="section">
              Details
            </h2>
            <dl className="kv">
              <dt>Phone</dt>
              <dd>{lead.phone ?? "—"}</dd>
              <dt>Email</dt>
              <dd>{lead.email ?? "—"}</dd>
              <dt>Business</dt>
              <dd>
                {lead.organisation_name ?? "—"}
                {lead.organisation_type ? ` (${humanise(lead.organisation_type)})` : ""}
              </dd>
              {lead.gstin ? (
                <>
                  <dt>GSTIN</dt>
                  <dd>{lead.gstin}</dd>
                </>
              ) : null}
              <dt>Source</dt>
              <dd>
                {lead.source_name ?? "—"}
                {lead.source_detail ? ` · ${lead.source_detail}` : ""}
                {lead.campaign ? ` · campaign ${lead.campaign}` : ""}
              </dd>
              <dt>Crop interest</dt>
              <dd>{lead.crop_interest.length ? lead.crop_interest.join(", ") : "—"}</dd>
              <dt>Priority</dt>
              <dd>{humanise(lead.priority)}</dd>
              <dt>Next follow-up</dt>
              <dd>
                <FollowUp at={lead.next_follow_up_at} />
              </dd>
              {lead.lost_reason ? (
                <>
                  <dt>Closed because</dt>
                  <dd>{lead.lost_reason}</dd>
                </>
              ) : null}
              <dt>Notes</dt>
              <dd style={{ whiteSpace: "pre-wrap" }}>{lead.notes ?? "—"}</dd>
              <dt>Captured</dt>
              <dd>{formatDateTime(lead.created_at)}</dd>
            </dl>
            {can("crm.leads.manage") && !closed ? (
              <EditDetails key={lead.version} lead={lead} onSaved={changed} />
            ) : null}
          </section>

          <section className="card" aria-labelledby="timeline-h">
            <h2 id="timeline-h" className="section">
              Activity
            </h2>
            {can("crm.leads.manage") && !closed ? <LogActivity leadId={lead.id} onLogged={changed} /> : null}
            {activities.length ? (
              <ol className="timeline" style={{ marginTop: 16 }}>
                {activities.map((a) => (
                  <li key={a.id}>
                    <strong>{a.subject}</strong>
                    <span className="muted small">
                      {a.occurred_at ? formatDateTime(a.occurred_at) : formatDateTime(a.created_at)}
                      {a.created_by_name ? ` · ${a.created_by_name}` : ""}
                    </span>
                    {a.outcome ? <div>{a.outcome}</div> : null}
                    {a.notes ? <div className="muted small" style={{ whiteSpace: "pre-wrap" }}>{a.notes}</div> : null}
                    {a.next_follow_up_at ? (
                      <div className="small">Follow up {formatDateTime(a.next_follow_up_at)}</div>
                    ) : null}
                  </li>
                ))}
              </ol>
            ) : (
              <p className="muted small">No activity recorded yet.</p>
            )}
          </section>
        </div>

        <div className="stack">
          {can("crm.leads.manage") && !closed ? <UpdateLead key={lead.version} lead={lead} onSaved={changed} /> : null}
          {can("crm.leads.convert") && lead.status === "qualified" ? (
            pending.length ? (
              <p className="notice notice-warn">
                Conversion waits for the duplicate review above, so no second customer account is created.
              </p>
            ) : (
              <ConvertLead key={lead.version} lead={lead} onConflict={changed} />
            )
          ) : null}
          {can("crm.leads.convert") && !closed && lead.status !== "qualified" ? (
            <p className="muted small card">Mark the lead qualified to convert it into a customer.</p>
          ) : null}
        </div>
      </div>
    </>
  );
}

function DuplicateReview({
  lead,
  canReview,
  onChanged,
}: {
  lead: LeadDetail;
  canReview: boolean;
  onChanged: (message: string) => void;
}) {
  const [error, setError] = useState<ApiError | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [note, setNote] = useState("");
  const pending = lead.possible_matches.some((m) => m.status === "pending");

  async function resolve(matchId: string, decision: "confirmed" | "dismissed") {
    setBusy(matchId);
    setError(null);
    try {
      await api(`/leads/${lead.id}/duplicate-matches/${matchId}/resolve`, {
        method: "POST",
        body: { decision, note: note.trim() || undefined },
      });
      setNote("");
      onChanged(decision === "confirmed" ? "Match confirmed." : "Match dismissed.");
    } catch (err) {
      if (err instanceof ApiError) setError(err);
      else throw err;
    } finally {
      setBusy(null);
    }
  }

  return (
    <section className={`card ${pending ? "notice-warn" : ""}`} aria-labelledby="dupes-h" style={{ marginBottom: 16 }}>
      <h2 id="dupes-h" className="section">
        {pending ? "Possible duplicates — review needed" : "Duplicate review"}
      </h2>
      <p className="small" style={{ marginTop: 0 }}>
        Confirm a match if it is the same customer or enquiry; dismiss it if not. Confirming an open lead closes this
        one as a duplicate. Nothing is merged automatically.
      </p>
      <ul className="stack-sm" style={{ paddingLeft: 18 }}>
        {lead.possible_matches.map((m) => (
          <li key={m.id}>
            {m.organisation_id ? "Customer " : "Lead "}
            <Link href={m.organisation_id ? `/crm/customers/${m.organisation_id}` : `/crm/leads/${m.lead_id}`}>
              {m.label || "record"}
            </Link>{" "}
            <span className="muted small">— {matchReasons(m.match_reason)}</span>{" "}
            {m.status === "pending" ? (
              canReview ? (
                <span className="row" style={{ display: "inline-flex", gap: 6 }}>
                  <button
                    className="btn btn-secondary"
                    type="button"
                    disabled={busy !== null}
                    onClick={() => void resolve(m.id, "confirmed")}
                  >
                    Same — confirm
                  </button>
                  <button
                    className="btn btn-secondary"
                    type="button"
                    disabled={busy !== null}
                    onClick={() => void resolve(m.id, "dismissed")}
                  >
                    Different — dismiss
                  </button>
                </span>
              ) : (
                <span className="badge badge-warn">Awaiting review by a sales manager</span>
              )
            ) : (
              <span className="badge">
                {humanise(m.status)}
                {m.resolved_by ? ` by ${m.resolved_by.full_name}` : ""}
                {m.resolution_note ? ` — ${m.resolution_note}` : ""}
              </span>
            )}
          </li>
        ))}
      </ul>
      {canReview && pending ? (
        <label className="small">
          Note for the decision (optional)
          <input value={note} maxLength={1000} onChange={(e) => setNote(e.target.value)} />
        </label>
      ) : null}
      {error ? <ErrorNotice error={error} /> : null}
    </section>
  );
}

const DETAIL_FIELDS = ["name", "phone", "email", "organisation_name", "organisation_type", "gstin", "campaign"] as const;
type DetailField = (typeof DETAIL_FIELDS)[number];

/** Correct typos in the captured details. Changing phone, email, GSTIN or business name re-runs duplicate matching. */
function EditDetails({ lead, onSaved }: { lead: LeadDetail; onSaved: (message: string) => void }) {
  const initial: Record<DetailField, string> = {
    name: lead.name ?? "",
    phone: lead.phone ?? "",
    email: lead.email ?? "",
    organisation_name: lead.organisation_name ?? "",
    organisation_type: lead.organisation_type ?? "",
    gstin: lead.gstin ?? "",
    campaign: lead.campaign ?? "",
  };
  const initialCrops = lead.crop_interest.join(", ");
  const [form, setForm] = useState(initial);
  const [crops, setCrops] = useState(initialCrops);
  const [error, setError] = useState<ApiError | null>(null);
  const [busy, setBusy] = useState(false);
  const set = (field: DetailField) => (e: { target: { value: string } }) => setForm({ ...form, [field]: e.target.value });

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    const body: Record<string, unknown> = {};
    for (const field of DETAIL_FIELDS) {
      const value = form[field].trim();
      if (value !== initial[field]) body[field] = value === "" ? null : value;
    }
    if (crops.trim() !== initialCrops) {
      body.crop_interest = crops
        .split(",")
        .map((c) => c.trim())
        .filter(Boolean);
    }
    if (!Object.keys(body).length) return;
    setBusy(true);
    setError(null);
    try {
      const { data } = await api<LeadDetail>(`/leads/${lead.id}`, { method: "PATCH", body, ifMatch: etagOf(lead) });
      const flagged = data.duplicate_check === "possible_duplicate" && lead.duplicate_check !== "possible_duplicate";
      const cleared = lead.duplicate_check === "possible_duplicate" && data.duplicate_check !== "possible_duplicate";
      onSaved(
        flagged
          ? "Details corrected. The new details match an existing record, so the lead needs duplicate review."
          : cleared
            ? "Details corrected. The earlier possible duplicates no longer match and were cleared."
            : "Details corrected.",
      );
    } catch (err) {
      if (err instanceof ApiError) setError(err);
      else throw err;
    } finally {
      setBusy(false);
    }
  }

  return (
    <details style={{ marginTop: 12 }}>
      <summary style={{ cursor: "pointer" }} className="small">
        Correct details
      </summary>
      <form className="stack" style={{ marginTop: 8 }} onSubmit={submit} aria-label="Correct lead details">
        <div className="row">
          <label style={{ flex: "2 1 200px" }}>
            Contact name
            <input required maxLength={200} value={form.name} onChange={set("name")} />
          </label>
          <label style={{ flex: "1 1 160px" }}>
            Phone
            <input type="tel" inputMode="tel" maxLength={30} value={form.phone} onChange={set("phone")} />
          </label>
          <label style={{ flex: "1 1 200px" }}>
            Email
            <input type="email" value={form.email} onChange={set("email")} />
          </label>
        </div>
        <div className="row">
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
          <label style={{ flex: "1 1 170px" }}>
            GSTIN
            <input maxLength={15} value={form.gstin} onChange={set("gstin")} />
          </label>
        </div>
        <div className="row">
          <label style={{ flex: "2 1 220px" }}>
            Crop interest <span className="muted small">(comma-separated)</span>
            <input value={crops} onChange={(e) => setCrops(e.target.value)} />
          </label>
          <label style={{ flex: "1 1 160px" }}>
            Campaign
            <input maxLength={120} value={form.campaign} onChange={set("campaign")} />
          </label>
        </div>
        {error ? (
          error.status === 412 ? (
            <p className="notice notice-warn" role="alert">
              Someone else changed this lead. Reload the page and try again.
            </p>
          ) : (
            <ErrorNotice error={error} />
          )
        ) : null}
        <div className="row" style={{ alignItems: "center" }}>
          <button
            className="btn btn-secondary"
            type="submit"
            disabled={busy || !form.name.trim() || !(form.phone.trim() || form.email.trim())}
          >
            {busy ? "Saving…" : "Save corrections"}
          </button>
          <span className="muted small">Changing phone, email, GSTIN or business name re-checks for duplicates.</span>
        </div>
      </form>
    </details>
  );
}

function UpdateLead({ lead, onSaved }: { lead: LeadDetail; onSaved: (message: string) => void }) {
  const { can, state } = useSession();
  const myId = state.status === "signed-in" ? state.me.employee_id : "";
  const canAssign = can("crm.leads.assign");
  const assignees = useAssignees(canAssign);
  const [status, setStatus] = useState<LeadStatus>(lead.status);
  const [lostReason, setLostReason] = useState(lead.lost_reason ?? "");
  const [priority, setPriority] = useState(lead.priority);
  const [followUp, setFollowUp] = useState(lead.next_follow_up_at ? toLocalInput(new Date(lead.next_follow_up_at)) : "");
  const [owner, setOwner] = useState(lead.owner_id ?? "");
  const [error, setError] = useState<ApiError | null>(null);
  const [busy, setBusy] = useState(false);
  const closing = status === "lost" || status === "junk";

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    const body: Record<string, unknown> = {};
    if (status !== lead.status) body.status = status;
    if (closing && lostReason.trim() !== (lead.lost_reason ?? "")) body.lost_reason = lostReason.trim();
    if (priority !== lead.priority) body.priority = priority;
    const followUpIso = fromLocalInput(followUp) ?? null;
    const currentFollowUp = lead.next_follow_up_at ? new Date(lead.next_follow_up_at).toISOString() : null;
    if (followUpIso !== currentFollowUp) body.next_follow_up_at = followUpIso;
    if (owner !== (lead.owner_id ?? "")) body.owner_id = owner || null;
    if (!Object.keys(body).length) return;
    setBusy(true);
    setError(null);
    try {
      await api(`/leads/${lead.id}`, { method: "PATCH", body, ifMatch: etagOf(lead) });
      onSaved("Lead updated.");
    } catch (err) {
      if (err instanceof ApiError) setError(err);
      else throw err;
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="card" aria-labelledby="update-h">
      <h2 id="update-h" className="section">
        Update
      </h2>
      <form className="stack" onSubmit={submit}>
        <label>
          Status
          <select value={status} onChange={(e) => setStatus(e.target.value as LeadStatus)}>
            <option value={lead.status}>{LEAD_STATUS_LABELS[lead.status]}</option>
            {LEAD_TRANSITIONS[lead.status].map((s) => (
              <option key={s} value={s}>
                {LEAD_STATUS_LABELS[s]}
              </option>
            ))}
          </select>
        </label>
        {closing ? (
          <label>
            Reason
            <input required maxLength={500} value={lostReason} onChange={(e) => setLostReason(e.target.value)} />
          </label>
        ) : null}
        <label>
          Priority
          <select value={priority} onChange={(e) => setPriority(e.target.value as LeadDetail["priority"])}>
            <option value="low">Low</option>
            <option value="normal">Normal</option>
            <option value="high">High</option>
            <option value="urgent">Urgent</option>
          </select>
        </label>
        <label>
          Next follow-up
          <input type="datetime-local" value={followUp} onChange={(e) => setFollowUp(e.target.value)} />
        </label>
        {canAssign ? (
          <label>
            Owner
            <select value={owner} onChange={(e) => setOwner(e.target.value)}>
              <option value="">Unassigned</option>
              {assignees.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.full_name}
                </option>
              ))}
            </select>
          </label>
        ) : !lead.owner_id ? (
          <button className="btn btn-secondary" type="button" onClick={() => setOwner(myId)} disabled={owner === myId}>
            {owner === myId ? "Will be assigned to you" : "Take this lead"}
          </button>
        ) : null}
        {error ? <ErrorNotice error={error} /> : null}
        <div>
          <button className="btn btn-primary" type="submit" disabled={busy}>
            {busy ? "Saving…" : "Save changes"}
          </button>
        </div>
      </form>
    </section>
  );
}

function LogActivity({ leadId, onLogged }: { leadId: string; onLogged: (message: string) => void }) {
  const [type, setType] = useState<string>("call");
  const [when, setWhen] = useState(() => toLocalInput(new Date()));
  const [outcome, setOutcome] = useState("");
  const [notes, setNotes] = useState("");
  const [followUp, setFollowUp] = useState("");
  const [key, setKey] = useState(newIdempotencyKey);
  const [error, setError] = useState<ApiError | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api(`/leads/${leadId}/activities`, {
        method: "POST",
        idempotencyKey: key,
        body: {
          activity_type: type,
          occurred_at: fromLocalInput(when),
          outcome: outcome.trim() || undefined,
          notes: notes.trim() || undefined,
          next_follow_up_at: fromLocalInput(followUp),
        },
      });
      setOutcome("");
      setNotes("");
      setFollowUp("");
      setWhen(toLocalInput(new Date()));
      setKey(newIdempotencyKey());
      onLogged("Activity recorded.");
    } catch (err) {
      if (!(err instanceof ApiError)) throw err;
      setError(err);
      if (err.code !== "NETWORK_ERROR") setKey(newIdempotencyKey());
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="stack" onSubmit={submit} aria-label="Log an activity">
      <div className="row">
        <label style={{ flex: "1 1 120px" }}>
          Type
          <select value={type} onChange={(e) => setType(e.target.value)}>
            {ACTIVITY_TYPES.map((t) => (
              <option key={t.value} value={t.value}>
                {t.label}
              </option>
            ))}
          </select>
        </label>
        <label style={{ flex: "1 1 180px" }}>
          When
          <input type="datetime-local" required value={when} onChange={(e) => setWhen(e.target.value)} />
        </label>
        <label style={{ flex: "2 1 200px" }}>
          Outcome
          <input maxLength={500} value={outcome} onChange={(e) => setOutcome(e.target.value)} />
        </label>
      </div>
      <div className="row">
        <label style={{ flex: "2 1 240px" }}>
          Notes
          <textarea rows={2} maxLength={4000} value={notes} onChange={(e) => setNotes(e.target.value)} />
        </label>
        <label style={{ flex: "1 1 180px" }}>
          Next follow-up
          <input type="datetime-local" value={followUp} onChange={(e) => setFollowUp(e.target.value)} />
        </label>
      </div>
      {error ? <ErrorNotice error={error} /> : null}
      <div>
        <button className="btn btn-secondary" type="submit" disabled={busy || !when}>
          {busy ? "Saving…" : "Log activity"}
        </button>
      </div>
    </form>
  );
}

function ConvertLead({ lead, onConflict }: { lead: LeadDetail; onConflict: (message: string) => void }) {
  const router = useRouter();
  const [mode, setMode] = useState<"existing" | "new">(lead.matched_organisation_id ? "existing" : "new");
  const [orgId, setOrgId] = useState(lead.matched_organisation_id ?? "");
  const [search, setSearch] = useState(lead.organisation_name ?? lead.phone ?? "");
  const [results, setResults] = useState<Organisation[]>([]);
  const [name, setName] = useState(lead.organisation_name ?? lead.name ?? "");
  const [orgType, setOrgType] = useState(lead.organisation_type ?? "");
  const [key, setKey] = useState(newIdempotencyKey);
  const [error, setError] = useState<ApiError | null>(null);
  const [busy, setBusy] = useState(false);

  async function find() {
    setError(null);
    try {
      const { data } = await api<{ items: Organisation[] }>("/organisations", { query: { q: search, page_size: 10 } });
      setResults(data.items);
    } catch (err) {
      if (err instanceof ApiError) setError(err);
      else throw err;
    }
  }

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    const body =
      mode === "existing"
        ? { existing_organisation_id: orgId }
        : {
            create_organisation: {
              name: name.trim(),
              organisation_type: orgType,
              phone: lead.phone,
              email: lead.email,
              gstin: lead.gstin,
            },
            primary_contact: { name: lead.name ?? name.trim(), phone: lead.phone, email: lead.email },
          };
    try {
      const { data } = await api<{ organisation_id: string }>(`/leads/${lead.id}/convert`, {
        method: "POST",
        body,
        idempotencyKey: key,
      });
      router.push(`/crm/customers/${data.organisation_id}`);
    } catch (err) {
      if (!(err instanceof ApiError)) throw err;
      if (err.code !== "NETWORK_ERROR") setKey(newIdempotencyKey());
      if (err.code === "POSSIBLE_DUPLICATE") {
        onConflict("Possible existing customers were found and added to the duplicate review. Review them first.");
        return;
      }
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="card" aria-labelledby="convert-h">
      <h2 id="convert-h" className="section">
        Convert to customer
      </h2>
      <form className="stack" onSubmit={submit}>
        <div className="segmented" role="group" aria-label="Customer account">
          <button type="button" aria-pressed={mode === "new"} onClick={() => setMode("new")}>
            New customer
          </button>
          <button type="button" aria-pressed={mode === "existing"} onClick={() => setMode("existing")}>
            Existing customer
          </button>
        </div>
        {mode === "new" ? (
          <>
            <label>
              Customer name
              <input required maxLength={200} value={name} onChange={(e) => setName(e.target.value)} />
            </label>
            <label>
              Customer type
              <select required value={orgType} onChange={(e) => setOrgType(e.target.value)}>
                <option value="">Choose…</option>
                {ORGANISATION_TYPES.map((t) => (
                  <option key={t.value} value={t.value}>
                    {t.label}
                  </option>
                ))}
              </select>
            </label>
            <p className="muted small" style={{ margin: 0 }}>
              The lead&apos;s phone, email and GSTIN are copied, and {lead.name ?? "the contact"} becomes the primary
              contact. Existing customers are checked again before anything is created.
            </p>
          </>
        ) : (
          <>
            {lead.matched_organisation_id && orgId === lead.matched_organisation_id ? (
              <p className="small" style={{ margin: 0 }}>
                Linking to the customer confirmed in the duplicate review.
              </p>
            ) : null}
            <div className="row">
              <label style={{ flex: "1 1 160px" }}>
                Find customer
                <input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Name, phone or GSTIN" />
              </label>
              <button className="btn btn-secondary" type="button" onClick={() => void find()}>
                Search
              </button>
            </div>
            {results.length ? (
              <label>
                Customer
                <select required value={orgId} onChange={(e) => setOrgId(e.target.value)}>
                  <option value="">Choose…</option>
                  {results.map((o) => (
                    <option key={o.id} value={o.id}>
                      {o.name} ({humanise(o.organisation_type)})
                    </option>
                  ))}
                </select>
              </label>
            ) : null}
          </>
        )}
        {error ? <ErrorNotice error={error} /> : null}
        <div>
          <button
            className="btn btn-primary"
            type="submit"
            disabled={busy || (mode === "new" ? !name.trim() || !orgType : !orgId)}
          >
            {busy ? "Converting…" : "Convert"}
          </button>
        </div>
      </form>
    </section>
  );
}
