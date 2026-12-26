import { Suspense } from "react";
import { AreaStats } from "@/views/AdvancedAnalysis";

export default function Page() {
  return (
    <Suspense fallback={null}>
      <AreaStats />
    </Suspense>
  );
}
