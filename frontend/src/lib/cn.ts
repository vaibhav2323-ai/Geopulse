/** Joins class names and leaves out what is not set. Two names of the same kind are not sorted out: pass only one. */
export const cn = (...c: (string | false | null | undefined)[]) => c.filter(Boolean).join(" ");
