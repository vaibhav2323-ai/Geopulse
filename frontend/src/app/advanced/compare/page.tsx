import { Suspense } from "react";
import { CompareDates } from "@/views/AdvancedAnalysis";

export default function Page() {
  return (
    <Suspense fallback={null}>
      <CompareDates />
    </Suspense>
  );
}
