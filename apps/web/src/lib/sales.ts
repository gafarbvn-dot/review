// Types and pure helpers for products, pricing, quotations, orders and approvals (phase 3).
// Money travels as decimal strings; nothing here rounds money for storage — the API does.

import { ORGANISATION_TYPES, type EmployeeRef } from "@/lib/crm";
import type { PageMeta } from "@/lib/api";

export type Money = { amount: string; currency: string };
export type Quantity = { value: string; unit: string };

export type Variant = {
  id: string;
  product_id: string;
  sku: string;
  name: string;
  pack_size?: string;
  pack_uom?: string;
  sales_unit: string;
  units_per_case?: string;
  gross_weight_kg?: string;
  active: boolean;
  version: number;
};

export type Product = {
  id: string;
  sku: string;
  name: string;
  category_id?: string;
  category_name?: string;
  product_type: string;
  stock_type: string;
  base_unit: string;
  description?: string;
  hsn_sac?: string;
  gst_rate?: string;
  batch_tracked: boolean;
  active: boolean;
  variants: Variant[];
  created_at: string;
  updated_at: string;
  version: number;
};

export type Category = { id: string; name: string; parent_id?: string };

export type PriceList = {
  id: string;
  name: string;
  customer_type?: string;
  currency: string;
  valid_from: string;
  valid_to?: string;
  active: boolean;
  item_count: number;
  version: number;
};

export type PriceListItem = {
  variant_id: string;
  product_id: string;
  product_name: string;
  variant_name: string;
  sku: string;
  sales_unit: string;
  unit_price: Money;
  version: number;
};

export type PriceListDetail = PriceList & { items: PriceListItem[] };

export type SellableVariant = {
  variant_id: string;
  product_id: string;
  product_name: string;
  variant_name: string;
  sku: string;
  sales_unit: string;
  hsn_sac?: string;
  gst_rate?: string;
  list_price?: Money;
};

export type Line = {
  id: string;
  line_no: number;
  product_id: string;
  variant_id: string;
  sku: string;
  description?: string;
  quantity: Quantity;
  unit_price: Money;
  list_price?: Money;
  discount_percent: number;
  tax_rate?: string;
  tax_amount: Money;
  line_total: Money;
  approval_reasons: string[];
};

export type ApprovalSummary = {
  id: string;
  status: "pending" | "approved" | "rejected" | "cancelled";
  reasons: string[];
  requested_by?: EmployeeRef;
  requested_at: string;
  decided_by?: EmployeeRef;
  decided_at?: string;
  decision_note?: string;
};

type DocumentBase = {
  id: string;
  organisation_id: string;
  organisation_name: string;
  currency: string;
  billing_address_id?: string;
  delivery_address_id?: string;
  payment_terms?: string;
  items: Line[];
  subtotal: Money;
  tax_total: Money;
  total: Money;
  lines_without_tax_rate: number;
  needs_approval: boolean;
  approval_reasons: string[];
  approval?: ApprovalSummary;
  created_by?: EmployeeRef;
  created_at: string;
  updated_at: string;
  version: number;
};

export type QuotationStatus =
  | "draft"
  | "pending_approval"
  | "approved"
  | "sent"
  | "accepted"
  | "rejected"
  | "expired"
  | "converted";

export type Quotation = DocumentBase & {
  quotation_number: string;
  revision: number;
  status: QuotationStatus;
  valid_until?: string;
  expired: boolean;
  delivery_terms?: string;
  notes?: string;
  customer_reference?: string;
  sent_at?: string;
  decided_at?: string;
  customer_decision_note?: string;
  sales_order_id?: string;
  sales_order_number?: string;
};

export type OrderStatus =
  | "draft"
  | "pending_approval"
  | "confirmed"
  | "partially_fulfilled"
  | "fulfilled"
  | "cancelled"
  | "on_hold";

export type SalesOrder = DocumentBase & {
  order_number: string;
  status: OrderStatus;
  quotation_id?: string;
  quotation_number?: string;
  order_date: string;
  requested_delivery_date?: string;
  freight_terms?: string;
  customer_po_number?: string;
  internal_notes?: string;
};

export type StatusChange = {
  old_status?: string;
  new_status: string;
  changed_by?: EmployeeRef;
  changed_at: string;
  reason?: string;
};

export type Revision = {
  revision: number;
  status: string;
  reason: string;
  revised_by?: EmployeeRef;
  revised_at: string;
  snapshot: {
    total?: string;
    subtotal?: string;
    tax_total?: string;
    currency?: string;
    lines?: { line_no: number; sku: string; description?: string; quantity: string; unit: string; unit_price: string; discount_percent: string; line_total: string }[];
    approval?: { status: string; decision_note?: string };
  };
};

export type ApprovalRequest = ApprovalSummary & {
  document_type: "quotation" | "sales_order";
  document_id: string;
  document_number: string;
  document_revision?: number;
  organisation_id: string;
  organisation_name: string;
  snapshot: Revision["snapshot"];
  version: number;
};

export type Policy = {
  discount_free_limit_percent: string;
  require_approval_without_list_price: boolean;
  updated_by?: EmployeeRef;
  updated_at: string;
  version: number;
};

export type Paged<T> = { items: T[]; meta: PageMeta };

// ---- labels ---------------------------------------------------------------------

export const PRODUCT_CLASSES = [
  { value: "fertilizer", label: "Fertilizer" },
  { value: "biostimulant", label: "Biostimulant" },
  { value: "biofertilizer", label: "Biofertilizer" },
  { value: "soil_conditioner", label: "Soil conditioner" },
  { value: "input", label: "Input" },
  { value: "service", label: "Service" },
  { value: "other", label: "Other" },
] as const;

export const STOCK_TYPES = [
  { value: "finished_good", label: "Finished good" },
  { value: "raw_material", label: "Raw material" },
  { value: "packing_material", label: "Packing material" },
  { value: "service", label: "Service" },
] as const;

export const QUOTATION_STATUS_LABELS: Record<QuotationStatus, string> = {
  draft: "Draft",
  pending_approval: "Awaiting approval",
  approved: "Approved",
  sent: "Sent",
  accepted: "Accepted",
  rejected: "Declined",
  expired: "Expired",
  converted: "Converted to order",
};

export const ORDER_STATUS_LABELS: Record<OrderStatus, string> = {
  draft: "Draft",
  pending_approval: "Awaiting approval",
  confirmed: "Confirmed",
  partially_fulfilled: "Partly fulfilled",
  fulfilled: "Fulfilled",
  cancelled: "Cancelled",
  on_hold: "On hold",
};

export const APPROVAL_REASON_LABELS: Record<string, string> = {
  discount: "Discount above the free limit",
  below_list_price: "Price below list price",
  no_list_price: "No list price for this customer",
};

export function customerTypeLabel(type?: string | null): string {
  if (!type) return "All customers";
  return ORGANISATION_TYPES.find((t) => t.value === type)?.label ?? type;
}

export function approvalReasons(reasons: readonly string[]): string {
  return reasons.map((r) => APPROVAL_REASON_LABELS[r] ?? r).join("; ");
}

export function statusTone(status: string): string {
  if (["approved", "accepted", "converted", "confirmed", "fulfilled"].includes(status)) return "badge-ok";
  if (["pending_approval", "on_hold", "expired"].includes(status)) return "badge-warn";
  if (["rejected", "cancelled"].includes(status)) return "badge-danger";
  return "";
}

// ---- money ----------------------------------------------------------------------

const FORMATTERS = new Map<string, Intl.NumberFormat>();

/** Display a decimal-string amount. Display only: never feed the result back to the API. */
export function formatMoney(money: Money | undefined | null): string {
  if (!money) return "—";
  let formatter = FORMATTERS.get(money.currency);
  if (!formatter) {
    try {
      formatter = new Intl.NumberFormat("en-IN", { style: "currency", currency: money.currency, minimumFractionDigits: 2, maximumFractionDigits: 4 });
    } catch {
      formatter = new Intl.NumberFormat("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 4 });
    }
    FORMATTERS.set(money.currency, formatter);
  }
  const value = Number(money.amount);
  return Number.isFinite(value) ? formatter.format(value) : `${money.amount} ${money.currency}`;
}

/** A positive decimal with at most `places` decimals, as the API accepts it. */
export function isDecimal(value: string, places = 4): boolean {
  return new RegExp(`^\\d+(\\.\\d{1,${places}})?$`).test(value.trim());
}

export function formatDate(iso: string | undefined | null): string {
  if (!iso) return "—";
  const [y, m, d] = iso.split("-").map(Number);
  if (!y || !m || !d) return iso;
  return new Intl.DateTimeFormat("en-IN", { dateStyle: "medium" }).format(new Date(y, m - 1, d));
}

// ---- line editor ----------------------------------------------------------------

export type DraftLine = {
  key: string;
  variant_id: string;
  quantity: string;
  unit_price: string; // "" = use the list price
  discount_percent: string;
};

export function emptyLine(): DraftLine {
  return { key: crypto.randomUUID(), variant_id: "", quantity: "1", unit_price: "", discount_percent: "0" };
}

export function linesFrom(items: Line[]): DraftLine[] {
  return items.map((item) => ({
    key: item.id,
    variant_id: item.variant_id,
    quantity: item.quantity.value,
    // Keep the price the line already has; it may have been agreed below list.
    unit_price: item.list_price && item.list_price.amount === item.unit_price.amount ? "" : trimZeros(item.unit_price.amount),
    discount_percent: String(item.discount_percent),
  }));
}

export function trimZeros(amount: string): string {
  return amount.includes(".") ? amount.replace(/0+$/, "").replace(/\.$/, "") : amount;
}

/** Problems that stop a line being sent; the API re-checks everything. */
export function lineProblem(line: DraftLine, variant: SellableVariant | undefined): string | null {
  if (!line.variant_id || !variant) return "Choose a product.";
  if (!isDecimal(line.quantity) || Number(line.quantity) <= 0) return "Enter a quantity above zero.";
  if (line.unit_price.trim() === "" && !variant.list_price) return "No list price: enter a unit price.";
  if (line.unit_price.trim() !== "" && !isDecimal(line.unit_price)) return "Enter a valid unit price.";
  if (!isDecimal(line.discount_percent, 2) || Number(line.discount_percent) > 100) return "Discount must be 0–100%.";
  return null;
}

export function lineBody(line: DraftLine, currency: string): Record<string, unknown> {
  const body: Record<string, unknown> = { variant_id: line.variant_id, quantity: { value: line.quantity.trim() } };
  if (line.unit_price.trim() !== "") body.unit_price = { amount: line.unit_price.trim(), currency };
  if (Number(line.discount_percent) > 0) body.discount_percent = line.discount_percent.trim();
  return body;
}

/** Indicative preview only (2-decimal half-up like the server); the saved document is authoritative. */
export function previewTotal(line: DraftLine, variant: SellableVariant | undefined): number | null {
  if (!variant || lineProblem(line, variant)) return null;
  const price = Number(line.unit_price.trim() !== "" ? line.unit_price : variant.list_price?.amount);
  const net = Number(line.quantity) * price * (1 - Number(line.discount_percent) / 100);
  return Math.round((net + Number.EPSILON) * 100) / 100;
}
