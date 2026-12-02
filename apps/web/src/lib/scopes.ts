/** Role-grant scopes: what each one reaches and how to name a granted scope. */

export type ScopeTarget = { id: string; name: string; kind?: string | null; parent_id?: string | null; is_active: boolean };
export type ScopeTargets = { departments: ScopeTarget[]; territories: ScopeTarget[]; facilities: ScopeTarget[] };
export type ScopeType = "company" | "assigned_records" | "territory" | "facility" | "department";

export const EMPTY_TARGETS: ScopeTargets = { departments: [], territories: [], facilities: [] };

export const SCOPE_OPTIONS: { value: ScopeType; label: string; hint: string }[] = [
  { value: "company", label: "Company-wide", hint: "Every record the role's permissions cover." },
  {
    value: "assigned_records",
    label: "Own records only",
    hint: "Only leads and customer accounts this person owns. Typical for sales executives.",
  },
  { value: "territory", label: "Territory", hint: "Records in this territory and every territory under it." },
  { value: "facility", label: "Facility", hint: "Records at this plant or warehouse." },
  { value: "department", label: "Department", hint: "Records belonging to this department." },
];

const TARGET_KEY: Record<"territory" | "facility" | "department", keyof ScopeTargets> = {
  territory: "territories",
  facility: "facilities",
  department: "departments",
};

export function needsTarget(scope: ScopeType): scope is "territory" | "facility" | "department" {
  return scope === "territory" || scope === "facility" || scope === "department";
}

export function targetsFor(scope: ScopeType, targets: ScopeTargets): ScopeTarget[] {
  return needsTarget(scope) ? targets[TARGET_KEY[scope]] : [];
}

/** "Gujarat › Ahmedabad" for nested territories; guards against cycles. */
export function targetPath(target: ScopeTarget, all: ScopeTarget[]): string {
  const byId = new Map(all.map((t) => [t.id, t]));
  const names = [target.name];
  const seen = new Set([target.id]);
  let parent = target.parent_id ? byId.get(target.parent_id) : undefined;
  while (parent && !seen.has(parent.id)) {
    names.unshift(parent.name);
    seen.add(parent.id);
    parent = parent.parent_id ? byId.get(parent.parent_id) : undefined;
  }
  return names.join(" › ");
}

/** Short label for a granted scope, or "" for company-wide. */
export function scopeLabel(scopeType: string, scopeId: string | null, targets: ScopeTargets): string {
  if (scopeType === "company") return "";
  if (scopeType === "assigned_records") return "own records";
  if (!needsTarget(scopeType as ScopeType)) return scopeType;
  const list = targetsFor(scopeType as ScopeType, targets);
  const target = list.find((t) => t.id === scopeId);
  return target ? targetPath(target, list) : `${scopeType} (unknown)`;
}
