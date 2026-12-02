"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { Empty, ErrorNotice, Loading, NoAccess } from "@/components/States";
import {
  ApiError,
  api,
  newIdempotencyKey,
  type Employee,
  type PageMeta,
  type Role,
  type RoleAssignment,
} from "@/lib/api";
import {
  EMPTY_TARGETS,
  SCOPE_OPTIONS,
  needsTarget,
  scopeLabel,
  targetPath,
  targetsFor,
  type ScopeTargets,
  type ScopeType,
} from "@/lib/scopes";
import { useSession } from "@/lib/session";

type LoadState =
  | { status: "loading" }
  | { status: "error"; error: ApiError }
  | { status: "ok"; items: Employee[]; meta: PageMeta };

export default function EmployeesPage() {
  const { can, state: session, refresh: refreshSession } = useSession();
  const [query, setQuery] = useState("");
  const [applied, setApplied] = useState("");
  const [state, setState] = useState<LoadState>({ status: "loading" });
  const [roles, setRoles] = useState<Role[]>([]);
  const [targets, setTargets] = useState<ScopeTargets>(EMPTY_TARGETS);
  const [notice, setNotice] = useState<string | null>(null);
  const canRead = can("admin.employees.read");
  const canManage = can("admin.employees.manage");
  const canAssign = can("admin.roles.assign");
  const myId = session.status === "signed-in" ? session.me.employee_id : null;

  const load = useCallback(async () => {
    setState({ status: "loading" });
    try {
      const { data } = await api<{ items: Employee[]; meta: PageMeta }>("/admin/employees", {
        query: { q: applied, page_size: 100 },
      });
      setState({ status: "ok", ...data });
    } catch (error) {
      if (error instanceof ApiError) setState({ status: "error", error });
      else throw error;
    }
  }, [applied]);

  useEffect(() => {
    if (!canRead) return;
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void load();
  }, [load, canRead]);

  useEffect(() => {
    if (!canRead) return;
    api<ScopeTargets>("/admin/scope-targets")
      .then(({ data }) => setTargets(data))
      .catch(() => setTargets(EMPTY_TARGETS));
  }, [canRead]);

  useEffect(() => {
    if (!canAssign) return;
    api<{ items: Role[] }>("/admin/roles")
      .then(({ data }) => setRoles(data.items.filter((r) => r.is_active)))
      .catch(() => setRoles([]));
  }, [canAssign]);

  async function afterChange(message: string, employeeId?: string) {
    setNotice(message);
    await load();
    if (employeeId && employeeId === myId) await refreshSession();
  }

  if (!canRead) return <NoAccess what="employee records" />;

  return (
    <>
      <div className="page-header">
        <div>
          <h1>Employees &amp; roles</h1>
          <p className="muted">Employee records, their sign-in link, and role grants with the records each grant reaches.</p>
        </div>
      </div>

      {notice ? (
        <p className="notice notice-ok" role="status">
          {notice}
        </p>
      ) : null}

      {canManage ? <CreateEmployee onCreated={(e) => void afterChange(`Created ${e.full_name}.`)} /> : null}

      <form
        className="row"
        style={{ margin: "16px 0" }}
        onSubmit={(e) => {
          e.preventDefault();
          setApplied(query.trim());
        }}
      >
        <label style={{ flex: "1 1 240px" }}>
          Search
          <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Name, code or email" />
        </label>
        <button className="btn btn-secondary" type="submit">
          Search
        </button>
      </form>

      {state.status === "loading" ? <Loading /> : null}
      {state.status === "error" ? <ErrorNotice error={state.error} onRetry={() => void load()} /> : null}
      {state.status === "ok" && state.items.length === 0 ? (
        <Empty title="No employees found.">{canManage ? "Create the first employee record above." : null}</Empty>
      ) : null}
      {state.status === "ok" && state.items.length > 0 ? (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Employee</th>
                <th>Status</th>
                <th>Sign-in</th>
                <th>Roles</th>
                {canAssign ? <th>Grant role</th> : null}
              </tr>
            </thead>
            <tbody>
              {state.items.map((employee) => (
                <tr key={employee.id}>
                  <td>
                    <strong>{employee.full_name}</strong>
                    <div className="muted small">
                      {employee.employee_code ?? "no code"}
                      {employee.work_email ? ` · ${employee.work_email}` : ""}
                    </div>
                  </td>
                  <td>
                    <span className={`badge ${employee.employment_status === "active" ? "badge-ok" : ""}`}>
                      {employee.employment_status}
                    </span>
                  </td>
                  <td className="small">{employee.idp_subject ? "Linked" : <span className="muted">Not linked</span>}</td>
                  <td>
                    <RoleList
                      employee={employee}
                      targets={targets}
                      canRevoke={canAssign}
                      onRevoked={(a) => void afterChange(`Revoked ${a.role_name} from ${employee.full_name}.`, employee.id)}
                    />
                  </td>
                  {canAssign ? (
                    <td>
                      <GrantRole
                        employee={employee}
                        roles={roles}
                        targets={targets}
                        onGranted={(a) => void afterChange(`Granted ${a.role_name} to ${employee.full_name}.`, employee.id)}
                      />
                    </td>
                  ) : null}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
    </>
  );
}

function CreateEmployee({ onCreated }: { onCreated: (e: Employee) => void }) {
  const [form, setForm] = useState({ full_name: "", employee_code: "", work_email: "" });
  // One key per intended creation: a retried submit of the same form reuses it.
  const [key, setKey] = useState(newIdempotencyKey);
  const [error, setError] = useState<ApiError | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    const body = Object.fromEntries(Object.entries(form).filter(([, v]) => v.trim() !== "")) as Record<string, string>;
    try {
      const { data } = await api<Employee>("/admin/employees", { method: "POST", body, idempotencyKey: key });
      setForm({ full_name: "", employee_code: "", work_email: "" });
      setKey(newIdempotencyKey());
      onCreated(data);
    } catch (err) {
      if (!(err instanceof ApiError)) throw err;
      setError(err);
      if (err.code !== "NETWORK_ERROR") setKey(newIdempotencyKey()); // only reuse the key for retries
    } finally {
      setBusy(false);
    }
  }

  return (
    <details className="card">
      <summary style={{ cursor: "pointer", fontWeight: 600 }}>Add employee</summary>
      <form className="stack" style={{ marginTop: 12 }} onSubmit={submit}>
        <div className="row">
          <label style={{ flex: "2 1 220px" }}>
            Full name
            <input required maxLength={200} value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })} />
          </label>
          <label style={{ flex: "1 1 140px" }}>
            Employee code
            <input maxLength={40} value={form.employee_code} onChange={(e) => setForm({ ...form, employee_code: e.target.value })} />
          </label>
          <label style={{ flex: "2 1 220px" }}>
            Work email
            <input type="email" value={form.work_email} onChange={(e) => setForm({ ...form, work_email: e.target.value })} />
          </label>
        </div>
        <p className="muted small" style={{ margin: 0 }}>
          The single sign-on link (identity-provider subject) is added once GBO’s identity provider is chosen.
        </p>
        {error ? <ErrorNotice error={error} /> : null}
        <div>
          <button className="btn btn-primary" type="submit" disabled={busy || !form.full_name.trim()}>
            {busy ? "Saving…" : "Create employee"}
          </button>
        </div>
      </form>
    </details>
  );
}

function RoleList({
  employee,
  targets,
  canRevoke,
  onRevoked,
}: {
  employee: Employee;
  targets: ScopeTargets;
  canRevoke: boolean;
  onRevoked: (a: RoleAssignment) => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [pending, setPending] = useState<RoleAssignment | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [busy, setBusy] = useState(false);

  if (employee.role_assignments.length === 0) return <span className="muted small">None</span>;

  async function confirmRevoke() {
    if (!pending) return;
    setBusy(true);
    setError(null);
    try {
      await api(`/admin/employees/${employee.id}/role-assignments/${pending.id}`, { method: "DELETE" });
      dialog.current?.close();
      onRevoked(pending);
    } catch (err) {
      if (err instanceof ApiError) setError(err);
      else throw err;
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <div className="tags">
        {employee.role_assignments.map((a) => (
          <span key={a.id} className="badge">
            {a.role_name}
            {a.scope_type !== "company" ? ` (${scopeLabel(a.scope_type, a.scope_id, targets)})` : ""}
            {canRevoke ? (
              <button
                type="button"
                className="btn-link"
                aria-label={`Revoke ${a.role_name}`}
                onClick={() => {
                  setPending(a);
                  setError(null);
                  dialog.current?.showModal();
                }}
              >
                ×
              </button>
            ) : null}
          </span>
        ))}
      </div>
      <dialog ref={dialog} aria-labelledby={`revoke-${employee.id}`}>
        <h2 id={`revoke-${employee.id}`} style={{ marginTop: 0 }}>
          Revoke role?
        </h2>
        <p>
          Remove <strong>{pending?.role_name}</strong>
          {pending && pending.scope_type !== "company" ? ` (${scopeLabel(pending.scope_type, pending.scope_id, targets)})` : ""} from {employee.full_name}. They lose its access on their next
          request. This is recorded in the audit log.
        </p>
        {error ? <ErrorNotice error={error} /> : null}
        <div className="row">
          <button className="btn btn-danger" type="button" disabled={busy} onClick={() => void confirmRevoke()}>
            {busy ? "Revoking…" : "Revoke"}
          </button>
          <button className="btn btn-secondary" type="button" onClick={() => dialog.current?.close()}>
            Cancel
          </button>
        </div>
      </dialog>
    </>
  );
}

function GrantRole({
  employee,
  roles,
  targets,
  onGranted,
}: {
  employee: Employee;
  roles: Role[];
  targets: ScopeTargets;
  onGranted: (a: RoleAssignment) => void;
}) {
  const [roleCode, setRoleCode] = useState("");
  const [scope, setScope] = useState<ScopeType>("company");
  const [scopeId, setScopeId] = useState("");
  const [key, setKey] = useState(newIdempotencyKey);
  const [error, setError] = useState<ApiError | null>(null);
  const [busy, setBusy] = useState(false);
  // A company-wide grant already covers every narrower scope of the same role.
  const held = new Set(employee.role_assignments.filter((a) => a.scope_type === "company").map((a) => a.role_code));
  const allOfKind = targetsFor(scope, targets);
  // Tree order: each territory directly after its parent ("State", then "State › District").
  const choices = allOfKind
    .filter((t) => t.is_active)
    .map((t) => ({ ...t, path: targetPath(t, allOfKind) }))
    .sort((a, b) => a.path.localeCompare(b.path));
  const hint = SCOPE_OPTIONS.find((o) => o.value === scope)?.hint ?? "";
  const ready = Boolean(roleCode) && (!needsTarget(scope) || Boolean(scopeId));

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const { data } = await api<RoleAssignment>(`/admin/employees/${employee.id}/role-assignments`, {
        method: "POST",
        body: { role_code: roleCode, scope_type: scope, ...(needsTarget(scope) ? { scope_id: scopeId } : {}) },
        idempotencyKey: key,
      });
      setRoleCode("");
      setScope("company");
      setScopeId("");
      setKey(newIdempotencyKey());
      onGranted(data);
    } catch (err) {
      if (!(err instanceof ApiError)) throw err;
      setError(err);
      if (err.code !== "NETWORK_ERROR") setKey(newIdempotencyKey());
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="stack-sm" onSubmit={submit} aria-label={`Grant a role to ${employee.full_name}`}>
      <div className="row" style={{ gap: 8 }}>
        <label className="sr-only" htmlFor={`grant-${employee.id}`}>
          Role to grant
        </label>
        <select id={`grant-${employee.id}`} value={roleCode} onChange={(e) => setRoleCode(e.target.value)}>
          <option value="">Choose role…</option>
          {roles
            .filter((r) => !held.has(r.code))
            .map((r) => (
              <option key={r.code} value={r.code}>
                {r.name}
              </option>
            ))}
        </select>
        <label className="sr-only" htmlFor={`scope-${employee.id}`}>
          Scope
        </label>
        <select
          id={`scope-${employee.id}`}
          value={scope}
          onChange={(e) => {
            setScope(e.target.value as ScopeType);
            setScopeId("");
          }}
        >
          {SCOPE_OPTIONS.map((o) => (
            <option key={o.value} value={o.value}>
              {o.label}
            </option>
          ))}
        </select>
        {needsTarget(scope) ? (
          <>
            <label className="sr-only" htmlFor={`target-${employee.id}`}>
              Which {scope}
            </label>
            <select id={`target-${employee.id}`} value={scopeId} onChange={(e) => setScopeId(e.target.value)}>
              <option value="">{choices.length ? `Choose ${scope}…` : `No ${scope} set up yet`}</option>
              {choices.map((t) => (
                <option key={t.id} value={t.id}>
                  {t.path}
                </option>
              ))}
            </select>
          </>
        ) : null}
        <button className="btn btn-secondary" type="submit" disabled={busy || !ready}>
          Grant
        </button>
      </div>
      <span className="muted small">{hint}</span>
      {error ? <ErrorNotice error={error} /> : null}
    </form>
  );
}
