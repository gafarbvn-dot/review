import { describe, expect, it } from "vitest";

import { EMPTY_TARGETS, needsTarget, scopeLabel, targetPath, type ScopeTargets } from "./scopes";

const targets: ScopeTargets = {
  ...EMPTY_TARGETS,
  territories: [
    { id: "s", name: "Test State", kind: "state", parent_id: null, is_active: true },
    { id: "d", name: "Test District", kind: "district", parent_id: "s", is_active: true },
    { id: "loop", name: "Loop", parent_id: "loop", is_active: true },
  ],
};

describe("scopes", () => {
  it("labels granted scopes", () => {
    expect(scopeLabel("company", null, targets)).toBe("");
    expect(scopeLabel("assigned_records", null, targets)).toBe("own records");
    expect(scopeLabel("territory", "d", targets)).toBe("Test State › Test District");
    expect(scopeLabel("facility", "x", targets)).toBe("facility (unknown)");
  });

  it("builds territory paths without looping", () => {
    const loop = targets.territories.find((t) => t.id === "loop")!;
    expect(targetPath(loop, targets.territories)).toBe("Loop");
  });

  it("knows which scopes need a target", () => {
    expect(needsTarget("territory")).toBe(true);
    expect(needsTarget("assigned_records")).toBe(false);
  });
});
