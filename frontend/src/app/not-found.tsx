import Link from "@/components/Link";

export default function NotFound() {
  return (
    <div className="mx-auto max-w-lg px-5 py-20 text-center">
      <h1 className="text-[20px] font-semibold">This page does not exist</h1>
      <p className="mt-1.5 text-[14px] text-ink-2">The address may be misspelt, or the page has moved.</p>
      <p className="mt-5 flex justify-center gap-5 text-[14px]"><Link href="/overview/">Overview</Link><Link href="/">Map</Link><Link href="/events/">Changes</Link><Link href="/help/">Help</Link></p>
    </div>
  );
}
