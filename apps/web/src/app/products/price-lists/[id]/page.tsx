"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useMemo, useState } from "react";

import { ErrorNotice, Loading, NoAccess } from "@/components/States";
import { ApiError, api } from "@/lib/api";
import { customerTypeLabel, formatDate, formatMoney, isDecimal, trimZeros, type Paged, type PriceListDetail, type PriceListItem, type Product } from "@/lib/sales";
import { useSession } from "@/lib/session";

type Load = { status: "loading" } | { status: "error"; error: ApiError } | { status: "ok"; list: PriceListDetail };

export default function PriceListPage() {
  const { id } = useParams<{ id: string }>();
  const { can } = useSession();
  const canRead = can("products.read");
  const canPrice = can("products.pricing.manage");
  const [load, setLoad] = useState<Load>({ status: "loading" });
  const [error, setError] = useState<ApiError | null>(null);

  const refresh = useCallback(async () => {
    try {
      const { data } = await api<PriceListDetail>(`/price-lists/${id}`);
      setLoad({ status: "ok", list: data });
    } catch (err) {
      if (err instanceof ApiError) setLoad({ status: "error", error: err });
      else throw err;
    }
  }, [id]);

  useEffect(() => {
    if (!canRead) return;
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void refresh();
  }, [refresh, canRead]);

  if (!canRead) return <NoAccess what="price lists" />;
  if (load.status === "loading") return <Loading />;
  if (load.status === "error") return <ErrorNotice error={load.error} onRetry={() => void refresh()} />;
  const pl = load.list;

  async function run(call: Promise<{ data: PriceListDetail }>) {
    setError(null);
    try {
      const { data } = await call;
      setLoad({ status: "ok", list: data });
      return true;
    } catch (err) {
      if (!(err instanceof ApiError)) throw err;
      setError(err);
      return false;
    }
  }
  const setPrice = (variantId: string, amount: string) =>
    run(api<PriceListDetail>(`/price-lists/${pl.id}/items/${variantId}`, { method: "PUT", body: { unit_price: amount } }));
  const removePrice = (variantId: string) => run(api<PriceListDetail>(`/price-lists/${pl.id}/items/${variantId}`, { method: "DELETE" }));

  return (
    <>
      <div className="page-header">
        <div>
          <p className="small">
            <Link href="/products/price-lists">Price lists</Link>
          </p>
          <h1>{pl.name}</h1>
          <p className="muted">
            {customerTypeLabel(pl.customer_type)} · {pl.currency} · {formatDate(pl.valid_from)} – {pl.valid_to ? formatDate(pl.valid_to) : "open"}
            {!pl.active ? <span className="badge badge-warn"> Inactive</span> : null}
          </p>
        </div>
        {canPrice ? <ActiveToggle list={pl} onChange={(list) => setLoad({ status: "ok", list })} /> : null}
      </div>
      {error ? <ErrorNotice error={error} /> : null}
      <section className="card">
        <h2 className="section">Prices</h2>
        <p className="muted small">Prices are per sales unit, before GST. Changing a price affects new lines only.</p>
        {pl.items.length === 0 ? <p className="muted">No prices yet.</p> : null}
        {pl.items.length > 0 ? (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Variant</th>
                  <th>Sold per</th>
                  <th style={{ textAlign: "right" }}>Unit price</th>
                  {canPrice ? <th /> : null}
                </tr>
              </thead>
              <tbody>
                {pl.items.map((item) => (
                  <PriceRow key={`${item.variant_id}-${item.version}`} item={item} canPrice={canPrice} onSet={setPrice} onRemove={removePrice} />
                ))}
              </tbody>
            </table>
          </div>
        ) : null}
        {canPrice ? <AddPrice existing={pl.items} onSet={setPrice} /> : null}
      </section>
    </>
  );
}

function PriceRow({
  item,
  canPrice,
  onSet,
  onRemove,
}: {
  item: PriceListItem;
  canPrice: boolean;
  onSet: (variantId: string, amount: string) => Promise<boolean>;
  onRemove: (variantId: string) => Promise<boolean>;
}) {
  const [editing, setEditing] = useState(false);
  const [amount, setAmount] = useState(trimZeros(item.unit_price.amount));
  const [busy, setBusy] = useState(false);
  return (
    <tr>
      <td>
        <Link href={`/products/catalogue/${item.product_id}`}>{item.product_name}</Link> · {item.variant_name}
        <div className="muted small">{item.sku}</div>
      </td>
      <td className="small">{item.sales_unit}</td>
      <td style={{ textAlign: "right" }}>
        {editing ? (
          <input
            aria-label={`Price for ${item.sku}`}
            style={{ maxWidth: 140, textAlign: "right" }}
            inputMode="decimal"
            value={amount}
            onChange={(e) => setAmount(e.target.value)}
            aria-invalid={!isDecimal(amount)}
          />
        ) : (
          formatMoney(item.unit_price)
        )}
      </td>
      {canPrice ? (
        <td style={{ whiteSpace: "nowrap" }}>
          {editing ? (
            <>
              <button
                className="btn btn-link"
                disabled={busy || !isDecimal(amount)}
                onClick={async () => {
                  setBusy(true);
                  if (await onSet(item.variant_id, amount.trim())) setEditing(false);
                  setBusy(false);
                }}
              >
                Save
              </button>
              <button className="btn btn-link" onClick={() => setEditing(false)}>
                Cancel
              </button>
            </>
          ) : (
            <>
              <button className="btn btn-link" onClick={() => setEditing(true)}>
                Change
              </button>
              <button
                className="btn btn-link"
                disabled={busy}
                onClick={async () => {
                  if (!window.confirm(`Remove the price for ${item.sku} from this list?`)) return;
                  setBusy(true);
                  await onRemove(item.variant_id);
                  setBusy(false);
                }}
              >
                Remove
              </button>
            </>
          )}
        </td>
      ) : null}
    </tr>
  );
}

function AddPrice({ existing, onSet }: { existing: PriceListItem[]; onSet: (variantId: string, amount: string) => Promise<boolean> }) {
  const [products, setProducts] = useState<Product[] | null>(null);
  const [variantId, setVariantId] = useState("");
  const [amount, setAmount] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api<Paged<Product>>("/products", { query: { active: true, page_size: 100 } })
      .then(({ data }) => setProducts(data.items))
      .catch(() => setProducts([]));
  }, []);

  const priced = useMemo(() => new Set(existing.map((i) => i.variant_id)), [existing]);
  const options = (products ?? []).flatMap((p) =>
    p.variants.filter((v) => v.active && !priced.has(v.id)).map((v) => ({ id: v.id, label: `${p.name} · ${v.name} (${v.sku})` })),
  );
  if (products !== null && options.length === 0) return <p className="muted small">Every active variant has a price on this list.</p>;

  return (
    <form
      className="row"
      style={{ marginTop: 12, alignItems: "end" }}
      onSubmit={async (e) => {
        e.preventDefault();
        setBusy(true);
        if (await onSet(variantId, amount.trim())) {
          setVariantId("");
          setAmount("");
        }
        setBusy(false);
      }}
    >
      <label style={{ flex: "2 1 240px" }}>
        Add a price
        <select value={variantId} onChange={(e) => setVariantId(e.target.value)} required>
          <option value="">Choose a variant…</option>
          {options.map((o) => (
            <option key={o.id} value={o.id}>
              {o.label}
            </option>
          ))}
        </select>
      </label>
      <label style={{ flex: "1 1 120px" }}>
        Unit price
        <input inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} required />
      </label>
      <button className="btn btn-primary" type="submit" disabled={busy || !variantId || !isDecimal(amount)}>
        Add
      </button>
    </form>
  );
}

function ActiveToggle({ list, onChange }: { list: PriceListDetail; onChange: (l: PriceListDetail) => void }) {
  const [error, setError] = useState<ApiError | null>(null);
  const [busy, setBusy] = useState(false);
  return (
    <div className="no-print">
      <button
        className="btn btn-secondary"
        disabled={busy}
        onClick={async () => {
          setBusy(true);
          setError(null);
          try {
            const { data } = await api<PriceListDetail>(`/price-lists/${list.id}`, {
              method: "PATCH",
              body: { active: !list.active },
              ifMatch: `"${list.version}"`,
            });
            onChange(data);
          } catch (err) {
            if (!(err instanceof ApiError)) throw err;
            setError(err);
          } finally {
            setBusy(false);
          }
        }}
      >
        {list.active ? "Deactivate list" : "Reactivate list"}
      </button>
      {error ? <ErrorNotice error={error} /> : null}
    </div>
  );
}
