import { Suspense } from "react";
import { ContextView } from "@/views/AdvancedTools";

export default function Page() {
  return (
    <Suspense fallback={null}>
      <ContextView />
    </Suspense>
  );
}
