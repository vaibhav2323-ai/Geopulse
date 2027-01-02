import type { ReactNode } from "react";

/** One set of line icons for the whole product: 24 by 24, the same stroke, no fills. */
const PATHS = {
  search: <><circle cx="10.5" cy="10.5" r="6.5" /><path d="M15.5 15.5 21 21" /></>,
  layers: <><path d="M12 3 21 8l-9 5-9-5Z" /><path d="m3 12.5 9 5 9-5M3 17l9 5 9-5" /></>,
  filter: <path d="M3.5 5h17M7 12h10M10.5 19h3" />,
  calendar: <><rect x="3.5" y="5" width="17" height="15.5" rx="2" /><path d="M3.5 10h17M8 2.5V7M16 2.5V7" /></>,
  compare: <><rect x="3.5" y="4.5" width="17" height="15" rx="1.5" /><path d="M12 2.5v19M6.5 12H9M15 12h2.5" /></>,
  plus: <path d="M12 5v14M5 12h14" />, minus: <path d="M5 12h14" />,
  close: <path d="m6 6 12 12M18 6 6 18" />,
  left: <path d="m14.5 5-7 7 7 7" />, right: <path d="m9.5 5 7 7-7 7" />, down: <path d="m5.5 9 6.5 6.5L18.5 9" />,
  fit: <path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5" />,
  rectangle: <><rect x="4.5" y="6.5" width="15" height="11" /><circle cx="4.5" cy="6.5" r="1.7" fill="currentColor" /><circle cx="19.5" cy="17.5" r="1.7" fill="currentColor" /></>,
  polygon: <path d="M5 9.5 12 4l8 6-4 9.5H7Z" />,
  pin: <><path d="M12 21.5s7-6.4 7-11.7A7 7 0 0 0 5 9.800c0 5.3 7 11.7 7 11.700Z" /><circle cx="12" cy="9.8" r="2.4" /></>,
  area: <path d="M4 4h16v16H4ZM4 9.500h3M4 15h3M9.5 20v-3M15 20v-3" />,
  check: <path d="m4.5 12.5 5 5 10-11" />, question: <><circle cx="12" cy="12" r="9" /><path d="M9.3 9.200a2.8 2.8 0 1 1 3.9 2.700c-.800.4-1.2.900-1.2 1.900M12 17v.1" /></>,
  reject: <><circle cx="12" cy="12" r="9" /><path d="m6 6 12 12" /></>,
  map: <path d="M3 6.5 9 4l6 2.500L21 4v13.500L15 20l-6-2.500L3 20ZM9 4v13.500M15 6.500V20" />,
  satellite: <path d="m8 3 5 5-4 4-5-5ZM16 11l5 5-4 4-5-5ZM10.5 10.500l3 3M4 15a5 5 0 0 0 5 5M4 19a1.5 1.5 0 0 0 1 1" />,
  clock: <><circle cx="12" cy="12" r="8.5" /><path d="M12 7v5l3.5 2" /></>,
  spark: <path d="M12 3.5 13.9 9l5.6 1.9-5.6 1.900L12 18.500l-1.9-5.700L4.5 10.9 10.1 9ZM19 16.500v4M17 18.500h4" />,
} satisfies Record<string, ReactNode>;
export type IconName = keyof typeof PATHS;

export default function Icon({ name, size = 18, className = "" }: { name: IconName; size?: number; className?: string }) {
  return <svg className={`shrink-0 ${className}`} width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinejoin="round" strokeLinecap="round" aria-hidden>{PATHS[name]}</svg>;
}
