import { Suspense } from "react";
import View from "@/views/NewInvestigation";

export default function Page() {
  return (
    <Suspense fallback={null}>
      <View advanced />
    </Suspense>
  );
}
