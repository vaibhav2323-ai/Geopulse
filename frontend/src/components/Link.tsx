"use client";
// A link that fetches its page when the mouse or the keyboard reaches it. Fetching every linked page with each page cost a weak computer up to 50 requests.
import NextLink from "next/link";
import { useRouter } from "next/navigation";
import type { ComponentProps } from "react";

export default function Link({ href, onPointerEnter, onFocus, ...rest }: ComponentProps<typeof NextLink>) {
  const router = useRouter();
  const ahead = () => { if (typeof href === "string" && href.startsWith("/") && !href.startsWith("/api/")) router.prefetch(href); };
  return <NextLink href={href} onPointerEnter={(e) => { ahead(); onPointerEnter?.(e); }} onFocus={(e) => { ahead(); onFocus?.(e); }} {...rest} prefetch={false} />;
}
