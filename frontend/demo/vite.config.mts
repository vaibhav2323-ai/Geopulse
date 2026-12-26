import path from "node:path";
import { defineConfig, type Plugin } from "vite";

const here = import.meta.dirname, src = path.resolve(here, "../src");
/** Swaps the few modules that need a server or the Next.js router. */
const swap: Plugin = {
  name: "saved-copy", enforce: "pre",
  resolveId(id, from) {
    if (id === "next/link" || id === "next/navigation" || id === "next/dynamic") return path.join(here, "nav.tsx") + "?" + id.slice(5);
    if (id === "maplibre-gl" && from?.startsWith(src)) return path.join(here, "maplibre.ts");
    if ((id === "@/lib/api" || id === "./api" || id === src + "/lib/api") && from?.startsWith(src)) return path.join(here, "api.ts");
  },
  load(id) { const m = id.match(/nav\.tsx\?(link|dynamic|navigation)$/); if (m) return m[1] === "navigation" ? `export * from ${JSON.stringify(path.join(here, "nav.tsx"))}` : `export { ${m[1] === "link" ? "Link" : "dynamic"} as default } from ${JSON.stringify(path.join(here, "nav.tsx"))}`; },
  transformIndexHtml: { order: "post", handler: (h) => h.replace(" crossorigin", "") },
  transform(code, id) {
    if (id.startsWith(src)) return code.replace('new URL("/maplibre/maplibre-gl-worker.mjs", window.location.origin)', 'new URL("maplibre-worker.js", document.baseURI)').replace('"/world.json"', 'new URL("world.json", document.baseURI).href').replaceAll("window.location.pathname", '"/"');
  },
};
export default defineConfig({
  root: here, base: "./", publicDir: false, plugins: [swap], resolve: { alias: { "@": src } }, define: { "process.env.NEXT_PUBLIC_TERRAMIND_API_URL": '""' },
  build: { outDir: process.env.DEMO_OUT || path.resolve(here, "../out-demo"), emptyOutDir: false, assetsDir: "app", modulePreload: false, rolldownOptions: { output: { codeSplitting: false, entryFileNames: "app/app.js" } } },
});
