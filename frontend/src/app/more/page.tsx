import { Suspense } from "react";
import View from "@/views/More";

export default function Page() {
  return (
    <Suspense fallback={null}>
      <View />
    </Suspense>
  );
}
