declare const process: { env: Record<string, string | undefined> };
import { defineConfig } from "@playwright/test";

// End-to-end test of the UI workflow against tests/e2e_server.py (synthetic test rasters, throw-away database).
// PYTHON must point at the terramind-redesign interpreter, e.g. PYTHON=C:\...\envs\terramind-redesign\python.exe
const python = process.env.PYTHON ?? "python";
export default defineConfig({
  testDir: "e2e",
  timeout: 120_000,
  use: { baseURL: "http://127.0.0.1:5174", viewport: { width: 1600, height: 900 }, trace: "off",
    launchOptions: process.env.PW_CHROMIUM ? { executablePath: process.env.PW_CHROMIUM } : undefined },
  webServer: [
    { command: `${python} ../tests/e2e_server.py`, url: "http://127.0.0.1:8011/api/health", reuseExistingServer: false, timeout: 60_000 },
    { command: "npx vite --port 5174 --strictPort --host 127.0.0.1", url: "http://127.0.0.1:5174", reuseExistingServer: false, timeout: 60_000,
      env: { TERRAMIND_API_URL: "http://127.0.0.1:8011" } },
  ],
});
