import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import { viteStaticCopy } from "vite-plugin-static-copy";

// CesiumJS loads workers and assets at runtime from CESIUM_BASE_URL; they are copied from node_modules/cesium.
const cesiumSource = "node_modules/cesium/Build/Cesium";
const cesiumBaseUrl = "cesium";
declare const process: { env: Record<string, string | undefined> };

export default defineConfig({
  define: { CESIUM_BASE_URL: JSON.stringify(`/${cesiumBaseUrl}`) },
  plugins: [
    react(),
    tailwindcss(),
    viteStaticCopy({
      targets: [
        { src: `${cesiumSource}/ThirdParty`, dest: cesiumBaseUrl, rename: { stripBase: 4 } },
        { src: `${cesiumSource}/Workers`, dest: cesiumBaseUrl, rename: { stripBase: 4 } },
        { src: `${cesiumSource}/Assets`, dest: cesiumBaseUrl, rename: { stripBase: 4 } },
        { src: `${cesiumSource}/Widgets`, dest: cesiumBaseUrl, rename: { stripBase: 4 } },
      ],
    }),
  ],
  resolve: { alias: { "@": "/src" } },
  server: {
    port: 5173,
    strictPort: true,
    // The API (terramind-redesign env) runs on 8001. The proxy keeps the browser on one origin.
    proxy: { "/api": { target: process.env.TERRAMIND_API_URL ?? "http://127.0.0.1:8001", changeOrigin: false } },
  },
  cacheDir: ".vite",
  test: { environment: "jsdom", setupFiles: ["./src/test/setup.ts"], include: ["src/**/*.test.{ts,tsx}"], css: false },
});
