"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";

import { Empty, ErrorNotice, Loading, NoAccess } from "@/components/States";
import { ApiError, api, newIdempotencyKey } from "@/lib/api";
import { PRODUCT_CLASSES, STOCK_TYPES, isDecimal, type Category, type Paged, type Product } from "@/lib/sales";
import { useSession } from "@/lib/session";

type Load = { status: "loading" } | { status: "error"; error: ApiError } | { status: "ok"; data: Paged<Product> };

const classLabel = (v: string) => PRODUCT_CLASSES.find((c) => c.value === v)?.label ?? v;

export default function CataloguePage() {
  const { can } = useSession();
  const canRead = can("products.read");
  const [showInactive, setShowInactive] = useState(false);
  const [query, setQuery] = useState("");
  const [applied, setApplied] = useState("");
  const [page, setPage] = useState(1);
  const [creating, setCreating] = useState(false);
  const [load, setLoad] = useState<Load>({ status: "loading" });

  const refresh = useCallback(async () => {
    setLoad({ status: "loading" });
    try {
      const { data } = await api<Paged<Product>>("/products", {
        query: { q: applied, active: showInactive ? undefined : true, page, page_size: 25 },
      });
      setLoad({ status: "ok", data });
    } catch (error) {
      if (error instanceof ApiError) setLoad({ status: "error", error });
      else throw error;
    }
  }, [applied, showInactive, page]);

  useEffect(() => {
    if (!canRead) return;
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void refresh();
  }, [refresh, canRead]);

  if (!canRead) return <NoAccess what="the product catalogue" />;

  return (
    <>
      <div className="page-header">
        <div>
          <h1>Product catalogue</h1>
          <p className="muted">Products and the pack variants you sell. GST rates are copied from the product onto each line.</p>
        </div>
        {can("products.manage") && !creating ? (
          <button className="btn btn-primary" onClick={() => setCreating(true)}>
            New product
          </button>
        ) : null}
      </div>
      {creating ? <NewProduct onCancel={() => setCreating(false)} /> : null}
      <div className="row" style={{ marginBottom: 12, alignItems: "center" }}>
        <form
          className="row"
          style={{ flex: "1 1 260px" }}
          onSubmit={(e) => {
            e.preventDefault();
            setPage(1);
            setApplied(query.trim());
          }}
        >
          <label style={{ flex: "1 1 200px" }}>
            <span className="sr-only">Search</span>
            <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="SKU or name" />
          </label>
          <button className="btn btn-secondary" type="submit">
            Search
          </button>
        </form>
        <label className="row small" style={{ alignItems: "center" }}>
          <input
            type="checkbox"
            checked={showInactive}
            onChange={(e) => {
              setPage(1);
              setShowInactive(e.target.checked);
            }}
          />
          Show inactive
        </label>
      </div>
      {load.status === "loading" ? <Loading /> : null}
      {load.status === "error" ? <ErrorNotice error={load.error} onRetry={() => void refresh()} /> : null}
      {load.status === "ok" && load.data.items.length === 0 ? <Empty title="No products found." /> : null}
      {load.status === "ok" && load.data.items.length > 0 ? (
        <>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Product</th>
                  <th>Type</th>
                  <th>Variants</th>
                  <th>HSN / GST</th>
                </tr>
              </thead>
              <tbody>
                {load.data.items.map((p) => (
                  <tr key={p.id}>
                    <td>
                      <Link className="row-link" href={`/products/catalogue/${p.id}`}>
                        <strong>{p.name}</strong>
                      </Link>
                      <div className="muted small">
                        {p.sku}
                        {p.category_name ? ` · ${p.category_name}` : ""}
                        {!p.active ? " · inactive" : ""}
                      </div>
                    </td>
                    <td className="small">{classLabel(p.product_type)}</td>
                    <td className="small">{p.variants.map((v) => v.name).join(", ") || <span className="muted">None yet</span>}</td>
                    <td className="small">
                      {p.hsn_sac ?? "—"} / {p.gst_rate ? `${Number(p.gst_rate)}%` : <span className="badge badge-warn">no rate</span>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="row" style={{ marginTop: 12, alignItems: "center" }}>
            <button className="btn btn-secondary" disabled={page <= 1} onClick={() => setPage(page - 1)}>
              Previous
            </button>
            <span className="muted small">
              Page {load.data.meta.page} · {load.data.meta.total} products
            </span>
            <button className="btn btn-secondary" disabled={!load.data.meta.has_more} onClick={() => setPage(page + 1)}>
              Next
            </button>
          </div>
        </>
      ) : null}
    </>
  );
}

function NewProduct({ onCancel }: { onCancel: () => void }) {
  const router = useRouter();
  const [categories, setCategories] = useState<Category[]>([]);
  const [form, setForm] = useState({
    sku: "",
    name: "",
    category_id: "",
    product_type: "other",
    stock_type: "finished_good",
    base_unit: "",
    hsn_sac: "",
    gst_rate: "",
    description: "",
    batch_tracked: true,
  });
  const [key] = useState(newIdempotencyKey);
  const [error, setError] = useState<ApiError | null>(null);
  const [busy, setBusy] = useState(false);
  const set = (field: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) =>
    setForm({ ...form, [field]: e.target.value });

  useEffect(() => {
    api<{ items: Category[] }>("/product-categories")
      .then(({ data }) => setCategories(data.items))
      .catch(() => setCategories([]));
  }, []);

  const gstOk = form.gst_rate.trim() === "" || (isDecimal(form.gst_rate, 2) && Number(form.gst_rate) <= 100);
  const hsnOk = form.hsn_sac.trim() === "" || /^[0-9]{4,8}$/.test(form.hsn_sac.trim());
  const ready = form.sku.trim() && form.name.trim() && form.base_unit.trim() && gstOk && hsnOk;

  return (
    <form
      className="card stack-sm"
      style={{ marginBottom: 16 }}
      onSubmit={async (e) => {
        e.preventDefault();
        setBusy(true);
        setError(null);
        const body: Record<string, unknown> = {
          sku: form.sku.trim(),
          name: form.name.trim(),
          product_type: form.product_type,
          stock_type: form.stock_type,
          base_unit: form.base_unit.trim(),
          batch_tracked: form.batch_tracked,
        };
        if (form.category_id) body.category_id = form.category_id;
        if (form.hsn_sac.trim()) body.hsn_sac = form.hsn_sac.trim();
        if (form.gst_rate.trim()) body.gst_rate = form.gst_rate.trim();
        if (form.description.trim()) body.description = form.description.trim();
        try {
          const { data } = await api<Product>("/products", { method: "POST", body, idempotencyKey: key });
          router.push(`/products/catalogue/${data.id}`);
        } catch (err) {
          if (!(err instanceof ApiError)) throw err;
          setError(err);
          setBusy(false);
        }
      }}
    >
      <h2 className="section">New product</h2>
      <div className="grid">
        <label>
          SKU
          <input value={form.sku} onChange={set("sku")} maxLength={60} required />
        </label>
        <label>
          Name
          <input value={form.name} onChange={set("name")} maxLength={200} required />
        </label>
        <label>
          Product type
          <select value={form.product_type} onChange={set("product_type")}>
            {PRODUCT_CLASSES.map((c) => (
              <option key={c.value} value={c.value}>
                {c.label}
              </option>
            ))}
          </select>
        </label>
        <label>
          Stock type
          <select value={form.stock_type} onChange={set("stock_type")}>
            {STOCK_TYPES.map((c) => (
              <option key={c.value} value={c.value}>
                {c.label}
              </option>
            ))}
          </select>
        </label>
        <label>
          Category
          <select value={form.category_id} onChange={set("category_id")}>
            <option value="">None</option>
            {categories.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </select>
        </label>
        <label>
          Base unit
          <input value={form.base_unit} onChange={set("base_unit")} placeholder="e.g. L, kg" maxLength={30} required />
        </label>
        <label>
          HSN/SAC
          <input value={form.hsn_sac} onChange={set("hsn_sac")} inputMode="numeric" aria-invalid={!hsnOk} />
        </label>
        <label>
          GST rate (%)
          <input value={form.gst_rate} onChange={set("gst_rate")} inputMode="decimal" placeholder="Leave blank until confirmed" aria-invalid={!gstOk} />
        </label>
      </div>
      <label>
        Description
        <textarea rows={2} value={form.description} onChange={set("description")} maxLength={4000} />
      </label>
      <label className="row small" style={{ alignItems: "center" }}>
        <input type="checkbox" checked={form.batch_tracked} onChange={(e) => setForm({ ...form, batch_tracked: e.target.checked })} />
        Batch tracked
      </label>
      <p className="muted small">Enter only rates confirmed by GBO finance; lines with no rate are flagged on quotations.</p>
      <div className="row">
        <button className="btn btn-primary" type="submit" disabled={busy || !ready}>
          {busy ? "Saving…" : "Create product"}
        </button>
        <button className="btn btn-secondary" type="button" onClick={onCancel}>
          Cancel
        </button>
      </div>
      {error ? <ErrorNotice error={error} /> : null}
    </form>
  );
}
