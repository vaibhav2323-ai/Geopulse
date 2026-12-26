import { Suspense } from "react";
import View from "@/views/Ask";

export default function Page() {
  return (
    <Suspense fallback={null}>
      <View />
    </Suspense>
  );
}
