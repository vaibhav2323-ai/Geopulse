import { ComponentType, Suspense } from "react";
import { createRoot } from "react-dom/client";
import Shell from "@/components/Shell";
import { ahead, start } from "./api";
import { go, usePathname } from "./nav";
import { packedBytes } from "./store";

const pages = import.meta.glob<{ default: ComponentType }>("../src/app/**/page.tsx", { eager: true });
function App() {
  const path = usePathname(), P = (pages[`../src/app${path}page.tsx`] || pages["../src/app/page.tsx"]).default;
  return <Shell><Suspense fallback={null}><P key={path} /></Suspense></Shell>;
}

let hide = 0;
function note(text: string) {
  document.getElementById("note")?.remove();
  const n = Object.assign(document.createElement("div"), { id: "note", role: "status", textContent: text });
  document.body.append(n); clearTimeout(hide); hide = window.setTimeout(() => n.remove(), 4500);
}
function sheet(url: string) {
  const s = Object.assign(document.createElement("div"), { id: "sheet" }), b = Object.assign(document.createElement("button"), { textContent: "‹ Back to GeoPulse" }), f = Object.assign(document.createElement("iframe"), { src: url, title: "Report" });
  b.onclick = () => s.remove(); s.append(b, f); document.body.append(s);
}
document.addEventListener("click", (e) => {
  const a = (e.target as Element).closest?.("a"), h = a?.getAttribute("href");
  if (!h || e.defaultPrevented) return;
  if (h.startsWith("saved-copy:")) { e.preventDefault(); note("This file is not in the saved copy. The running server creates it."); }
  else if (/\/data\/files\/.*\.html$/.test(h)) { e.preventDefault(); sheet(h); }
  else if (h.startsWith("/")) { e.preventDefault(); go(h); }
});
let warned = false;      // stays until the page is loaded again
window.addEventListener("saved-data-failed", () => {
  if (warned) return;
  warned = true;
  const bar = document.getElementById("bar")!, b = Object.assign(document.createElement("button"), { textContent: "Load again" });
  b.onclick = () => location.reload(); bar.replaceChildren("Some map data did not load.", b); bar.classList.add("failed");
});
const online = window.fetch.bind(window);
window.fetch = async (r, o) => { const b = typeof r === "string" ? packedBytes(r) : undefined; return b ? new Response(b) : online(r, o); };      // pictures from a pack
window.history.replaceState = () => undefined;      // the page address belongs to the page that shows this copy
try { if (!localStorage.getItem("geopulse.view")) localStorage.setItem("geopulse.view", JSON.stringify({ lon: 73.066, lat: 19.0, zoom: 11.1 })); } catch { /* storage is off */ }
start().then(() => createRoot(document.getElementById("root")!).render(<App />)).then(ahead).catch(() => { document.getElementById("wait")!.textContent = "The saved data could not be loaded. Check the connection and open the page again."; });
