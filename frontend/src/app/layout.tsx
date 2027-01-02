import type { Metadata } from "next";
import "./globals.css";
import Shell from "@/components/Shell";
import { EARLY } from "@/lib/boot";

export const metadata: Metadata = {
  title: "GeoPulse",
  description: "Find, follow and forecast change anywhere on Earth from satellite images.",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en" suppressHydrationWarning>
      <head>{!process.env.NEXT_PUBLIC_TERRAMIND_API_URL && <script dangerouslySetInnerHTML={{ __html: EARLY }} />}</head>
      <body>
        <Shell>{children}</Shell>
      </body>
    </html>
  );
}
