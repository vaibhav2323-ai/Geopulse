import { Suspense } from "react";
import View from "@/views/Overview";

export default function Page() {
  return (
    <Suspense fallback={null}>
      <View />
    </Suspense>
  );
}
