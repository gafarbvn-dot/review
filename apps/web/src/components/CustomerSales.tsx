"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { StatusBadge } from "@/components/Sales";
import { ApiError, api } from "@/lib/api";
import {
  ORDER_STATUS_LABELS,
  QUOTATION_STATUS_LABELS,
  formatDate,
  formatMoney,
  type Paged,
  type Quotation,
  type SalesOrder,
} from "@/lib/sales";
import { useSession } from "@/lib/session";

type State<T> = { status: "loading" } | { status: "error"; message: string } | { status: "ok"; data: Paged<T> };

function useDocs<T>(path: string, organisationId: string, enabled: boolean): State<T> {
  const [state, setState] = useState<State<T>>({ status: "loading" });
  useEffect(() => {
    if (!enabled) return;
    api<Paged<T>>(path, { query: { organisation_id: organisationId, page_size: 5 } })
      .then(({ data }) => setState({ status: "ok", data }))
      .catch((err) => setState({ status: "error", message: err instanceof ApiError ? err.message : "Could not load." }));
  }, [path, organisationId, enabled]);
  return state;
}

/** Latest quotations and orders on the customer 360 page. */
export function CustomerSales({ organisationId, blocked }: { organisationId: string; blocked: boolean }) {
  const { can } = useSession();
  const readQuotes = can("sales.quotations.read");
  const readOrders = can("sales.orders.read");
  const quotes = useDocs<Quotation>("/quotations", organisationId, readQuotes);
  const orders = useDocs<SalesOrder>("/sales-orders", organisationId, readOrders);
  if (!readQuotes && !readOrders) return null;

  return (
    <>
      {readQuotes ? (
        <section className="card">
          <div className="row" style={{ justifyContent: "space-between", alignItems: "baseline" }}>
            <h2 className="section">Quotations</h2>
            {can("sales.quotations.manage") && !blocked ? (
              <Link className="btn btn-secondary" href={`/sales/quotations/new?organisation_id=${organisationId}`}>
                New quotation
              </Link>
            ) : null}
          </div>
          <DocList
            state={quotes}
            empty="No quotations yet."
            render={(q) => (
              <li key={q.id}>
                <Link href={`/sales/quotations/${q.id}`}>
                  <strong>{q.quotation_number}</strong>
                </Link>{" "}
                <StatusBadge status={q.status} label={QUOTATION_STATUS_LABELS[q.status]} />
                <span className="muted small">
                  {" "}
                  · {formatMoney(q.total)} · valid until {formatDate(q.valid_until)}
                </span>
              </li>
            )}
          />
        </section>
      ) : null}
      {readOrders ? (
        <section className="card">
          <div className="row" style={{ justifyContent: "space-between", alignItems: "baseline" }}>
            <h2 className="section">Sales orders</h2>
            {can("sales.orders.manage") && !blocked ? (
              <Link className="btn btn-secondary" href={`/sales/orders/new?organisation_id=${organisationId}`}>
                New order
              </Link>
            ) : null}
          </div>
          <DocList
            state={orders}
            empty="No orders yet."
            render={(o) => (
              <li key={o.id}>
                <Link href={`/sales/orders/${o.id}`}>
                  <strong>{o.order_number}</strong>
                </Link>{" "}
                <StatusBadge status={o.status} label={ORDER_STATUS_LABELS[o.status]} />
                <span className="muted small">
                  {" "}
                  · {formatMoney(o.total)} · {formatDate(o.order_date)}
                </span>
              </li>
            )}
          />
        </section>
      ) : null}
    </>
  );
}

function DocList<T>({ state, empty, render }: { state: State<T>; empty: string; render: (item: T) => React.ReactNode }) {
  if (state.status === "loading") return <p className="muted small">Loading…</p>;
  if (state.status === "error") return <p className="muted small">{state.message}</p>;
  if (state.data.items.length === 0) return <p className="muted">{empty}</p>;
  return (
    <>
      <ul className="timeline">{state.data.items.map(render)}</ul>
      {state.data.meta.total > state.data.items.length ? (
        <p className="small muted">Showing the latest {state.data.items.length} of {state.data.meta.total}.</p>
      ) : null}
    </>
  );
}
