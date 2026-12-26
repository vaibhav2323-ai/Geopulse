import { Suspense } from "react";
import { PixelInspector } from "@/views/AdvancedAnalysis";

export default function Page() {
  return (
    <Suspense fallback={null}>
      <PixelInspector />
    </Suspense>
  );
}
