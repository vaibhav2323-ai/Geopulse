import { Suspense } from "react";
import View from "@/views/Settings";

export default function Page() {
  return (
    <Suspense fallback={null}>
      <View />
    </Suspense>
  );
}
