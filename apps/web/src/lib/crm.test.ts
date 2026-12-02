import { describe, expect, it } from "vitest";

import {
  LEAD_TRANSITIONS,
  endOfToday,
  fromLocalInput,
  humanise,
  isOverdue,
  matchReasons,
  toLocalInput,
} from "./crm";

describe("crm helpers", () => {
  it("humanises codes", () => {
    expect(humanise("on_hold")).toBe("On hold");
    expect(humanise(undefined)).toBe("");
  });

  it("explains match reasons, falling back to a readable code", () => {
    expect(matchReasons("phone,gstin")).toBe("same phone, same GSTIN");
    expect(matchReasons("contact_email, something_new")).toBe("a contact has this email, Something new");
  });

  it("round-trips datetime-local values through ISO", () => {
    const date = new Date(2026, 3, 5, 9, 7);
    const local = toLocalInput(date);
    expect(local).toBe("2026-04-05T09:07");
    expect(fromLocalInput(local)).toBe(date.toISOString());
    expect(fromLocalInput("")).toBeUndefined();
    expect(fromLocalInput("not a date")).toBeUndefined();
  });

  it("finds the end of the local day and overdue follow-ups", () => {
    const now = new Date(2026, 3, 5, 9, 7);
    const end = endOfToday(now);
    expect([end.getDate(), end.getHours(), end.getMinutes()]).toEqual([5, 23, 59]);
    expect(isOverdue(new Date(2026, 3, 5, 9, 6).toISOString(), now)).toBe(true);
    expect(isOverdue(new Date(2026, 3, 5, 9, 8).toISOString(), now)).toBe(false);
    expect(isOverdue(undefined, now)).toBe(false);
  });

  it("mirrors the backend status rules", () => {
    expect(LEAD_TRANSITIONS.converted).toEqual([]);
    expect(LEAD_TRANSITIONS.assigned).not.toContain("new");
    expect(LEAD_TRANSITIONS.lost).toEqual(["contacted"]);
    expect(LEAD_TRANSITIONS.junk).toEqual(["contacted"]);
  });
});
