import { Suspense } from "react";
import View from "@/views/Projects";

export default function Page() {
  return (
    <Suspense fallback={null}>
      <View />
    </Suspense>
  );
}
