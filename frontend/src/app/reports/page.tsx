import { Suspense } from "react";
import View from "@/views/Reports";

export default function Page() {
  return (
    <Suspense fallback={null}>
      <View />
    </Suspense>
  );
}
