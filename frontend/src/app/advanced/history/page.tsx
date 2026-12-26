import { Suspense } from "react";
import { ChangeHistory } from "@/views/AdvancedAnalysis";

export default function Page() {
  return (
    <Suspense fallback={null}>
      <ChangeHistory />
    </Suspense>
  );
}
