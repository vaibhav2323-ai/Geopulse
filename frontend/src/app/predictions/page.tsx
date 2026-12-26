import { Suspense } from "react";
import View from "@/views/Predictions";

export default function Page() {
  return (
    <Suspense fallback={null}>
      <View />
    </Suspense>
  );
}
