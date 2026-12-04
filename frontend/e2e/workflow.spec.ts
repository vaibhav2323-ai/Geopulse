declare const process: { env: Record<string, string | undefined> };
import { expect, test } from "@playwright/test";

// Full workflow on SYNTHETIC test rasters (tests/synthetic.py): verifies wiring only, never analytical results.
test("area → search → select → analyse → compare → layers → inspect → events → exports", async ({ page, request }) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));

  await page.goto("/");
  await expect(page.getByTestId("api-status")).toContainText("v");                         // 1 API reachable
  await expect(page.getByTestId("study-area-akurdi-pimpri")).toBeVisible();                 // 2 study areas from config

  // 3 custom bounding-box area covering the synthetic rasters (printed by tests/e2e_server.py)
  const syn = process.env.E2E_BBOX ?? "73.76922,18.65590,73.78450,18.67045";
  await page.getByPlaceholder("73.75, 18.63, 73.80, 18.68").fill(syn);
  await page.getByRole("button", { name: "Use", exact: true }).click();
  await expect(page.getByTestId("topbar-area")).toContainText("Bounding box");

  await page.getByTestId("nav-images").click();                                              // 4 search
  await page.getByTestId("search-btn").click();
  await expect(page.getByTestId("obs-table")).toContainText("10 Jan 2023");
  await expect(page.getByTestId("chart-observations")).toBeVisible();                        // 5 observation chart
  await page.getByRole("button", { name: "Analyse" }).click();                               // 6 selection → analysis

  await page.getByTestId("run-btn").click();                                                 // 7 run with real progress
  await expect(page.getByTestId("run-status")).toContainText("Completed", { timeout: 90_000 });
  await expect(page.getByTestId("results-summary")).toBeVisible();                           // 8 results
  await expect(page.getByTestId("key-findings")).toBeVisible();                              // 9 findings
  await page.getByText("Data sources & methods").click();
  await expect(page.getByText("Limitations and uncertainty")).toBeVisible();

  await expect(page.getByTestId("tl-2025-01-15")).toBeVisible();                             // 10 timeline dates
  await page.getByTestId("tl-2024-01-12").click();
  await expect(page.getByTestId("timeline")).toContainText("12 Jan 2024");

  await expect(page.getByTestId("map-legend")).toBeVisible();                                // 11 legend for overlay
  const layer = page.waitForResponse((r) => r.url().includes("/layers/") && r.url().includes(".png"));
  await page.getByTestId("layer-control").getByLabel("Change layer").selectOption("classes");  // 12 change layer
  expect((await layer).status()).toBe(200);

  await page.getByText("Image pairs used for detection").click();                           // pair inspection
  const before = page.getByAltText(/^Before · /);
  await before.scrollIntoViewIfNeeded();
  await expect.poll(() => before.evaluate((e) => (e as HTMLImageElement).naturalWidth)).toBeGreaterThan(0);
  await page.getByText("Compare several dates").click();                                     // multi-date view
  const multi = page.getByAltText("true_color 2024-01-12");
  await multi.scrollIntoViewIfNeeded();
  await expect.poll(() => multi.evaluate((e) => (e as HTMLImageElement).naturalWidth)).toBeGreaterThan(0);

  await page.getByRole("button", { name: "Swipe" }).click();                                 // 13 comparison view
  await expect(page.getByLabel("Swipe position")).toBeVisible();

  await page.getByTestId("nav-changes").click();                                             // 14 events from run
  await expect(page.getByTestId("events-table")).toBeVisible();

  await page.getByTestId("nav-reports").click();                                             // 15 exports
  const resp = await request.get(await page.getByRole("link", { name: /Change classes \(GeoTIFF\)/ }).getAttribute("href").then((h) => `http://127.0.0.1:5174${h}`));
  expect(resp.status()).toBe(200);
  expect(errors).toEqual([]);
});
