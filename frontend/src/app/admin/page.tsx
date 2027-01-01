import { Suspense } from "react";
import View from "@/views/Admin";

export default function Page() {
  return (
    <Suspense fallback={null}>
      <View />
    </Suspense>
  );
}
