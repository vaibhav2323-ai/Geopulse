import { Suspense } from "react";
import View from "@/views/Investigations";

export default function Page() {
  return (
    <Suspense fallback={null}>
      <View />
    </Suspense>
  );
}
