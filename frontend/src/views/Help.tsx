"use client";
import Link from "@/components/Link";
import { useMemo, useState } from "react";
import { DIFFERENCE_STOPS, INTENSITY_STOPS, RampLegend } from "@/components/Legends";
import { PageHeader, Section } from "@/components/ui";
import { HELP } from "@/lib/help";
import { NAV } from "@/lib/nav";

const TOC = [
  ["start", "Getting started"],
  ["functions", "Which page for what"],
  ["workflow", "What happens in an analysis"],
  ["reading", "Reading the results"],
  ["maps", "Maps and colours"],
  ["events", "Changes and detections"],
  ["limits", "Limitations"],
  ["slow", "On a slow computer"],
  ["modes", "Advanced tools"],
  ["errors", "When something goes wrong"],
  ["glossary", "Glossary"],
];

export default function Help() {
  const [q, setQ] = useState("");
  const terms = useMemo(() => Object.entries(HELP).filter(([, e]) => !q || (e.term + e.short + (e.long || "")).toLowerCase().includes(q.toLowerCase())).sort((a, b) => a[1].term.localeCompare(b[1].term)), [q]);
  return (
    <div className="grid grid-cols-1 gap-6 lg:grid-cols-[200px_1fr]">
      <nav aria-label="Help contents" className="lg:sticky lg:top-5 lg:self-start">
        <div className="kicker mb-2">Contents</div>
        <ul className="space-y-1 text-[13px]">{TOC.map(([id, l]) => <li key={id}><a href={`#${id}`}>{l}</a></li>)}</ul>
      </nav>
      <div className="max-w-3xl space-y-4">
        <PageHeader title="Help" description="How to use GeoPulse, and how to read what it shows." />
        <Section id="start" title="Getting started">
          <ol className="list-decimal space-y-1.5 pl-5 text-[14px]">
            <li>Open the <Link href="/">Map</Link>, search for a place and press <strong>Scan the whole area</strong>. GeoPulse chooses the images and methods by itself.</li>
            <li>When the scan has finished, <Link href="/overview/">Overview</Link> shows what changed and what to look at first.</li>
            <li>Open a change. Its page says what was seen, where and when, how reliable it is, and shows the pictures from before and after.</li>
            <li>Decide: <strong>It is real</strong>, <strong>Not real</strong> or <strong>Not sure</strong>. Until a person has decided, a change is only a possible one.</li>
            <li>To choose the images, the period and the method yourself, use <Link href="/new/">New analysis</Link>.</li>
          </ol>
        </Section>
        <Section id="functions" title="Which page for what">
          <dl className="grid gap-x-5 gap-y-2 text-[14px] sm:grid-cols-[150px_1fr]">{NAV.flatMap((g) => g.items).filter((i) => !i.admin && i.href !== "/more/").map((i) => <div key={i.href} className="contents"><dt><Link href={i.href} prefetch={false} className="font-medium">{i.label}</Link></dt><dd className="text-ink-2">{i.hint}.</dd></div>)}</dl>
          <p className="mt-3 text-[13.5px] text-ink-2">Ask and Investigate also work when no language model is running. They then answer from counted records and say so.</p>
        </Section>
        <Section id="workflow" title="What happens in an analysis">
          <ol className="list-decimal space-y-1.5 pl-5 text-[14px]">
            <li><strong>Catalogue search.</strong> Every acquisition intersecting the area in the period, below the scene cloud limit, is listed. Duplicates (the same acquisition published twice) are removed.</li>
            <li><strong>Sampling.</strong> The least cloudy image per quarter (default) is kept, up to the maximum count.</li>
            <li><strong>Loading.</strong> Only the pixels of your area are read from cloud-optimised files. Reflectance is scaled (Sentinel-2 baseline ≥ 04.00 offset corrected), clouds/shadows are masked per pixel, all images are put on one UTM grid.</li>
            <li><strong>Indices.</strong> NDVI, NDWI, MNDWI and NDBI are computed where the sensor has the bands.</li>
            <li><strong>Comparison.</strong> Pairs of images (consecutive by default) are differenced. Pixels with |Δ| ≥ threshold are change; connected patches of at least 6 pixels become detections.</li>
            <li><strong>Changes.</strong> Detections are joined to a change that is already stored when the link confidence from overlap, distance, time, size and signal is high enough, or create new ones. Every such decision is logged.</li>
            <li><strong>Outputs.</strong> Maps, statistics, report and files are saved on the server.</li>
          </ol>
        </Section>
        <Section id="reading" title="Reading the results">
          <div className="space-y-2 text-[14px]">
            <p><strong>What the numbers say</strong> holds sentences built only from computed numbers (median change, changed share, the sector with most change, the biggest period, the largest patches).</p>
            <p><strong>Compared area</strong> is the part of the area that was clear on both dates. A result with 40 % compared area describes only that 40 %.</p>
            <p><strong>Decrease / increase area</strong> are pixel counts × cell area. At 10 m one pixel is 0.01 ha. Patches of a few pixels are uncertain.</p>
            <p><strong>Median index</strong>: half the clear pixels are above, half below. A small median change can hide strong local change, so always look at the map.</p>
            <p><strong>Evidence score</strong>: a 0–1 heuristic. It is <em>not</em> a probability and not an accuracy.</p>
            <p><strong>Data quality</strong>: good (≥ 80 % comparable, no failed reads), limited (50–80 %), poor (&lt; 50 %).</p>
          </div>
        </Section>
        <Section id="maps" title="Maps and colours">
          <div className="space-y-3 text-[14px]">
            <p><strong>Natural colour</strong> shows red/green/blue bands, stretched per date for visibility (colours are comparable in pattern, not in absolute brightness). <strong>False colour</strong> shows near-infrared as red: vegetation looks red. It is not a photograph.</p>
            <p><strong>Change classes</strong>: decrease, increase, optional moderate, not comparable (grey). No-change pixels are transparent. A colour-blind-safe scheme (orange/blue) can be chosen in Advanced settings.</p>
            <RampLegend stops={DIFFERENCE_STOPS} left="−0.5" middle="0" right="+0.5" title="Difference map: Δ index (later − earlier)" note="Grey = not comparable." />
            <RampLegend stops={INTENSITY_STOPS} left="0" right="≥ 0.5" title="Change strength (Advanced): |Δ| regardless of direction" />
            <p><strong>Index maps</strong> use a fixed scale per index on every date (NDVI −0.1 to 0.8; NDWI/MNDWI −0.6 to 0.4; NDBI −0.4 to 0.3), so the same colour means the same value.</p>
            <p><strong>Reference imagery</strong> basemap is a third-party mosaic of unknown date for orientation only. It is never used in the analysis.</p>
            <p><strong>Misleading patterns</strong>: seasonal crops and monsoon greening, haze or thin cloud missed by the mask, shadows, sensor differences (Landsat 7 stripes, mixing Landsat generations), and slight misregistration along sharp edges.</p>
          </div>
        </Section>
        <Section id="events" title="Changes and detections">
          <div className="space-y-2 text-[14px]">
            <p>A <strong>detection</strong> is one changed patch between one pair of images. A <strong>change</strong> is the lasting record that joins detections of the same kind in the same place. A building site seen in 2023 that grew in 2024 is one change with two detections.</p>
            <p><strong>Lifecycle</strong>: candidate → analyzing → verified → monitoring → escalated → resolved. <strong>Review</strong>: pending, confirmed, rejected, needs more evidence. Two changes can be joined, and detections can be split off into a new one. All actions are kept in the history.</p>
            <p><strong>Onset window</strong>: satellites bound when a change happened (between the earlier and later image), they do not date it exactly.</p>
          </div>
        </Section>
        <Section id="limits" title="Limitations">
          <ul className="list-disc space-y-1 pl-5 text-[14px]">
            <li>GeoPulse works in every country, but its accuracy was measured only on 15 test areas with building outlines drawn by people. It is not known for other places and other kinds of change.</li>
            <li>In that test about 3 of 10 pixels flagged by the neural network were labelled as new buildings, and it found about 3 of 10 labelled pixels. The index method alone is far less exact for buildings.</li>
            <li>One pixel is 10 m. Single small houses and narrow roads cannot be seen reliably.</li>
            <li>A satellite shows that something changed, not why. Possible explanations are marked as such.</li>
            <li>AI sentences are checked against the evidence for numbers, dates and sources. A sentence can still be wrong in its wording, so read the evidence for important decisions.</li>
            <li>Forecasts assume that the coming years are similar to the recent past. New projects, laws or disasters are not known to them.</li>
            <li>Clouds can hide a place for months. Radar images are missing for some places and periods.</li>
            <li>For each pair of images only the 40 largest patches of each signal become changes. The change maps and the area numbers contain all pixels.</li>
            <li>Very large areas are analysed on a coarser grid or in parts; the cell size is always reported.</li>
          </ul>
        </Section>
        <Section id="slow" title="On a slow computer">
          <p className="text-[14px]">GeoPulse chooses the lightweight mode by itself on a computer with two cores or 4 GB of memory. You can also choose it in <Link href="/settings/">Settings</Link>. It loads smaller map pictures, leaves out animation and asks the server less often. The analyses run on the server, so their results are the same in every mode. Most pages need no movable map; Overview, Changes and Ask are the lightest.</p>
        </Section>
        <Section id="modes" title="Advanced tools">
          <p className="text-[14px]">For specialists, <Link href="/advanced/">Advanced tools</Link> has every control: choosing single images, comparing any two dates, change history, statistics for parts of an area, reading single pixels, joining and splitting changes, land cover and mapped roads, radar search, and all files. They work on the same analyses as the normal pages.</p>
        </Section>
        <Section id="errors" title="When something goes wrong">
          <table className="data"><thead><tr><th>Message</th><th>What to do</th></tr></thead><tbody>
            <tr><td>No server</td><td>Check your internet connection, then ask the administrator whether the server is running.</td></tr>
            <tr><td>The language model is not running</td><td>Everything else still works, and Ask answers from counted records. The administrator sees the state of the model under System health.</td></tr>
            <tr><td>No images found</td><td>Widen the period, raise the cloud limit, check the area.</td></tr>
            <tr><td>Not enough images / too cloudy</td><td>Raise the cloud limit, lower minimum clear fraction, choose dry-season months.</td></tr>
            <tr><td>Data source refused access</td><td>Copernicus pixel reads need free S3 keys on the server, in <code>.env</code>.</td></tr>
            <tr><td>Satellite service unreachable</td><td>The server cannot reach the archive. Try again later.</td></tr>
            <tr><td>Interrupted</td><td>The server restarted too often during the run. Start it again.</td></tr>
          </tbody></table>
        </Section>
        <Section id="glossary" title="Glossary" actions={<input className="input !w-56" placeholder="Filter terms…" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Filter glossary" />}>
          <dl className="divide-y divide-line">
            {terms.map(([k, e]) => (
              <div key={k} className="py-2.5">
                <dt className="font-semibold">{e.term}</dt>
                <dd className="mt-0.5 text-[13.5px] text-ink-2">
                  {e.short} {e.long}
                  {e.formula && <div className="mt-1 font-mono text-[12px] text-ink">{e.formula}</div>}
                  {e.unit && <div className="caption">Unit: {e.unit}</div>}
                  {e.notProof && <div className="caption">Does not prove: {e.notProof}</div>}
                  {e.source && <div className="caption font-mono">{e.source}</div>}
                </dd>
              </div>
            ))}
          </dl>
        </Section>
      </div>
    </div>
  );
}
