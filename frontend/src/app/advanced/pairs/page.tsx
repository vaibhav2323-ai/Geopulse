import { Suspense } from "react";
import { PairsQuality } from "@/views/AdvancedAnalysis";

export default function Page() {
  return (
    <Suspense fallback={null}>
      <PairsQuality />
    </Suspense>
  );
}
