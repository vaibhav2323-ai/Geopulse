import { Suspense } from "react";
import View from "@/views/SystemHealth";

export default function Page() {
  return (
    <Suspense fallback={null}>
      <View />
    </Suspense>
  );
}
