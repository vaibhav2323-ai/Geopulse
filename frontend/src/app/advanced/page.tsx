import { Suspense } from "react";
import { AdvancedHome } from "@/views/AdvancedAnalysis";

export default function Page() {
  return (
    <Suspense fallback={null}>
      <AdvancedHome />
    </Suspense>
  );
}
