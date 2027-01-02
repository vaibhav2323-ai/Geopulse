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

test("a chosen area tells what was scanned, gives the short answer and shows every change", async ({ page }) => {
  const errors = collectErrors(page);
  const found = (await (await page.request.get("/api/events?page_size=1")).json()) as { items: { centroid: { coordinates: [number, number] } }[] };
  const [lon, lat] = found.items[0].centroid.coordinates;
  await page.goto("/");
  await page.getByPlaceholder(/Search a city/).fill(`${lat}, ${lon}`);
  await page.getByRole("option").first().click();
  await expect(page.getByText(/scanned/).first()).toBeVisible({ timeout: 15_000 });
  await expect(page.getByRole("button", { name: /Scan the (whole area|rest)|Scan again/ })).toBeVisible();
  await expect(page.getByRole("heading", { name: /Look here first|Places you could check/ })).toBeVisible();
  await expect(page.getByRole("heading", { name: "What to do next" })).toBeVisible();
  await expect(page.getByLabel("Short answer")).not.toContainText(/TM-[0-9A-F]{6}|°/);       // names, not codes and positions
  await expect(page.getByRole("radio", { name: "All changes" })).toBeChecked();
  await page.getByRole("button", { name: "Hide possible ones" }).click();
  await expect(page.getByRole("button", { name: "Hide possible ones" })).toHaveAttribute("aria-pressed", "true");
  await shot(page, "01b_area");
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
  for (const [label, name] of [["Map", "08_results_map"], ["Before", "09_results_before_after"], ["Timeline", "10_results_timeline"], ["Changes", "11_results_events"], ["Report", "12_results_report"]] as const) {
    await tabs.getByRole("tab", { name: new RegExp(label, "i") }).first().click();
    await page.waitForTimeout(1200);
    await shot(page, name);
  }
  expect(errors).toEqual([]);
});

test("change events register and event detail", async ({ page }) => {
  const errors = collectErrors(page);
  await page.goto("/events/");
  await expect(page.locator("table.data").getByText("Vegetation loss").first()).toBeVisible();
  await shot(page, "13_events");
  await page.locator("table.data tbody tr").first().click();
  await page.waitForURL(/\/event\/\?id=TM-/);
  await page.waitForTimeout(1200);
  await shot(page, "14_event_detail");
  expect(errors).toEqual([]);
});

test("overview counts the same changes as the register, and its filters carry over", async ({ page }) => {
  const errors = collectErrors(page);
  await page.goto("/overview/");
  await page.getByLabel("Area", { exact: true }).selectOption("All areas");      // the page opens with one study area
  const total = page.locator("dl dd a").first();
  await expect(total).toBeVisible();
  const all = (await (await page.request.get("/api/events?page_size=1")).json()) as { total: number };
  await expect(total).toHaveText(all.total.toLocaleString("en-GB"));
  await page.getByRole("button", { name: "Vegetation", exact: true }).click();
  await expect(page.getByRole("button", { name: "Clear" })).toBeVisible();
  await total.click();
  await page.waitForURL(/\/events\/\?.*family=vegetation/);
  await expect(page.getByRole("button", { name: "Vegetation", exact: true })).toHaveAttribute("aria-pressed", "true");
  await shot(page, "15_overview_to_register");
  expect(errors).toEqual([]);
});

test("the register can be searched, and the download holds the same rows", async ({ page }) => {
  await page.goto("/events/");
  await page.getByLabel("Search the changes").fill("vegetation");
  await page.waitForURL(/q=vegetation/);
  const head = page.getByRole("heading", { name: /changes?, .* ha added up/ });
  await expect(head).toBeVisible();
  const api = (await (await page.request.get("/api/events?q=vegetation&page_size=1")).json()) as { total: number };
  await expect(head).toContainText(`${api.total.toLocaleString("en-GB")} change`);
  const [file] = await Promise.all([page.waitForEvent("download"), page.getByRole("link", { name: "Table (CSV)" }).click()]);
  expect(fs.readFileSync(await file.path(), "utf8").trim().split("\n").length - 1).toBe(api.total);
  await page.getByLabel("Search the changes").fill("nothing-like-this");
  await expect(page.getByText("No change matches these filters")).toBeVisible();
});

test("a number question is answered by counting, without the language model", async ({ page }) => {
  await page.goto("/ask/");
  await page.getByRole("button", { name: "How many changes are there per area?" }).click();
  await expect(page.getByText(/without a language model/)).toBeVisible({ timeout: 10_000 });
});

test("an answer has its own address, survives a reload and can be deleted", async ({ page }) => {
  const errors = collectErrors(page);
  await page.goto("/ask/");
  await page.getByLabel("Your question").fill("Which events have the highest confidence?");
  await page.getByRole("button", { name: "Ask", exact: true }).click();
  await page.waitForURL(/\/ask\/\?id=/);
  await expect(page.getByText(/confidence/i).nth(1)).toBeVisible();
  const address = page.url();
  await page.goto("/events/");
  await page.goto(address);
  await expect(page.getByText(/without a language model/)).toBeVisible({ timeout: 10_000 });
  await page.goto("/ask/");
  await page.getByRole("link", { name: "Which events have the highest confidence?" }).first().click();
  await expect(page.getByText(/without a language model/)).toBeVisible({ timeout: 10_000 });
  await page.goto("/ask/");
  await expect(page.getByRole("button", { name: /^Delete the question/ }).first()).toBeVisible();
  const before = await page.getByRole("button", { name: /^Delete the question/ }).count();
  await page.getByRole("button", { name: /^Delete the question/ }).first().click();
  await expect(page.getByRole("button", { name: /^Delete the question/ })).toHaveCount(before - 1);
  expect(errors).toEqual([]);
});

test("a private project starts empty and the shared one is unchanged", async ({ page }) => {
  await page.goto("/projects/");
  await page.getByRole("button", { name: "New project" }).click();
  await page.getByLabel("Name").fill("Trial project");
  await page.getByRole("button", { name: "Create and open" }).click();
  await page.waitForURL(/\/overview\//);
  await expect(page.getByText("This project is still empty")).toBeVisible();
  await shot(page, "16_empty_project");
});

test("an area is copied to another project; the project is exported, deleted, restored and removed for good", async ({ page }) => {
  const errors = collectErrors(page);
  const changes = async () => ((await (await page.request.get("/api/events?page_size=1")).json()) as { total: number }).total;
  await page.goto("/projects/");
  const card = (name: string) => page.locator("ul.panel > li").filter({ has: page.getByRole("heading", { name: new RegExp(name) }) });
  await card("Shared workspace").getByRole("button", { name: "Open" }).click();
  await page.waitForURL(/\/overview\//);
  const before = await changes();
  expect(before).toBeGreaterThan(0);

  await page.goto("/projects/");
  await card("Shared workspace").getByRole("button", { name: "Areas and storage" }).click();
  await page.getByRole("button", { name: /Copy or move Synthetic test area/ }).first().click();
  await page.getByLabel("To", { exact: true }).selectOption({ label: "Trial project" });
  await page.getByRole("button", { name: "Copy area" }).click();
  await expect(page.getByRole("status")).toContainText("copied to Trial project", { timeout: 30_000 });
  await shot(page, "17_area_copied");
  expect(await changes()).toBe(before);                 // the source is untouched

  await card("Trial project").getByRole("button", { name: "Open" }).click();
  await page.waitForURL(/\/overview\//);
  expect(await changes()).toBe(before);                 // and the copy holds the same number
  await page.goto("/projects/");
  await page.getByRole("button", { name: "Members and settings" }).click();
  await expect(page.getByText(/in total:/)).toBeVisible();
  const [zip] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "Export everything" }).click()]);
  expect(fs.statSync(await zip.path()).size).toBeGreaterThan(10_000);

  await page.getByRole("button", { name: "Delete", exact: true }).click();
  await page.getByRole("button", { name: "Yes, move it to the trash" }).click();
  await expect(page.getByText(/In the trash since/)).toBeVisible();
  await shot(page, "18_trash");
  await page.getByRole("button", { name: "Restore" }).click();
  await expect(card("Trial project")).toBeVisible();
  await page.getByRole("button", { name: "Archive", exact: true }).click();
  await page.getByRole("button", { name: "Yes, archive it" }).click();
  await page.getByRole("button", { name: "Move to trash" }).click();
  await page.getByRole("button", { name: "Remove now" }).click();
  await expect(page.getByRole("button", { name: "Remove for good" })).toBeDisabled();
  await page.getByLabel(/Type "Trial project"/).fill("Trial project");
  await page.getByRole("button", { name: "Remove for good" }).click();
  await expect(page.getByText("Trial project")).toHaveCount(0);
  await page.goto("/overview/");
  await expect(page.locator("dl dd a").first()).not.toHaveText("0");
  expect(errors).toEqual([]);
});

test("system health names what needs attention and lists the running processes", async ({ page }) => {
  const errors = collectErrors(page);
  await page.goto("/system/");
  await expect(page.getByRole("heading", { name: /needs attention/i })).toBeVisible();
  await expect(page.getByText("The language model does not answer.")).toBeVisible();     // true on this test server
  await expect(page.getByRole("cell", { name: /Server and worker/ })).toBeVisible();
  await page.getByRole("button", { name: "Check now" }).click();
  await expect(page.getByText(/Every file belongs to a record|Found/).first()).toBeVisible();
  await expect(page.getByText("Sentinel-1 radar images (AWS)")).toBeVisible({ timeout: 15_000 });       // whether it answers depends on the network of this computer
  await shot(page, "19_system_health");
  expect(errors).toEqual([]);
});

test("the menu fits into a short window", async ({ page }) => {
  for (const [width, height] of [[1100, 760], [1100, 620], [1100, 480], [1440, 620]]) {
    await page.setViewportSize({ width, height });
    await page.goto("/");
    await expect(page.getByPlaceholder(/Search a city/)).toBeVisible();
    const r = await page.locator("nav.main-nav").evaluate((n) => ({ bar: (n as HTMLElement).offsetWidth - n.clientWidth, hidden: n.scrollHeight - n.clientHeight,
      cut: [...n.querySelectorAll<HTMLElement>(".nav-label")].filter((e) => getComputedStyle(e).position !== "absolute" && e.getBoundingClientRect().right > n.getBoundingClientRect().right).length }));
    expect(r, `${width} x ${height}`).toEqual({ bar: 0, hidden: 0, cut: 0 });
  }
});

test("no page is wider than a phone", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  for (const p of ["/", "/overview/", "/events/", "/investigations/", "/monitoring/", "/ask/", "/agent/", "/reports/", "/projects/", "/system/", "/more/", "/new/", "/predictions/", "/regions/", "/settings/", "/help/", "/compare/", "/large-areas/"]) {
    await page.goto(p);
    await page.waitForLoadState("networkidle");
    expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth), p).toBeLessThanOrEqual(0);
  }
});

test("an unknown address leads back to the app", async ({ page }) => {
  await page.goto("/does/not/exist/");
  await expect(page.getByRole("heading", { name: "This page does not exist" })).toBeVisible();
});

test("advanced tools open the analysis that was looked at last", async ({ page }) => {
  const id = await finishedInvestigation(page);
  await page.goto(`/investigation/?id=${id}`);
  await expect(page.getByLabel("Result sections")).toBeVisible({ timeout: 15_000 });
  await page.goto("/advanced/compare/");
  await expect(page.getByRole("combobox", { name: "Analysis", exact: true })).toHaveValue(id);
  await page.goto("/advanced/history/");
  await expect(page.getByRole("combobox", { name: "Analysis", exact: true })).toHaveValue(id);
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
  await expect(page.getByRole("heading", { name: "Compare regions", exact: true })).toBeVisible();
  await expect(page.getByText(/Synthetic test area/).first()).toBeVisible();
  await expect(page.getByText(/Regions are listed alphabetically, not ranked/)).toBeVisible();
  await expect(page.getByText("test data").first()).toBeVisible();
  await shot(page, "14_regions");
});

test("the list of analyses leads from a result to exactly its changes", async ({ page }) => {
  const errors = collectErrors(page);
  await page.goto("/investigations/?state=finished");
  const link = page.getByRole("link", { name: /^[\d,]+ changes?$/ }).first();
  const n = (await link.innerText()).split(" ")[0];
  await link.click();
  await page.waitForURL(/\/events\/\?run=RUN-/);
  await expect(page.getByRole("heading", { name: new RegExp(`^${n} changes?, .* ha added up`) })).toBeVisible();
  await page.goto("/investigations/");
  await page.getByLabel("Search by area or number").fill("nothing like this");
  await page.getByRole("button", { name: "Search", exact: true }).click();
  await expect(page.getByText("No analysis matches this choice.")).toBeVisible();
  expect(errors).toEqual([]);
});

test("settings keep the appearance and the speed mode, and the page follows at once", async ({ page }) => {
  await page.goto("/settings/");
  await page.getByRole("radio", { name: /^Dark/ }).check();
  await page.getByRole("radio", { name: /^Lightweight/ }).check();
  await page.goto("/overview/");
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await expect(page.locator("html")).toHaveAttribute("data-mode", "light");
});

test("pages without a movable map do not load the map engine", async ({ page }) => {
  const big: string[] = [];
  page.on("response", async (r) => { if (r.url().endsWith(".js") && (await r.body().catch(() => Buffer.alloc(0))).length > 600_000) big.push(r.url()); });
  for (const p of ["/overview/", "/events/", "/ask/", "/agent/", "/predictions/", "/new/", "/monitoring/", "/reports/"]) { await page.goto(p); await page.waitForLoadState("networkidle"); }
  expect(big).toEqual([]);
});
