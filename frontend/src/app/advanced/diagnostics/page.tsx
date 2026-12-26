import { Suspense } from "react";
import { DiagnosticsView } from "@/views/AdvancedTools";

export default function Page() {
  return (
    <Suspense fallback={null}>
      <DiagnosticsView />
    </Suspense>
  );
}
