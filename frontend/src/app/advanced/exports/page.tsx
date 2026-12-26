import { Suspense } from "react";
import { ExportsView } from "@/views/AdvancedTools";

export default function Page() {
  return (
    <Suspense fallback={null}>
      <ExportsView />
    </Suspense>
  );
}
