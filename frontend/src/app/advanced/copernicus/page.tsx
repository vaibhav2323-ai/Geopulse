import { Suspense } from "react";
import { CopernicusView } from "@/views/AdvancedTools";

export default function Page() {
  return (
    <Suspense fallback={null}>
      <CopernicusView />
    </Suspense>
  );
}
