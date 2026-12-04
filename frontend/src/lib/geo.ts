import type { Bbox, Geometry } from "@/api/types";

/** Rectangle polygon from [west, south, east, north] (WGS84). Geometry construction only; areas are computed by the backend. */
export function bboxPolygon([w, s, e, n]: Bbox): Geometry {
  return { type: "Polygon", coordinates: [[[w, s], [e, s], [e, n], [w, n], [w, s]]] };
}

export function geometryBbox(g: Geometry): Bbox {
  const pts: number[][] = [];
  const walk = (c: unknown): void => {
    if (Array.isArray(c) && typeof c[0] === "number") pts.push(c as number[]);
    else if (Array.isArray(c)) c.forEach(walk);
  };
  walk(g.coordinates);
  const xs = pts.map((p) => p[0]); const ys = pts.map((p) => p[1]);
  return [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)];
}

export function bboxIntersects(a: Bbox, b: Bbox): boolean {
  return a[0] < b[2] && a[2] > b[0] && a[1] < b[3] && a[3] > b[1];
}

/** Extract a Polygon / MultiPolygon from uploaded GeoJSON (FeatureCollection, Feature or bare geometry). */
export function geometryFromGeoJSON(obj: any): Geometry {
  if (!obj || typeof obj !== "object") throw new Error("Not a GeoJSON object");
  if (obj.type === "FeatureCollection") {
    const polys = (obj.features ?? []).map((f: any) => f?.geometry).filter((g: any) => g && (g.type === "Polygon" || g.type === "MultiPolygon"));
    if (!polys.length) throw new Error("No polygon in the file");
    if (polys.length === 1) return polys[0];
    return { type: "MultiPolygon", coordinates: polys.flatMap((g: any) => (g.type === "Polygon" ? [g.coordinates] : g.coordinates)) };
  }
  if (obj.type === "Feature") return geometryFromGeoJSON(obj.geometry);
  if (obj.type === "Polygon" || obj.type === "MultiPolygon") return obj;
  throw new Error(`Unsupported geometry type ${obj.type}; use a Polygon or MultiPolygon`);
}
