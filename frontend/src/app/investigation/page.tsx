import { Suspense } from "react";
import View from "@/views/Investigation";

export default function Page() {
  return (
    <Suspense fallback={null}>
      <View />
    </Suspense>
  );
}
