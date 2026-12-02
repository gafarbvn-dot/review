"use client";

import Link from "next/link";
import { useParams } from "next/navigation";

import { Empty } from "@/components/States";
import { PHASE_NAMES, findModule } from "@/lib/navigation";
import { useSession } from "@/lib/session";

// Honest placeholder for modules that are not built yet: no mock data, no inert buttons.
export default function ModulePage() {
  const params = useParams<{ module: string }>();
  const { can } = useSession();
  const item = findModule(params.module);

  if (!item) return <Empty title="Module not found" />;
  if (!can(item.permission)) {
    return (
      <div className="notice notice-warn" role="alert">
        <strong>You don’t have access to {item.label}.</strong>
        <p>Ask an administrator if you need it.</p>
      </div>
    );
  }

  return (
    <>
      <div className="page-header">
        <h1>{item.label}</h1>
      </div>
      <Empty title="Not built yet">
        This module is planned for phase {item.phase} ({PHASE_NAMES[item.phase]}). Nothing here is
        connected to live data yet. <Link href="/">Back to home</Link>
      </Empty>
    </>
  );
}
