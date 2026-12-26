import { Suspense } from "react";
import View from "@/views/Explore";

export default function Page() {
  return (
    <Suspense fallback={null}>
      <View />
    </Suspense>
  );
}
