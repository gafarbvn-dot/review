"use client";

import { Suspense } from "react";

import { NewDocument } from "@/components/NewDocument";
import { Loading } from "@/components/States";

export default function NewOrderPage() {
  return (
    <Suspense fallback={<Loading />}>
      <NewDocument kind="order" />
    </Suspense>
  );
}
