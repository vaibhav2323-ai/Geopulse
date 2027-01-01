// Loading speed of the pages in a real browser on a limited connection.  node page_load.cjs NAME=URL NAME=URL ... [--runs 3] [--mbps 1.6] [--rtt 150] [--cpu 4] [--pages map,changes]
// Every run opens the page with an empty cache; the versions take turns. Prints medians as JSON. The map background of OpenFreeMap is blocked for all versions.
const { chromium } = require("playwright");
const arg = (n, d) => { const i = process.argv.indexOf("--" + n); return i > 0 ? Number(process.argv[i + 1]) : d; };
const sites = process.argv.slice(2).filter((a) => /^[\w.]+=http/.test(a)).map((a) => [a.slice(0, a.indexOf("=")), a.slice(a.indexOf("=") + 1)]);
const runs = arg("runs", 3), mbps = arg("mbps", 1.6), rtt = arg("rtt", 150), cpu = arg("cpu", 4);
const median = (a) => a.slice().sort((x, y) => x - y)[Math.floor(a.length / 2)];
(async () => {
  const browser = await chromium.launch({ args: ["--enable-unsafe-swiftshader"] });
  const ev = (await (await fetch(sites[0][1] + "/api/events?limit=1")).json());
  const id = (ev.events || ev.items || [])[0]?.event_id;
  const pages = { overview: "/overview/", changes: "/events/", change: `/event/?id=${id}`, map: "/", analyses: "/investigations/", projects: "/projects/" };
  const only = process.argv.includes("--pages") ? process.argv[process.argv.indexOf("--pages") + 1].split(",") : Object.keys(pages);
  const out = {};
  for (let r = 0; r < runs; r++) for (const [page, path] of Object.entries(pages).filter(([k]) => only.includes(k))) for (const [name, url] of r % 2 ? sites.slice().reverse() : sites) {
    const ctx = await browser.newContext({ viewport: { width: 1366, height: 768 } }), p = await ctx.newPage();
    await p.route((u) => u.origin !== url, (x) => x.abort());
    const c = await ctx.newCDPSession(p);
    await c.send("Network.enable"); await c.send("Network.setCacheDisabled", { cacheDisabled: false });
    await c.send("Network.emulateNetworkConditions", { offline: false, latency: rtt, downloadThroughput: mbps * 125000, uploadThroughput: mbps * 125000 });
    await c.send("Emulation.setCPUThrottlingRate", { rate: cpu });
    let bytes = 0, n = 0; c.on("Network.loadingFinished", (e) => { bytes += e.encodedDataLength; n++; });
    await p.addInitScript(() => {
      window.__m = { lcp: 0, cls: 0, block: 0 };
      new PerformanceObserver((l) => l.getEntries().forEach((e) => { window.__m.lcp = e.startTime; })).observe({ type: "largest-contentful-paint", buffered: true });
      new PerformanceObserver((l) => l.getEntries().forEach((e) => { if (!e.hadRecentInput) window.__m.cls += e.value; })).observe({ type: "layout-shift", buffered: true });
      new PerformanceObserver((l) => l.getEntries().forEach((e) => { window.__m.block += Math.max(0, e.duration - 50); })).observe({ type: "longtask", buffered: true });
    });
    await p.goto(url + path, { waitUntil: "load", timeout: 60000 });
    await p.waitForLoadState("networkidle", { timeout: 60000 }).catch(() => {});
    const m = await p.evaluate(() => {
      const res = performance.getEntriesByType("resource").filter((e) => e.name.includes("/api/"));
      return { first: performance.getEntriesByName("first-contentful-paint")[0]?.startTime || 0, largest: window.__m.lcp, shift: window.__m.cls, blocked: window.__m.block, last_data: Math.max(0, ...res.map((e) => e.responseEnd)) };
    });
    (((out[page] ||= {})[name]) ||= []).push({ ...m, kb: bytes / 1024, requests: n });
    await ctx.close();
  }
  await browser.close();
  const res = {};
  for (const [page, v] of Object.entries(out)) for (const [name, list] of Object.entries(v)) (res[page] ||= {})[name] = Object.fromEntries(Object.keys(list[0]).map((k) => [k, +median(list.map((x) => x[k])).toFixed(k === "shift" ? 3 : 0)]));
  console.log(JSON.stringify({ runs, mbps, rtt, cpu, pages: res }, null, 1));
})();
