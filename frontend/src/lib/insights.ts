import type { Confidence, Family } from "./explore";
import type { Bbox, Geometry } from "./types";

export type Evidence = { type: "observed" | "measured" | "model" | "human"; text: string; ref?: { detection_id: string; images: string[]; dates: string[] } };
export type Part = { key: "detection" | "pictures" | "meaning"; name: string; level: "strong" | "fair" | "weak"; word: string; text: string };
export type Factor = { key: string; name: string; effect: "up" | "down" | "none"; text: string };
export type Insight = {
  event_id: string; headline: string; category: string; family: Family; lon: number; lat: number; area_ha: number; review: string; began_after: string | null; first: string; last: string; rank: number; where: string | null; area: string; roi_id: string | null;
  what: string; why: string; confidence: Confidence; events: number; bbox: Bbox; geometry: Geometry; status: string; verified: boolean; evidence: Evidence[]; reliability: Part[]; could_also_be: { text: string; because: string }[];
  action: { do: "compare" | "watch"; text: string }; factors: Factor[]; recent: boolean; watched: boolean; dismissed: boolean; assigned_to: string | null; limits: string; flags?: { reason: string | null; dismissed_by: string | null; assigned_by: string | null } | null;
};
export type Feed = { items: Insight[]; total: number; changes: number; partial: boolean; counts: { important: number; passing: number } };
/** What kind of statement a piece of evidence is. The words are the same on every page. */
export const STATEMENT: Record<Evidence["type"] | "possible", { name: string; text: string }> = {
  observed: { name: "Seen", text: "Stored directly from an image" }, measured: { name: "Measured", text: "A number calculated from two images" }, model: { name: "Model", text: "The opinion of the building network. It can be wrong" },
  human: { name: "Person", text: "Somebody looked at the pictures" }, possible: { name: "Possible", text: "An explanation that is not proven" },
};
