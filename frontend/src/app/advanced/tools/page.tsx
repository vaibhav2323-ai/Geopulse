import { Suspense } from "react";
import { ToolsView } from "@/views/AdvancedTools";

export default function Page() {
  return (
    <Suspense fallback={null}>
      <ToolsView />
    </Suspense>
  );
}
