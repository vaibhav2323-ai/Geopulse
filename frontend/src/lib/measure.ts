// Lengths and areas on the ground, from positions in degrees. The Earth as a ball: good to about half a percent.
type P = [number, number];
const R = 6371008.8, rad = (d: number) => (d * Math.PI) / 180;

export function lengthM(line: P[]): number {
  let sum = 0;
  for (let i = 1; i < line.length; i++) {
    const [[a, b], [c, d]] = [line[i - 1], line[i]], x = Math.sin(rad(d - b) / 2) ** 2 + Math.cos(rad(b)) * Math.cos(rad(d)) * Math.sin(rad(c - a) / 2) ** 2;
    sum += 2 * R * Math.asin(Math.min(1, Math.sqrt(x)));
  }
  return sum;
}
/** The ground inside a ring. The last point is joined to the first. */
export function areaM2(ring: P[]): number {
  let sum = 0;
  ring.forEach(([a, b], i) => { const [c, d] = ring[(i + 1) % ring.length]; sum += rad(c - a) * (2 + Math.sin(rad(b)) + Math.sin(rad(d))); });
  return Math.abs((sum * R * R) / 2);
}
