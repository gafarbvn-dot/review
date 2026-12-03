"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";

import { Empty, ErrorNotice, Loading, NoAccess } from "@/components/States";
import { ApiError, api, newIdempotencyKey } from "@/lib/api";
import { ORGANISATION_TYPES } from "@/lib/crm";
import { customerTypeLabel, formatDate, type PriceList } from "@/lib/sales";
import { useSession } from "@/lib/session";

type Load = { status: "loading" } | { status: "error"; error: ApiError } | { status: "ok"; items: PriceList[] };

export default function PriceListsPage() {
  const { can } = useSession();
  const canRead = can("products.read");
  const [creating, setCreating] = useState(false);
  const [load, setLoad] = useState<Load>({ status: "loading" });

  const refresh = useCallback(async () => {
    try {
      const { data } = await api<{ items: PriceList[] }>("/price-lists");
      setLoad({ status: "ok", items: data.items });
    } catch (error) {
      if (error instanceof ApiError) setLoad({ status: "error", error });
      else throw error;
    }
  }, []);

  useEffect(() => {
    if (!canRead) return;
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void refresh();
  }, [refresh, canRead]);

  if (!canRead) return <NoAccess what="price lists" />;

  return (
    <>
      <div className="page-header">
        <div>
          <h1>Price lists</h1>
          <p className="muted">
            List prices per variant. A list for the customer’s type wins over a general list; among those, the latest start date wins. Selling below list
            needs approval.
          </p>
        </div>
        {can("products.pricing.manage") && !creating ? (
          <button className="btn btn-primary" onClick={() => setCreating(true)}>
            New price list
          </button>
        ) : null}
      </div>
      {creating ? <NewPriceList onCancel={() => setCreating(false)} /> : null}
      {load.status === "loading" ? <Loading /> : null}
      {load.status === "error" ? <ErrorNotice error={load.error} onRetry={() => void refresh()} /> : null}
      {load.status === "ok" && load.items.length === 0 ? <Empty title="No price lists yet." /> : null}
      {load.status === "ok" && load.items.length > 0 ? (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Price list</th>
                <th>Applies to</th>
                <th>Valid</th>
                <th style={{ textAlign: "right" }}>Prices</th>
              </tr>
            </thead>
            <tbody>
              {load.items.map((pl) => (
                <tr key={pl.id}>
                  <td>
                    <Link className="row-link" href={`/products/price-lists/${pl.id}`}>
                      <strong>{pl.name}</strong>
                    </Link>
                    <div className="muted small">
                      {pl.currency}
                      {!pl.active ? " · inactive" : ""}
                    </div>
                  </td>
                  <td className="small">{customerTypeLabel(pl.customer_type)}</td>
                  <td className="small">
                    {formatDate(pl.valid_from)} – {pl.valid_to ? formatDate(pl.valid_to) : "open"}
                  </td>
                  <td style={{ textAlign: "right" }}>{pl.item_count}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
    </>
  );
}

function NewPriceList({ onCancel }: { onCancel: () => void }) {
  const router = useRouter();
  const [form, setForm] = useState({ name: "", customer_type: "", currency: "INR", valid_from: "", valid_to: "" });
  const [key] = useState(newIdempotencyKey);
  const [error, setError] = useState<ApiError | null>(null);
  const [busy, setBusy] = useState(false);
  const set = (field: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setForm({ ...form, [field]: e.target.value });
  const ready = form.name.trim() && form.valid_from && /^[A-Z]{3}$/.test(form.currency) && (!form.valid_to || form.valid_to >= form.valid_from);

  return (
    <form
      className="card stack-sm"
      style={{ marginBottom: 16 }}
      onSubmit={async (e) => {
        e.preventDefault();
        setBusy(true);
        setError(null);
        const body: Record<string, unknown> = { name: form.name.trim(), currency: form.currency, valid_from: form.valid_from };
        if (form.customer_type) body.customer_type = form.customer_type;
        if (form.valid_to) body.valid_to = form.valid_to;
        try {
          const { data } = await api<PriceList>("/price-lists", { method: "POST", body, idempotencyKey: key });
          router.push(`/products/price-lists/${data.id}`);
        } catch (err) {
          if (!(err instanceof ApiError)) throw err;
          setError(err);
          setBusy(false);
        }
      }}
    >
      <h2 className="section">New price list</h2>
      <div className="grid">
        <label>
          Name
          <input value={form.name} onChange={set("name")} maxLength={200} required />
        </label>
        <label>
          Applies to
          <select value={form.customer_type} onChange={set("customer_type")}>
            <option value="">All customers</option>
            {ORGANISATION_TYPES.map((t) => (
              <option key={t.value} value={t.value}>
                {t.label}
              </option>
            ))}
          </select>
        </label>
        <label>
          Currency
          <input value={form.currency} onChange={(e) => setForm({ ...form, currency: e.target.value.toUpperCase() })} maxLength={3} required />
        </label>
        <label>
          Valid from
          <input type="date" value={form.valid_from} onChange={set("valid_from")} required />
        </label>
        <label>
          Valid to (optional)
          <input type="date" value={form.valid_to} onChange={set("valid_to")} min={form.valid_from || undefined} />
        </label>
      </div>
      <div className="row">
        <button className="btn btn-primary" type="submit" disabled={busy || !ready}>
          {busy ? "Saving…" : "Create price list"}
        </button>
        <button className="btn btn-secondary" type="button" onClick={onCancel}>
          Cancel
        </button>
      </div>
      {error ? <ErrorNotice error={error} /> : null}
    </form>
  );
}
