// Measures how fast the pages are for a visitor, on a slowed-down computer and network. Needs a running server with data:
//   python tests/eval/world.py --data /tmp/gp && uvicorn … && node tests/perf/measure.mjs --url http://127.0.0.1:8770 --out before.json
// Options: --cpu 4 (times slower), --net slow|none, --shots DIR (also takes pictures), --pages /overview/,/events/ , --size 1366x768 , --init JSON (localStorage)
import { chromium } from "@playwright/test";
import fs from "node:fs";

const arg = (k, d) => { const i = process.argv.indexOf(`--${k}`); return i < 0 ? d : process.argv[i + 1]; };
const url = arg("url", "http://127.0.0.1:8765"), cpu = +arg("cpu", "4"), net = arg("net", "slow"), shots = arg("shots", ""), out = arg("out", "");
const [width, height] = arg("size", "1366x768").split("x").map(Number);
const pages = arg("pages", "/overview/,/,/events/,/ask/,/investigations/,/monitoring/,/reports/,/agent/,/predictions/").split(",");
const init = arg("init", ""), theme = arg("theme", "light"), wait = +arg("wait", "0");
const browser = await chromium.launch({ executablePath: process.env.CHROME_PATH || "/usr/bin/google-chrome", args: ["--no-sandbox", "--enable-precise-memory-info", ...(process.env.GL ? [`--use-gl=${process.env.GL}`] : [])] });
const rows = [];
if (shots) fs.mkdirSync(shots, { recursive: true });
for (const p of pages) {
  const ctx = await browser.newContext({ viewport: { width, height }, colorScheme: theme });      // a new visitor every time: nothing is cached
  if (init) await ctx.addInitScript((s) => { for (const [k, v] of Object.entries(JSON.parse(s))) localStorage.setItem(k, v); }, init);
  const page = await ctx.newPage(), cdp = await ctx.newCDPSession(page);
  await cdp.send("Network.enable");
  if (net === "slow") await cdp.send("Network.emulateNetworkConditions", { offline: false, latency: 150, downloadThroughput: (1.6 * 1024 * 1024) / 8, uploadThroughput: (750 * 1024) / 8 });
  if (cpu > 1) await cdp.send("Emulation.setCPUThrottlingRate", { rate: cpu });
  let js = 0, all = 0, n = 0, api = 0;
  const kind = new Map();
  cdp.on("Network.responseReceived", (e) => kind.set(e.requestId, e));
  cdp.on("Network.loadingFinished", (e) => { const r = kind.get(e.requestId); if (!r || !r.response.url.startsWith(url)) return; n++; all += e.encodedDataLength; if (r.type === "Script" || /worker\.mjs/.test(r.response.url)) js += e.encodedDataLength; if (r.response.url.includes("/api/")) api++; });
  await page.addInitScript(() => {
    window.__m = { lcp: 0, tbt: 0, cls: 0 };
    new PerformanceObserver((l) => l.getEntries().forEach((e) => (window.__m.lcp = e.startTime))).observe({ type: "largest-contentful-paint", buffered: true });
    new PerformanceObserver((l) => l.getEntries().forEach((e) => (window.__m.tbt += Math.max(0, e.duration - 50)))).observe({ type: "longtask", buffered: true });
    new PerformanceObserver((l) => l.getEntries().forEach((e) => { if (!e.hadRecentInput) window.__m.cls += e.value; })).observe({ type: "layout-shift", buffered: true });
  });
  const t0 = Date.now();
  await page.goto(url + p, { waitUntil: "commit" });
  await page.locator("main h1, main input[type=search], main [role=combobox], main input").first().waitFor({ timeout: 90000 }).catch(() => undefined);
  const shown = Date.now() - t0;
  // ready: no request to this server for 1.2 s
  let last = n, quiet = Date.now();
  while (Date.now() - quiet < 1200 && Date.now() - t0 < 60000) { await new Promise((r) => setTimeout(r, 100)); if (n !== last) { last = n; quiet = Date.now(); } }
  const ready = quiet - t0;
  const m = await page.evaluate(() => ({ ...window.__m, fcp: performance.getEntriesByName("first-contentful-paint")[0]?.startTime || 0, heap: performance.memory?.usedJSHeapSize || 0, nodes: document.querySelectorAll("*").length }));
  const row = { page: p, first_paint_ms: Math.round(m.fcp), content_ms: shown, lcp_ms: Math.round(m.lcp), ready_ms: ready, blocked_ms: Math.round(m.tbt), shift: +m.cls.toFixed(3), js_kb: Math.round(js / 1024), total_kb: Math.round(all / 1024), requests: n, api_requests: api, heap_mb: +(m.heap / 1048576).toFixed(1), nodes: m.nodes };
  rows.push(row);
  if (wait) await page.waitForTimeout(wait);
  if (shots) await page.screenshot({ path: `${shots}/${(p.replace(/[/?=&]+/g, "_").replace(/^_|_$/g, "") || "map")}.png`, fullPage: false });
  await ctx.close();
}
await browser.close();
console.table(rows);
if (out) fs.writeFileSync(out, JSON.stringify({ url, cpu, net, viewport: `${width}x${height}`, when: new Date().toISOString(), rows }, null, 1));
