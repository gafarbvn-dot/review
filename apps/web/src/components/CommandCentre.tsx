"use client";

import { useCallback, useEffect, useState } from "react";

import { Empty, ErrorNotice, Loading } from "@/components/States";
import { ApiError, api } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { type Dashboard, type DashboardSection, type Downloaded, type Period, type ReportInfo, defaultPeriod, downloadReport, periodProblem, periodQuery } from "@/lib/reports";

export function PeriodForm({ period, onApply }: { period: Period; onApply: (p: Period) => void }) {
  const [draft, setDraft] = useState(period);
  const problem = periodProblem(draft);
  return (
    <form
      className="row"
      onSubmit={(e) => {
        e.preventDefault();
        if (!problem) onApply(draft);
      }}
    >
      <label>
        From
        <input type="date" value={draft.from} onChange={(e) => setDraft({ ...draft, from: e.target.value })} />
      </label>
      <label>
        To
        <input type="date" value={draft.to} onChange={(e) => setDraft({ ...draft, to: e.target.value })} />
      </label>
      <button className="btn btn-secondary" type="submit" disabled={problem !== null}>
        Apply
      </button>
      {problem ? <span className="muted small" role="alert">{problem}</span> : null}
    </form>
  );
}

export function useDashboard(period: Period) {
  const [state, setState] = useState<{ status: "loading" } | { status: "error"; error: ApiError } | { status: "ok"; data: Dashboard }>({ status: "loading" });
  const key = JSON.stringify(period);
  const refresh = useCallback(async () => {
    setState({ status: "loading" });
    try {
      const { data } = await api<Dashboard>("/intelligence/dashboard", { query: periodQuery(JSON.parse(key) as Period) });
      setState({ status: "ok", data });
    } catch (error) {
      if (error instanceof ApiError) setState({ status: "error", error });
      else throw error;
    }
  }, [key]);
  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void refresh();
  }, [refresh]);
  return { state, refresh };
}

export function SectionCard({ section }: { section: DashboardSection }) {
  return (
    <section className="card stack" aria-labelledby={`sec-${section.key}`}>
      <div>
        <h2 id={`sec-${section.key}`}>{section.title}</h2>
        <p className="muted small">
          Source: {section.source}. Scope: {section.scope}. As of {formatDateTime(section.as_of)}.
        </p>
      </div>
      <dl className="kpis">
        {section.kpis.map((k) => (
          <div key={k.key} className="kpi">
            <dt>{k.label}</dt>
            <dd>{k.value}</dd>
            <p className="muted small">{k.definition}</p>
          </div>
        ))}
      </dl>
      {section.breakdowns.map((b) => (
        <div key={b.title}>
          <h3>{b.title}</h3>
          {b.rows.length === 0 ? (
            <p className="muted">None.</p>
          ) : (
            <div className="table-wrap">
              <table>
                <tbody>
                  {b.rows.map((r) => (
                    <tr key={r.label}>
                      <td>{r.label.replaceAll("_", " ")}</td>
                      <td className="num">{r.count}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      ))}
    </section>
  );
}

export function DashboardView({ data }: { data: Dashboard }) {
  return (
    <div className="stack">
      <p className="notice notice-warn">{data.status_note}</p>
      {data.sections.length === 0 ? <Empty title="No sections for your access.">Your role does not include company-wide access to any module shown here.</Empty> : null}
      {data.sections.map((s) => (
        <SectionCard key={s.key} section={s} />
      ))}
      {data.omitted_sections.length > 0 ? (
        <p className="muted small">
          Not shown because you do not have company-wide access: {data.omitted_sections.join(", ")}.
        </p>
      ) : null}
      <ul className="muted small">
        {data.not_included.map((n) => (
          <li key={n}>{n}</li>
        ))}
      </ul>
    </div>
  );
}

export function CommandCentre() {
  const [period, setPeriod] = useState<Period>(() => defaultPeriod());
  const { state, refresh } = useDashboard(period);
  return (
    <>
      <div className="page-header">
        <div>
          <h1>Command Centre</h1>
          <p className="muted">Operational figures read live from the records. Draft definitions, awaiting management sign-off.</p>
        </div>
        <PeriodForm period={period} onApply={setPeriod} />
      </div>
      {state.status === "loading" ? <Loading /> : null}
      {state.status === "error" ? <ErrorNotice error={state.error} onRetry={() => void refresh()} /> : null}
      {state.status === "ok" ? <DashboardView data={state.data} /> : null}
    </>
  );
}

export function ReportsList() {
  const [period, setPeriod] = useState<Period>(() => defaultPeriod());
  const [state, setState] = useState<{ status: "loading" } | { status: "error"; error: ApiError } | { status: "ok"; data: ReportInfo[] }>({ status: "loading" });
  const [busy, setBusy] = useState<string | null>(null);
  const [result, setResult] = useState<{ report: string; done?: Downloaded; error?: ApiError } | null>(null);

  const load = useCallback(async () => {
    try {
      const { data } = await api<ReportInfo[]>("/reports");
      setState({ status: "ok", data });
    } catch (error) {
      if (error instanceof ApiError) setState({ status: "error", error });
      else throw error;
    }
  }, []);
  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void load();
  }, [load]);

  async function run(report: string) {
    setBusy(report);
    setResult(null);
    try {
      setResult({ report, done: await downloadReport(report, period) });
    } catch (error) {
      if (error instanceof ApiError) setResult({ report, error });
      else throw error;
    } finally {
      setBusy(null);
    }
  }

  return (
    <>
      <div className="page-header">
        <div>
          <h1>Reports</h1>
          <p className="muted">CSV downloads of recorded data. Every download is written to the audit log. At most 5,000 rows per file.</p>
        </div>
        <PeriodForm period={period} onApply={setPeriod} />
      </div>
      {state.status === "loading" ? <Loading /> : null}
      {state.status === "error" ? <ErrorNotice error={state.error} onRetry={() => void load()} /> : null}
      {state.status === "ok" && state.data.length === 0 ? <Empty title="No reports available for your access." /> : null}
      {result?.error ? <ErrorNotice error={result.error} /> : null}
      {result?.done ? (
        <p className="notice notice-ok" role="status">
          Downloaded {result.done.filename} ({result.done.rows} rows){result.done.truncated ? ". The file was cut at 5,000 rows: narrow the dates." : "."}
        </p>
      ) : null}
      {state.status === "ok" ? (
        <div className="grid">
          {state.data.map((r) => (
            <div key={r.key} className="card stack">
              <h2>{r.title}</h2>
              <p className="muted">{r.description}</p>
              <p className="muted small">{r.filters.includes("from_date") ? "Uses the dates above." : "Not date-filtered: shows the current position."}</p>
              <div>
                <button className="btn btn-primary" type="button" disabled={busy !== null || periodProblem(period) !== null} onClick={() => void run(r.key)}>
                  {busy === r.key ? "Preparing…" : "Download CSV"}
                </button>
              </div>
            </div>
          ))}
        </div>
      ) : null}
    </>
  );
}
