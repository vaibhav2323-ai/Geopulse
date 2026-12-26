import { defineConfig } from "@playwright/test";

// End-to-end UI tests. They expect the synthetic test server to be running:
//   python tests/e2e/serve_synthetic.py --port 8765 --seed      (from the repository root, after `npm run build`)
// Uses the system Chrome (set CHROME_PATH) so no browser download is needed.
export default defineConfig({
  testDir: "tests/e2e",
  timeout: 120_000,
  workers: 1,
  reporter: [["list"]],
  use: {
    baseURL: process.env.E2E_BASE_URL || "http://127.0.0.1:8765",
    viewport: { width: 1440, height: 900 },
    launchOptions: { executablePath: process.env.CHROME_PATH || "/usr/bin/google-chrome", args: ["--no-sandbox"] },
  },
});
