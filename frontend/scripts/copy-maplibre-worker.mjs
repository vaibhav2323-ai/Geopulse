// Copies MapLibre's web-worker bundle into public/ so the static export can load it from a stable URL.
// (Turbopack does not rewrite MapLibre 6's `new URL(..., import.meta.url)` worker reference correctly.)
import fs from "node:fs";
import path from "node:path";
const src = path.resolve("node_modules/maplibre-gl/dist/maplibre-gl-worker.mjs");
const dst = path.resolve("public/maplibre/maplibre-gl-worker.mjs");
fs.mkdirSync(path.dirname(dst), { recursive: true });
fs.copyFileSync(src, dst);
console.log("copied", path.relative(process.cwd(), dst));
