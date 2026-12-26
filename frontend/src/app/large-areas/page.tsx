import { Suspense } from "react";
import View from "@/views/LargeAreas";

export default function Page() {
  return (
    <Suspense fallback={null}>
      <View />
    </Suspense>
  );
}
