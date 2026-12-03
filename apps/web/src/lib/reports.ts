// Types and helpers for the phase-7 command centre (ADR 0012). Read-only; definitions are draft.

import { ApiError, authHeaders, buildUrl } from "@/lib/api";

export type Kpi = { key: string; label: string; value: string; definition: string };
export type Breakdown = { title: string; rows: { label: string; count: number }[] };
export type DashboardSection = {
  key: string;
  title: string;
  source: string;
  scope: string;
  as_of: string;
  kpis: Kpi[];
  breakdowns: Breakdown[];
  report?: string;
};
export type Dashboard = {
  from_date: string;
  to_date: string;
  facility_id?: string;
  generated_at: string;
  sections: DashboardSection[];
  omitted_sections: string[];
  not_included: string[];
  status_note: string;
};
export type ReportInfo = { key: string; title: string; description: string; filters: string[] };

export type Period = { from: string; to: string };

function isoDate(date: Date): string {
  const p = (n: number) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${p(date.getMonth() + 1)}-${p(date.getDate())}`;
}

/** The last `days` days ending today, as the API's default period (the server uses the Indian business day). */
export function defaultPeriod(now: Date = new Date(), days = 30): Period {
  const start = new Date(now);
  start.setDate(start.getDate() - days);
  return { from: isoDate(start), to: isoDate(now) };
}

export function periodProblem(period: Period): string | null {
  if (!period.from || !period.to) return "Choose both dates.";
  if (period.from > period.to) return "The start date must not be after the end date.";
  return null;
}

export function periodQuery(period: Period): Record<string, string> {
  return { from_date: period.from, to_date: period.to };
}

export function filenameFrom(disposition: string | null, fallback: string): string {
  const match = disposition?.match(/filename="?([^";]+)"?/i);
  return match?.[1] ?? fallback;
}

export type Downloaded = { filename: string; rows: number; truncated: boolean };

/** Fetch a CSV report with the sign-in header and hand it to the browser as a file. */
export async function downloadReport(report: string, period: Period): Promise<Downloaded> {
  const response = await fetch(buildUrl(`/reports/${report}/export.csv`, periodQuery(period)), {
    headers: { Accept: "text/csv", ...authHeaders() },
    cache: "no-store",
  });
  if (!response.ok) {
    const { parseError } = await import("@/lib/api");
    throw (await parseError(response)) as ApiError;
  }
  const blob = await response.blob();
  const filename = filenameFrom(response.headers.get("Content-Disposition"), `gbo-${report}.csv`);
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
  return {
    filename,
    rows: Number(response.headers.get("X-Export-Rows") ?? 0),
    truncated: response.headers.get("X-Export-Truncated") === "true",
  };
}
