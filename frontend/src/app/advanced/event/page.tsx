import { Suspense } from "react";
import View from "@/views/EventDetail";

export default function Page() {
  return (
    <Suspense fallback={null}>
      <View advanced />
    </Suspense>
  );
}
