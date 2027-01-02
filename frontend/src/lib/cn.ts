import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

/** Joins class names. A later one wins over an earlier one of the same kind. */
export const cn = (...c: ClassValue[]) => twMerge(clsx(c));
