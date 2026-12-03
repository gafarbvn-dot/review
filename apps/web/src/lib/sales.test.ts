import { describe, expect, it } from "vitest";

import {
  approvalReasons,
  customerTypeLabel,
  formatMoney,
  isDecimal,
  lineBody,
  lineProblem,
  linesFrom,
  previewTotal,
  statusTone,
  trimZeros,
  type DraftLine,
  type Line,
  type SellableVariant,
} from "@/lib/sales";

const variant: SellableVariant = {
  variant_id: "v1",
  product_id: "p1",
  product_name: "Test product",
  variant_name: "1 L",
  sku: "T-1L",
  sales_unit: "bottle",
  list_price: { amount: "100.0000", currency: "INR" },
};
const unpriced: SellableVariant = { ...variant, variant_id: "v2", list_price: undefined };
const line = (over: Partial<DraftLine> = {}): DraftLine => ({ key: "k", variant_id: "v1", quantity: "3", unit_price: "", discount_percent: "0", ...over });

describe("isDecimal", () => {
  it("accepts plain decimals within the place limit", () => {
    expect(isDecimal("10")).toBe(true);
    expect(isDecimal("10.1234")).toBe(true);
    expect(isDecimal("10.12345")).toBe(false);
    expect(isDecimal("12.5", 2)).toBe(true);
    expect(isDecimal("12.555", 2)).toBe(false);
  });
  it("rejects negatives, exponents and junk", () => {
    for (const bad of ["-1", "1e3", "", "abc", "1.", ".5"]) expect(isDecimal(bad)).toBe(false);
  });
});

describe("lineProblem", () => {
  it("passes a complete line using the list price", () => {
    expect(lineProblem(line(), variant)).toBeNull();
  });
  it("needs a product, a positive quantity and a valid discount", () => {
    expect(lineProblem(line({ variant_id: "" }), undefined)).toMatch(/product/);
    expect(lineProblem(line({ quantity: "0" }), variant)).toMatch(/quantity/);
    expect(lineProblem(line({ discount_percent: "101" }), variant)).toMatch(/Discount/);
  });
  it("needs a typed price when there is no list price", () => {
    expect(lineProblem(line({ variant_id: "v2" }), unpriced)).toMatch(/No list price/);
    expect(lineProblem(line({ variant_id: "v2", unit_price: "80" }), unpriced)).toBeNull();
  });
});

describe("lineBody", () => {
  it("omits the price and zero discount so the server applies the list price", () => {
    expect(lineBody(line(), "INR")).toEqual({ variant_id: "v1", quantity: { value: "3" } });
  });
  it("sends a typed price and discount as strings", () => {
    expect(lineBody(line({ unit_price: " 95.5 ", discount_percent: "5" }), "INR")).toEqual({
      variant_id: "v1",
      quantity: { value: "3" },
      unit_price: { amount: "95.5", currency: "INR" },
      discount_percent: "5",
    });
  });
});

describe("previewTotal", () => {
  it("applies discount and rounds to paise", () => {
    expect(previewTotal(line(), variant)).toBe(300);
    expect(previewTotal(line({ quantity: "1", unit_price: "33.335", discount_percent: "0" }), variant)).toBe(33.34);
    expect(previewTotal(line({ discount_percent: "10" }), variant)).toBe(270);
  });
  it("is null for an invalid line", () => {
    expect(previewTotal(line({ quantity: "x" }), variant)).toBeNull();
  });
});

describe("linesFrom", () => {
  const saved: Line = {
    id: "l1",
    line_no: 1,
    product_id: "p1",
    variant_id: "v1",
    sku: "T-1L",
    quantity: { value: "2.000", unit: "bottle" },
    unit_price: { amount: "100.0000", currency: "INR" },
    list_price: { amount: "100.0000", currency: "INR" },
    discount_percent: 0,
    tax_amount: { amount: "0.00", currency: "INR" },
    line_total: { amount: "200.00", currency: "INR" },
    approval_reasons: [],
  };
  it("leaves the price blank when it equals the list price", () => {
    expect(linesFrom([saved])[0]?.unit_price).toBe("");
  });
  it("keeps an agreed price that differs from list", () => {
    const below = { ...saved, unit_price: { amount: "90.5000", currency: "INR" } };
    expect(linesFrom([below])[0]?.unit_price).toBe("90.5");
  });
});

describe("labels and formatting", () => {
  it("trims trailing zeros", () => {
    expect(trimZeros("100.0000")).toBe("100");
    expect(trimZeros("90.5000")).toBe("90.5");
    expect(trimZeros("120")).toBe("120");
  });
  it("describes approval reasons", () => {
    expect(approvalReasons(["discount", "no_list_price"])).toBe("Discount above the free limit; No list price for this customer");
    expect(approvalReasons(["something_new"])).toBe("something_new");
  });
  it("tones statuses", () => {
    expect(statusTone("confirmed")).toBe("badge-ok");
    expect(statusTone("pending_approval")).toBe("badge-warn");
    expect(statusTone("cancelled")).toBe("badge-danger");
    expect(statusTone("draft")).toBe("");
  });
  it("labels customer types", () => {
    expect(customerTypeLabel(undefined)).toBe("All customers");
    expect(customerTypeLabel("dealer")).toBe("Dealer");
  });
  it("formats money for display", () => {
    expect(formatMoney({ amount: "1234.5", currency: "INR" })).toContain("1,234.50");
    expect(formatMoney(undefined)).toBe("—");
  });
});
