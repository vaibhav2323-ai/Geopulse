import { Suspense } from "react";
import { ObservationsView } from "@/views/AdvancedTools";

export default function Page() {
  return (
    <Suspense fallback={null}>
      <ObservationsView />
    </Suspense>
  );
}
