"use client";

import { useCallback, useEffect, useState } from "react";

import { LeadTable } from "@/components/Crm";
import { Empty, ErrorNotice, Loading, NoAccess } from "@/components/States";
import { ApiError, api } from "@/lib/api";
import { endOfToday, type LeadPage } from "@/lib/crm";
import { useSession } from "@/lib/session";

type Load = { status: "loading" } | { status: "error"; error: ApiError } | { status: "ok"; page: LeadPage };
type DueRange = "today" | "week";

// Follow-up task queue (build prompt section 10): open leads whose next follow-up is due.
export default function FollowUpsPage() {
  const { can, state: session } = useSession();
  const myId = session.status === "signed-in" ? session.me.employee_id : undefined;
  const [range, setRange] = useState<DueRange>("today");
  const [mineOnly, setMineOnly] = useState(true);
  const [load, setLoad] = useState<Load>({ status: "loading" });
  const canRead = can("crm.leads.read");

  const fetchQueue = useCallback(async () => {
    setLoad({ status: "loading" });
    const until = endOfToday();
    if (range === "week") until.setDate(until.getDate() + 6);
    try {
      const { data } = await api<LeadPage>("/leads", {
        query: { due_before: until.toISOString(), owner_id: mineOnly ? myId : undefined, page_size: 100 },
      });
      setLoad({ status: "ok", page: data });
    } catch (error) {
      if (error instanceof ApiError) setLoad({ status: "error", error });
      else throw error;
    }
  }, [range, mineOnly, myId]);

  useEffect(() => {
    if (!canRead) return;
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void fetchQueue();
  }, [fetchQueue, canRead]);

  if (!canRead) return <NoAccess what="leads" />;

  return (
    <>
      <div className="page-header">
        <div>
          <h1>Follow-ups</h1>
          <p className="muted">Open leads whose next follow-up is due, oldest first. Overdue ones are highlighted.</p>
        </div>
      </div>
      <div className="row" style={{ marginBottom: 12, alignItems: "center" }}>
        <div className="segmented" role="group" aria-label="Due by">
          <button type="button" aria-pressed={range === "today"} onClick={() => setRange("today")}>
            Due today
          </button>
          <button type="button" aria-pressed={range === "week"} onClick={() => setRange("week")}>
            Next 7 days
          </button>
        </div>
        <div className="segmented" role="group" aria-label="Whose">
          <button type="button" aria-pressed={mineOnly} onClick={() => setMineOnly(true)}>
            Mine
          </button>
          <button type="button" aria-pressed={!mineOnly} onClick={() => setMineOnly(false)}>
            Everyone I can see
          </button>
        </div>
      </div>
      {load.status === "loading" ? <Loading /> : null}
      {load.status === "error" ? <ErrorNotice error={load.error} onRetry={() => void fetchQueue()} /> : null}
      {load.status === "ok" && load.page.items.length === 0 ? (
        <Empty title="Nothing due.">Follow-ups appear here when a lead has a next follow-up date.</Empty>
      ) : null}
      {load.status === "ok" && load.page.items.length > 0 ? <LeadTable leads={load.page.items} /> : null}
    </>
  );
}
