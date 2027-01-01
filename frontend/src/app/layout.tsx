import type { Metadata } from "next";
import "./globals.css";
import Shell from "@/components/Shell";
import { BOOT } from "@/lib/boot";

export const metadata: Metadata = {
  title: "GeoPulse",
  description: "Find, follow and forecast change anywhere on Earth from satellite images.",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en" suppressHydrationWarning>
      {/* every page waits for this answer, so the browser asks for it together with the code instead of after it */}
      <head><script dangerouslySetInnerHTML={{ __html: BOOT }} />{!process.env.NEXT_PUBLIC_TERRAMIND_API_URL && <link rel="preload" href="/api/auth/state" as="fetch" crossOrigin="anonymous" />}</head>
      <body>
        <Shell>{children}</Shell>
      </body>
    </html>
  );
}
