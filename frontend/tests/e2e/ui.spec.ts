import { expect, Page, test } from "@playwright/test";
import fs from "node:fs";

// All data in these runs come from SYNTHETIC rasters (tests/synthetic.py). Screenshots are UI verification only.
const SHOTS = process.env.SHOTS_DIR || "test-results/screenshots";
fs.mkdirSync(SHOTS, { recursive: true });
const shot = (page: Page, name: string) => page.screenshot({ path: `${SHOTS}/${name}.png`, fullPage: true });

function collectErrors(page: Page) {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("console", (m) => {
    // Basemap tiles cannot load in an offline sandbox; ignore those network errors only.
    if (m.type() === "error" && !/tile|openstreetmap|arcgis|Failed to load resource|ERR_|AJAXError/i.test(m.text())) errors.push(m.text());
  });
  return errors;
}

test("start page shows the map, the search box and the stored changes", async ({ page }) => {
  const errors = collectErrors(page);
  await page.goto("/");
  await expect(page.getByPlaceholder(/Search a city/)).toBeVisible();
  await expect(page.getByRole("link", { name: "Analyses" })).toBeVisible();
  await expect(page.getByText(/change(s)? in this view/).first()).toBeVisible({ timeout: 15_000 });
  await page.getByRole("radio", { name: "All changes" }).click();
  await expect(page.getByRole("heading", { name: /change(s)? in this view/ })).toBeVisible();
  await page.getByRole("radio", { name: "Top 10" }).click();
  await page.locator("aside ol > li button").first().click();
  await expect(page.getByText("Next:")).toBeVisible();
  await page.getByText("Back to the list").click();
  await shot(page, "01_home");
  expect(errors).toEqual([]);
});

test("prototype flow: guided investigation from saved area to results, events and report", async ({ page }) => {
  const errors = collectErrors(page);
  await page.goto("/new/");
  await page.getByLabel("Area selection method").selectOption("saved");
  const saved = page.getByLabel("Saved area");
  const opt = saved.locator("option", { hasText: "Synthetic test area" });
  await expect(opt).toHaveCount(1);
  await saved.selectOption((await opt.getAttribute("value"))!);
  await expect(page.getByText("Selected area")).toBeVisible();
  await page.waitForTimeout(800);
  await shot(page, "02_new_step1_area");
  await page.getByRole("button", { name: "Continue" }).click();

  await page.getByLabel("Start date").fill("2023-01-01");
  await page.getByLabel("End date").fill("2025-02-01");
  await shot(page, "03_new_step2_time");
  await page.getByRole("button", { name: "Continue" }).click();
  await shot(page, "04_new_step3_source");
  await page.getByRole("button", { name: "Continue" }).click();
  await shot(page, "05_new_step4_analysis");
  await page.getByRole("button", { name: "Continue" }).click();

  await expect(page.getByText("Available satellite images")).toBeVisible();
  await expect(page.getByRole("cell", { name: "12 Jan 2024" }).first()).toBeVisible({ timeout: 30_000 });
  await shot(page, "06_new_step5_review");
  await page.getByRole("button", { name: "Run analysis" }).click();

  await page.waitForURL(/\/investigation\/\?id=INV-/);
  await expect(page.getByRole("tablist", { name: "Result sections" }).or(page.getByLabel("Result sections"))).toBeVisible({ timeout: 90_000 });
  await page.waitForTimeout(1000);
  await shot(page, "07_results_overview");

  const tabs = page.getByLabel("Result sections");
  for (const [label, name] of [["Map", "08_results_map"], ["Before", "09_results_before_after"], ["Timeline", "10_results_timeline"], ["Events", "11_results_events"], ["Report", "12_results_report"]] as const) {
    await tabs.getByRole("tab", { name: new RegExp(label, "i") }).first().click();
    await page.waitForTimeout(1200);
    await shot(page, name);
  }
  expect(errors).toEqual([]);
});

test("change events register and event detail", async ({ page }) => {
  const errors = collectErrors(page);
  await page.goto("/events/");
  await expect(page.locator("table.data").getByText("Vegetation-loss signal").first()).toBeVisible();
  await shot(page, "13_events");
  await page.locator("table.data tbody tr").first().click();
  await page.waitForURL(/\/event\/\?id=TM-/);
  await page.waitForTimeout(1200);
  await shot(page, "14_event_detail");
  expect(errors).toEqual([]);
});

test("advanced tools open the analysis that was looked at last", async ({ page }) => {
  const id = await finishedInvestigation(page);
  await page.goto(`/investigation/?id=${id}`);
  await expect(page.getByLabel("Result sections")).toBeVisible({ timeout: 15_000 });
  await page.goto("/advanced/compare/");
  await expect(page.getByRole("combobox", { name: "Investigation", exact: true })).toHaveValue(id);
  await page.goto("/advanced/history/");
  await expect(page.getByRole("combobox", { name: "Investigation", exact: true })).toHaveValue(id);
});

const ADVANCED = ["", "new", "observations", "compare", "history", "areas", "inspect", "pairs", "events", "context", "copernicus", "rois", "exports", "tools", "diagnostics"];
for (const [i, p] of ADVANCED.entries()) {
  test(`advanced workspace page /advanced/${p} renders`, async ({ page }) => {
    const errors = collectErrors(page);
    await page.goto(`/advanced/${p}${p ? "/" : ""}?inv=${await finishedInvestigation(page)}`);
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await page.waitForTimeout(p === "compare" || p === "history" || p === "areas" ? 3500 : 1500);
    await shot(page, `20_advanced_${String(i).padStart(2, "0")}_${p || "home"}`);
    expect(errors).toEqual([]);
  });
}

async function finishedInvestigation(page: Page): Promise<string> {
  const r = await page.request.get("/api/investigations?page_size=100");
  const j = (await r.json()) as { items: { investigation_id: string; status: string; params: { analysis_type?: string } }[] };
  return j.items.find((x) => x.status === "succeeded" && x.params.analysis_type !== "landcover")!.investigation_id;
}

test("pixel inspector returns values for a clicked location", async ({ page }) => {
  await page.goto(`/advanced/inspect/?inv=${await finishedInvestigation(page)}`);
  const map = page.getByRole("region", { name: "Pixel inspector map" });
  await expect(map).toBeVisible();
  await page.waitForTimeout(1500);
  const box = (await map.boundingBox())!;
  await page.mouse.click(box.x + box.width * 0.45, box.y + box.height * 0.45);
  await expect(page.getByText("Grid cell (row, col)")).toBeVisible({ timeout: 15_000 });
  await shot(page, "30_inspector_values");
});

test("help page explains terms", async ({ page }) => {
  await page.goto("/help/");
  await expect(page.getByText("NDVI").first()).toBeVisible();
  await shot(page, "31_help");
});

// ---------------------------------------------------------------- error scenarios

test("error: end date before start date blocks the wizard", async ({ page }) => {
  await page.goto("/new/");
  await expect(page.getByText("Selected area")).toBeVisible({ timeout: 15_000 });
  await page.getByRole("button", { name: "Continue" }).click();
  await page.getByLabel("Start date").fill("2025-01-01");
  await page.getByLabel("End date").fill("2024-01-01");
  await expect(page.getByRole("button", { name: "Continue" })).toBeDisabled();
  await shot(page, "40_error_dates");
});

test("error: no images in the period shows an explanation, not a crash", async ({ page }) => {
  await page.goto("/new/");
  await expect(page.getByText("Selected area")).toBeVisible({ timeout: 15_000 });
  await page.getByRole("button", { name: "Continue" }).click();
  await page.getByLabel("Start date").fill("2019-01-01");
  await page.getByLabel("End date").fill("2019-12-31");
  for (let k = 0; k < 3; k++) await page.getByRole("button", { name: "Continue" }).click();
  await expect(page.getByRole("alert").or(page.getByText(/No satellite images|no observations/i)).first()).toBeVisible({ timeout: 20_000 });
  await shot(page, "41_error_no_images");
});

test("error: unknown investigation id", async ({ page }) => {
  await page.goto("/investigation/?id=INV-DOESNOTEXIST");
  await expect(page.getByRole("alert").or(page.locator("text=/could not be found|not found/i").locator("visible=true")).first()).toBeVisible({ timeout: 15_000 });
  await shot(page, "42_error_not_found");
});

test("error: backend unreachable is explained with a fix", async ({ page }) => {
  await page.goto("/settings/");
  await page.evaluate(() => localStorage.setItem("terramind.apiBase", "http://127.0.0.1:9"));
  await page.goto("/events/");
  await expect(page.getByText(/could not be reached/i).first()).toBeVisible({ timeout: 15_000 });
  await shot(page, "43_error_backend_unreachable");
  await page.evaluate(() => localStorage.removeItem("terramind.apiBase"));
});

test("analysis step offers six explained options; OSM context is marked not configured", async ({ page }) => {
  await page.goto("/new/");
  await page.getByLabel("Area selection method").selectOption("saved");
  const saved = page.getByLabel("Saved area");
  const opt = saved.locator("option", { hasText: "Synthetic test area" });
  await saved.selectOption((await opt.first().getAttribute("value"))!);
  await page.waitForTimeout(500);
  for (let i = 0; i < 3; i++) await page.getByRole("button", { name: "Continue" }).click();
  const group = page.getByRole("radiogroup", { name: "Analysis type" });
  await expect(group.getByRole("radio")).toHaveCount(6);
  for (const name of ["Vegetation change", "Water-body change", "Built-up / bare-surface signal", "Land-cover transition", "Road and building context", "General multi-index"]) {
    await expect(group.getByRole("radio", { name: new RegExp(name) })).toBeVisible();
  }
  await group.getByRole("radio", { name: /Road and building context/ }).click();
  await expect(page.getByText(/needs a free ohsome API key/)).toBeVisible();
  await expect(page.getByRole("button", { name: "Continue" })).toBeDisabled();
  await shot(page, "05b_new_step4_six_options");
});

test("land-cover transition: wizard to results page (synthetic maps, labelled test data)", async ({ page }) => {
  const errors = collectErrors(page);
  await page.goto("/new/");
  await page.getByLabel("Area selection method").selectOption("saved");
  const saved = page.getByLabel("Saved area");
  const opt = saved.locator("option", { hasText: "Synthetic test area" });
  await saved.selectOption((await opt.first().getAttribute("value"))!);
  await page.waitForTimeout(500);
  await page.getByRole("button", { name: "Continue" }).click();
  await page.getByLabel("Start date").fill("2018-01-01");
  await page.getByLabel("End date").fill("2025-02-01");
  await page.getByRole("button", { name: "Continue" }).click();
  await page.getByRole("button", { name: "Continue" }).click();
  await page.getByRole("radiogroup", { name: "Analysis type" }).getByRole("radio", { name: /Land-cover transition/ }).click();
  await page.getByRole("button", { name: "Continue" }).click();
  await expect(page.getByText("Maps compared (expected)")).toBeVisible();
  await page.getByRole("button", { name: "Run analysis" }).click();
  await page.waitForURL(/\/investigation\/\?id=INV-/);
  await expect(page.getByRole("heading", { name: "Transition groups" })).toBeVisible({ timeout: 60_000 });
  await expect(page.getByText(/produced from test data/)).toBeVisible();
  await expect(page.getByRole("table", { name: "Class area by year" })).toContainText("Rangeland");
  await page.waitForTimeout(1200);
  await shot(page, "13_landcover_results");
  expect(errors).toEqual([]);
});

test("regions page lists finished results and only compares like with like", async ({ page }) => {
  await page.goto("/regions/");
  await expect(page.getByRole("heading", { name: "Regions", exact: true })).toBeVisible();
  await expect(page.getByText(/Synthetic test area/).first()).toBeVisible();
  await expect(page.getByText(/Regions are listed alphabetically, not ranked/)).toBeVisible();
  await expect(page.getByText("test data").first()).toBeVisible();
  await shot(page, "14_regions");
});
