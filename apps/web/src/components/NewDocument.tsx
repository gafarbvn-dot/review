"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";

import { DocumentEditor } from "@/components/Sales";
import { Loading, NoAccess } from "@/components/States";
import { api } from "@/lib/api";
import type { Organisation } from "@/lib/crm";
import { useSession } from "@/lib/session";

/** Shared by new quotations and new orders. `?organisation_id=` preselects the customer. */
export function NewDocument({ kind }: { kind: "quotation" | "order" }) {
  const { can } = useSession();
  const router = useRouter();
  const params = useSearchParams();
  const preset = params.get("organisation_id");
  const [customer, setCustomer] = useState<Organisation | null | undefined>(preset ? undefined : null);
  const permission = kind === "quotation" ? "sales.quotations.manage" : "sales.orders.manage";

  useEffect(() => {
    if (!preset) return;
    api<Organisation>(`/organisations/${preset}`)
      .then(({ data }) => setCustomer(data))
      .catch(() => setCustomer(null));
  }, [preset]);

  if (!can(permission)) return <NoAccess what={kind === "quotation" ? "creating quotations" : "creating orders"} />;
  const list = kind === "quotation" ? "/sales/quotations" : "/sales/orders";
  return (
    <>
      <div className="page-header">
        <div>
          <p className="small">
            <Link href={list}>{kind === "quotation" ? "Quotations" : "Orders"}</Link>
          </p>
          <h1>{kind === "quotation" ? "New quotation" : "New order"}</h1>
          <p className="muted">
            {kind === "quotation"
              ? "Saved as a draft. Submit it when ready; discounts go to a manager for approval first."
              : "For orders without a quotation. Saved as a draft; confirming it may need a manager’s approval."}
          </p>
        </div>
      </div>
      <section className="card">
        {customer === undefined ? (
          <Loading />
        ) : (
          <DocumentEditor
            kind={kind}
            customer={customer}
            onSaved={(doc) => router.push(`${list}/${doc.id}`)}
            onCancel={() => router.push(list)}
          />
        )}
      </section>
    </>
  );
}
