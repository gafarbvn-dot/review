"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";

import { ErrorNotice, Loading, NoAccess } from "@/components/States";
import { ApiError, api, newIdempotencyKey } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { PRODUCT_CLASSES, STOCK_TYPES, isDecimal, trimZeros, type Product, type Variant } from "@/lib/sales";
import { useSession } from "@/lib/session";

type Load = { status: "loading" } | { status: "error"; error: ApiError } | { status: "ok"; product: Product };

const label = (list: readonly { value: string; label: string }[], v: string) => list.find((c) => c.value === v)?.label ?? v;

export default function ProductPage() {
  const { id } = useParams<{ id: string }>();
  const { can } = useSession();
  const canRead = can("products.read");
  const [load, setLoad] = useState<Load>({ status: "loading" });

  const refresh = useCallback(async () => {
    try {
      const { data } = await api<Product>(`/products/${id}`);
      setLoad({ status: "ok", product: data });
    } catch (error) {
      if (error instanceof ApiError) setLoad({ status: "error", error });
      else throw error;
    }
  }, [id]);

  useEffect(() => {
    if (!canRead) return;
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void refresh();
  }, [refresh, canRead]);

  if (!canRead) return <NoAccess what="the product catalogue" />;
  if (load.status === "loading") return <Loading />;
  if (load.status === "error") return <ErrorNotice error={load.error} onRetry={() => void refresh()} />;
  return <ProductView key={load.product.version} product={load.product} onChange={(product) => setLoad({ status: "ok", product })} refresh={refresh} />;
}

function ProductView({ product: p, onChange, refresh }: { product: Product; onChange: (p: Product) => void; refresh: () => Promise<void> }) {
  const { can } = useSession();
  const canManage = can("products.manage");
  const [editing, setEditing] = useState(false);
  const [adding, setAdding] = useState(false);
  return (
    <>
      <div className="page-header">
        <div>
          <p className="small">
            <Link href="/products/catalogue">Catalogue</Link>
          </p>
          <h1>{p.name}</h1>
          <p className="muted">
            {p.sku} · {label(PRODUCT_CLASSES, p.product_type)}
            {!p.active ? <span className="badge badge-warn"> Inactive</span> : null}
          </p>
        </div>
      </div>
      <div className="split">
        <div className="stack">
          <section className="card">
            <div className="row" style={{ justifyContent: "space-between", alignItems: "baseline" }}>
              <h2 className="section">Variants (what you sell)</h2>
              {canManage && !adding ? (
                <button className="btn btn-secondary" onClick={() => setAdding(true)}>
                  Add variant
                </button>
              ) : null}
            </div>
            {adding ? (
              <VariantForm
                productId={p.id}
                onSaved={() => {
                  setAdding(false);
                  void refresh();
                }}
                onCancel={() => setAdding(false)}
              />
            ) : null}
            {p.variants.length === 0 ? <p className="muted">No variants yet. Add one before this product can be quoted.</p> : null}
            {p.variants.length > 0 ? (
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>SKU</th>
                      <th>Name</th>
                      <th>Pack</th>
                      <th>Sold per</th>
                      <th>Status</th>
                      {canManage ? <th /> : null}
                    </tr>
                  </thead>
                  <tbody>
                    {p.variants.map((v) => (
                      <VariantRow key={`${v.id}-${v.version}`} variant={v} canManage={canManage} onSaved={() => void refresh()} />
                    ))}
                  </tbody>
                </table>
              </div>
            ) : null}
          </section>
        </div>
        <div className="stack">
          <section className="card">
            <div className="row" style={{ justifyContent: "space-between", alignItems: "baseline" }}>
              <h2 className="section">Details</h2>
              {canManage && !editing ? (
                <button className="btn btn-secondary" onClick={() => setEditing(true)}>
                  Edit
                </button>
              ) : null}
            </div>
            {editing ? (
              <ProductForm
                product={p}
                onSaved={(updated) => {
                  setEditing(false);
                  onChange(updated);
                }}
                onCancel={() => setEditing(false)}
                refresh={refresh}
              />
            ) : (
              <dl className="kv">
                <dt>Stock type</dt>
                <dd>{label(STOCK_TYPES, p.stock_type)}</dd>
                <dt>Category</dt>
                <dd>{p.category_name ?? "—"}</dd>
                <dt>Base unit</dt>
                <dd>{p.base_unit}</dd>
                <dt>HSN/SAC</dt>
                <dd>{p.hsn_sac ?? "—"}</dd>
                <dt>GST rate</dt>
                <dd>{p.gst_rate ? `${Number(p.gst_rate)}%` : <span className="badge badge-warn">Not set</span>}</dd>
                <dt>Batch tracked</dt>
                <dd>{p.batch_tracked ? "Yes" : "No"}</dd>
                <dt>Updated</dt>
                <dd>{formatDateTime(p.updated_at)}</dd>
              </dl>
            )}
            {!editing && p.description ? <p style={{ whiteSpace: "pre-wrap" }}>{p.description}</p> : null}
            <p className="muted small">Changing the GST rate affects new lines only; existing quotations and orders keep the rate they copied.</p>
          </section>
        </div>
      </div>
    </>
  );
}

function ProductForm({
  product: p,
  onSaved,
  onCancel,
  refresh,
}: {
  product: Product;
  onSaved: (p: Product) => void;
  onCancel: () => void;
  refresh: () => Promise<void>;
}) {
  const [form, setForm] = useState({
    name: p.name,
    product_type: p.product_type,
    stock_type: p.stock_type,
    base_unit: p.base_unit,
    hsn_sac: p.hsn_sac ?? "",
    gst_rate: p.gst_rate ? trimZeros(p.gst_rate) : "",
    description: p.description ?? "",
    active: p.active,
    batch_tracked: p.batch_tracked,
  });
  const [error, setError] = useState<ApiError | null>(null);
  const [busy, setBusy] = useState(false);
  const set = (field: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) =>
    setForm({ ...form, [field]: e.target.value });
  const gstOk = form.gst_rate.trim() === "" || (isDecimal(form.gst_rate, 2) && Number(form.gst_rate) <= 100);
  const hsnOk = form.hsn_sac.trim() === "" || /^[0-9]{4,8}$/.test(form.hsn_sac.trim());

  return (
    <form
      className="stack-sm"
      onSubmit={async (e) => {
        e.preventDefault();
        setBusy(true);
        setError(null);
        const body: Record<string, unknown> = {};
        if (form.name.trim() !== p.name) body.name = form.name.trim();
        if (form.product_type !== p.product_type) body.product_type = form.product_type;
        if (form.stock_type !== p.stock_type) body.stock_type = form.stock_type;
        if (form.base_unit.trim() !== p.base_unit) body.base_unit = form.base_unit.trim();
        if (form.hsn_sac.trim() !== (p.hsn_sac ?? "")) body.hsn_sac = form.hsn_sac.trim() || null;
        if (form.gst_rate.trim() !== (p.gst_rate ? trimZeros(p.gst_rate) : "")) body.gst_rate = form.gst_rate.trim() || null;
        if (form.description.trim() !== (p.description ?? "")) body.description = form.description.trim() || null;
        if (form.active !== p.active) body.active = form.active;
        if (form.batch_tracked !== p.batch_tracked) body.batch_tracked = form.batch_tracked;
        if (Object.keys(body).length === 0) {
          onCancel();
          return;
        }
        try {
          const { data } = await api<Product>(`/products/${p.id}`, { method: "PATCH", body, ifMatch: `"${p.version}"` });
          onSaved(data);
        } catch (err) {
          if (!(err instanceof ApiError)) throw err;
          setError(err);
          setBusy(false);
          if (err.status === 412) await refresh();
        }
      }}
    >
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
        Base unit
        <input value={form.base_unit} onChange={set("base_unit")} maxLength={30} required />
      </label>
      <label>
        HSN/SAC
        <input value={form.hsn_sac} onChange={set("hsn_sac")} inputMode="numeric" aria-invalid={!hsnOk} />
      </label>
      <label>
        GST rate (%)
        <input value={form.gst_rate} onChange={set("gst_rate")} inputMode="decimal" aria-invalid={!gstOk} />
      </label>
      <label>
        Description
        <textarea rows={3} value={form.description} onChange={set("description")} maxLength={4000} />
      </label>
      <label className="row small" style={{ alignItems: "center" }}>
        <input type="checkbox" checked={form.batch_tracked} onChange={(e) => setForm({ ...form, batch_tracked: e.target.checked })} />
        Batch tracked
      </label>
      <label className="row small" style={{ alignItems: "center" }}>
        <input type="checkbox" checked={form.active} onChange={(e) => setForm({ ...form, active: e.target.checked })} />
        Active (can be quoted)
      </label>
      <div className="row">
        <button className="btn btn-primary" type="submit" disabled={busy || !gstOk || !hsnOk || !form.name.trim()}>
          {busy ? "Saving…" : "Save"}
        </button>
        <button className="btn btn-secondary" type="button" onClick={onCancel}>
          Cancel
        </button>
      </div>
      {error ? <ErrorNotice error={error} /> : null}
    </form>
  );
}

function VariantRow({ variant: v, canManage, onSaved }: { variant: Variant; canManage: boolean; onSaved: () => void }) {
  const [editing, setEditing] = useState(false);
  if (editing) {
    return (
      <tr>
        <td colSpan={6}>
          <VariantForm
            existing={v}
            productId={v.product_id}
            onSaved={() => {
              setEditing(false);
              onSaved();
            }}
            onCancel={() => setEditing(false)}
          />
        </td>
      </tr>
    );
  }
  return (
    <tr>
      <td className="small">{v.sku}</td>
      <td>{v.name}</td>
      <td className="small">{v.pack_size ? `${trimZeros(v.pack_size)} ${v.pack_uom ?? ""}` : "—"}</td>
      <td className="small">{v.sales_unit}</td>
      <td className="small">{v.active ? "Active" : <span className="badge badge-warn">Inactive</span>}</td>
      {canManage ? (
        <td>
          <button className="btn btn-link" onClick={() => setEditing(true)}>
            Edit
          </button>
        </td>
      ) : null}
    </tr>
  );
}

function VariantForm({
  productId,
  existing,
  onSaved,
  onCancel,
}: {
  productId: string;
  existing?: Variant;
  onSaved: () => void;
  onCancel: () => void;
}) {
  const [form, setForm] = useState({
    sku: existing?.sku ?? "",
    name: existing?.name ?? "",
    pack_size: existing?.pack_size ? trimZeros(existing.pack_size) : "",
    pack_uom: existing?.pack_uom ?? "",
    sales_unit: existing?.sales_unit ?? "pack",
    active: existing?.active ?? true,
  });
  const [key] = useState(newIdempotencyKey);
  const [error, setError] = useState<ApiError | null>(null);
  const [busy, setBusy] = useState(false);
  const set = (field: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement>) => setForm({ ...form, [field]: e.target.value });
  const packOk = form.pack_size.trim() === "" || (isDecimal(form.pack_size) && Number(form.pack_size) > 0);
  const ready = form.name.trim() && form.sales_unit.trim() && packOk && (existing || form.sku.trim());

  return (
    <form
      className="card stack-sm"
      onSubmit={async (e) => {
        e.preventDefault();
        setBusy(true);
        setError(null);
        const body: Record<string, unknown> = {
          name: form.name.trim(),
          sales_unit: form.sales_unit.trim(),
          pack_size: form.pack_size.trim() || null,
          pack_uom: form.pack_uom.trim() || null,
          active: form.active,
        };
        try {
          if (existing) {
            await api(`/product-variants/${existing.id}`, { method: "PATCH", body, ifMatch: `"${existing.version}"` });
          } else {
            body.sku = form.sku.trim();
            for (const k of ["pack_size", "pack_uom"]) if (body[k] === null) delete body[k];
            await api(`/products/${productId}/variants`, { method: "POST", body, idempotencyKey: key });
          }
          onSaved();
        } catch (err) {
          if (!(err instanceof ApiError)) throw err;
          setError(err);
          setBusy(false);
        }
      }}
    >
      <div className="grid">
        {existing ? null : (
          <label>
            Variant SKU
            <input value={form.sku} onChange={set("sku")} maxLength={60} required />
          </label>
        )}
        <label>
          Name
          <input value={form.name} onChange={set("name")} placeholder="e.g. 1 L bottle" maxLength={200} required />
        </label>
        <label>
          Pack size
          <input value={form.pack_size} onChange={set("pack_size")} inputMode="decimal" aria-invalid={!packOk} />
        </label>
        <label>
          Pack unit
          <input value={form.pack_uom} onChange={set("pack_uom")} placeholder="L, kg…" maxLength={30} />
        </label>
        <label>
          Sold per
          <input value={form.sales_unit} onChange={set("sales_unit")} placeholder="bottle, bag, can…" maxLength={30} required />
        </label>
      </div>
      <label className="row small" style={{ alignItems: "center" }}>
        <input type="checkbox" checked={form.active} onChange={(e) => setForm({ ...form, active: e.target.checked })} />
        Active
      </label>
      <div className="row">
        <button className="btn btn-primary" type="submit" disabled={busy || !ready}>
          {busy ? "Saving…" : existing ? "Save variant" : "Add variant"}
        </button>
        <button className="btn btn-secondary" type="button" onClick={onCancel}>
          Cancel
        </button>
      </div>
      {error ? <ErrorNotice error={error} /> : null}
    </form>
  );
}
