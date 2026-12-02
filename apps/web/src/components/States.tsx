import type { ApiError } from "@/lib/api";

export function Loading({ label = "Loading…" }: { label?: string }) {
  return (
    <div className="state" role="status" aria-live="polite">
      <span className="spinner" aria-hidden="true" />
      {label}
    </div>
  );
}

export function Empty({ title, children }: { title: string; children?: React.ReactNode }) {
  return (
    <div className="state state-empty">
      <strong>{title}</strong>
      {children ? <p>{children}</p> : null}
    </div>
  );
}

export function NoAccess({ what }: { what: string }) {
  return (
    <div className="notice notice-warn" role="alert">
      <strong>You don’t have access to {what}.</strong>
      <p>Ask an administrator if you need it.</p>
    </div>
  );
}

export function ErrorNotice({ error, onRetry }: { error: ApiError; onRetry?: () => void }) {
  const denied = error.status === 403;
  return (
    <div className={`notice ${denied ? "notice-warn" : "notice-error"}`} role="alert">
      <strong>{denied ? "You don’t have access" : "Something went wrong"}</strong>
      <p>{error.message}</p>
      {error.fieldErrors.length > 0 ? (
        <ul>
          {error.fieldErrors.map((f) => (
            <li key={`${f.field}:${f.message}`}>
              <code>{f.field || "request"}</code>: {f.message}
            </li>
          ))}
        </ul>
      ) : null}
      <p className="muted small">
        Code {error.code}
        {error.requestId ? (
          <>
            {" "}· Request ID <code>{error.requestId}</code>
          </>
        ) : null}
      </p>
      {onRetry && !denied ? (
        <button type="button" className="btn btn-secondary" onClick={onRetry}>
          Try again
        </button>
      ) : null}
    </div>
  );
}
