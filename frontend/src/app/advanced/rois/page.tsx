import { Suspense } from "react";
import { RoisView } from "@/views/AdvancedTools";

export default function Page() {
  return (
    <Suspense fallback={null}>
      <RoisView />
    </Suspense>
  );
}
