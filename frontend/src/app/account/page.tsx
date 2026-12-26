import { Suspense } from "react";
import View from "@/views/Account";

export default function Page() {
  return (
    <Suspense fallback={null}>
      <View />
    </Suspense>
  );
}
