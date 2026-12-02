"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { ApiError, api } from "@/lib/api";
import { PHASE_NAMES, visibleNav } from "@/lib/navigation";
import { useSession } from "@/lib/session";

type Readiness = { state: "checking" } | { state: "ready"; version?: string } | { state: "down"; error: ApiError };

export default function HomePage() {
  const { state } = useSession();
  const [ready, setReady] = useState<Readiness>({ state: "checking" });

  useEffect(() => {
    const controller = new AbortController();
    api<{ status: string; version?: string }>("/ready", { signal: controller.signal })
      .then(({ data }) => setReady({ state: "ready", version: data.version }))
      .catch((error: unknown) => {
        if (error instanceof ApiError) setReady({ state: "down", error });
      });
    return () => controller.abort();
  }, []);

  if (state.status !== "signed-in") return null;
  const { me } = state;
  const modules = visibleNav(me.permissions);

  return (
    <>
      <div className="page-header">
        <div>
          <h1>Welcome, {me.full_name}</h1>
          <p className="muted">
            Signed in as <code>{me.employee_code ?? me.employee_id}</code> via {me.auth_method === "dev" ? "development sign-in" : "single sign-on"}
          </p>
        </div>
      </div>

      <div className="grid">
        <section className="card" aria-labelledby="roles-h">
          <h2 id="roles-h" style={{ marginTop: 0 }}>Your roles</h2>
          {me.roles.length ? (
            <div className="tags">
              {me.roles.map((r) => (
                <span key={r} className="badge">{r.replaceAll("_", " ")}</span>
              ))}
            </div>
          ) : (
            <p className="muted">No roles assigned yet. Ask an administrator to grant access.</p>
          )}
        </section>

        <section className="card" aria-labelledby="status-h">
          <h2 id="status-h" style={{ marginTop: 0 }}>System status</h2>
          {ready.state === "checking" ? <p className="muted">Checking…</p> : null}
          {ready.state === "ready" ? (
            <p>
              <span className="badge badge-ok">API ready</span> <span className="muted small">version {ready.version}</span>
            </p>
          ) : null}
          {ready.state === "down" ? (
            <p>
              <span className="badge badge-warn">Not ready</span> <span className="muted small">{ready.error.message}</span>
            </p>
          ) : null}
        </section>
      </div>

      <h2>Your modules</h2>
      {modules.length === 0 ? (
        <p className="muted">You don’t have access to any modules yet.</p>
      ) : (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Module</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {modules.map((m) => (
                <tr key={m.key}>
                  <td>
                    <Link href={m.href}>{m.label}</Link>
                  </td>
                  <td>
                    {m.built ? (
                      <span className="badge badge-ok">Available</span>
                    ) : (
                      <span className="muted">Not built yet — phase {m.phase}: {PHASE_NAMES[m.phase]}</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}
