"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { ErrorNotice } from "@/components/States";
import { ApiError, api, authMode, setDevEmployeeCode, type Me } from "@/lib/api";
import { useSession } from "@/lib/session";

export default function LoginPage() {
  const router = useRouter();
  const { state, refresh } = useSession();
  const [code, setCode] = useState("");
  const [error, setError] = useState<ApiError | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (state.status === "signed-in") router.replace("/");
  }, [state.status, router]);

  if (authMode() !== "dev") {
    return (
      <main className="centered">
        <div className="card" style={{ maxWidth: 480 }}>
          <h1>Sign in to GBO-IP</h1>
          <p>
            Single sign-on is not configured yet. GBO still has to choose the identity provider
            (Google Workspace, Microsoft Entra ID or another OIDC provider).
          </p>
          <p className="muted small">The API already validates OIDC tokens; this page will redirect to the provider once it is chosen.</p>
        </div>
      </main>
    );
  }

  async function onSubmit(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    setDevEmployeeCode(code.trim());
    try {
      await api<Me>("/me"); // verify before entering the app
      await refresh();
      router.replace("/");
    } catch (err) {
      setDevEmployeeCode(null);
      if (err instanceof ApiError) setError(err);
      else throw err;
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="centered">
      <form className="card stack" style={{ width: "min(420px, 100%)" }} onSubmit={onSubmit}>
        <div>
          <h1>Sign in to GBO-IP</h1>
          <p className="notice notice-warn small">
            <strong>Development sign-in.</strong> This mode exists only for local development and is
            refused by the server in staging and production.
          </p>
        </div>
        <label>
          Employee code
          <input
            name="employee_code"
            value={code}
            onChange={(e) => setCode(e.target.value)}
            autoComplete="off"
            required
            placeholder="e.g. DEV-ADMIN"
          />
        </label>
        {error ? <ErrorNotice error={error} /> : null}
        <button className="btn btn-primary" type="submit" disabled={busy || !code.trim()}>
          {busy ? "Signing in…" : "Sign in"}
        </button>
      </form>
    </main>
  );
}
