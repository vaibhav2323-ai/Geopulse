import { Suspense } from "react";
import View from "@/views/Agent";

export default function Page() {
  return (
    <Suspense fallback={null}>
      <View />
    </Suspense>
  );
}
