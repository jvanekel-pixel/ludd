/** Print a 1:1 template (with centre lines for hooping) and a thread list for the open design,
 *  a placement sheet, or positioning stickers. */

import { diagramSvg, formatMeasure, PLACEMENT_NOTE, type Placement } from "./design/placements";
import { Kind, type Design, type Hoop } from "./design/types";
import { selectHoop, selectMachine, useStore } from "./store";

const MARGIN_MM = 12;
const CROSS_EXTRA_MM = 8;

const esc = (s: string) => s.replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]!);
/** A thread colour as it goes into the page: only a plain #hex colour (a colour from a damaged or
 * hand-edited file could otherwise end the style or attribute it sits in). */
export const safeColor = (c: unknown): string =>
  typeof c === "string" && /^#(?:[0-9a-f]{3,4}|[0-9a-f]{6}|[0-9a-f]{8})$/i.test(c.trim()) ? c.trim() : "#808080";

/** One SVG path per color block, in mm. Jumps and trims lift the pen. */
export function stitchPaths(d: Design): { color: string; d: string }[] {
  const { x, y, kind } = d.records;
  return d.blocks.map((b) => {
    let path = "";
    let down = false;
    for (let i = b.start; i < b.end; i++) {
      if (kind[i] !== Kind.Stitch) {
        down = false;
        continue;
      }
      path += `${down ? "L" : "M"}${x[i].toFixed(2)} ${y[i].toFixed(2)}`;
      down = true;
    }
    return { color: safeColor(d.threads[b.thread]?.color), d: path };
  });
}

/** Stitches in each color block, for the thread list. */
export function blockStitchCounts(d: Design): number[] {
  return d.blocks.map((b) => {
    let n = 0;
    for (let i = b.start; i < b.end; i++) if (d.records.kind[i] === Kind.Stitch) n++;
    return n;
  });
}

export function templateSvg(d: Design, hoop: Hoop | null): string {
  const [x0, y0, x1, y1] = d.info.bounds_mm;
  const cx = (x0 + x1) / 2;
  const cy = (y0 + y1) / 2;
  const half = (v: number) => v / 2;
  let left = x0 - MARGIN_MM;
  let top = y0 - MARGIN_MM;
  let right = x1 + MARGIN_MM;
  let bottom = y1 + MARGIN_MM;
  if (hoop) {
    left = Math.min(left, cx - half(hoop.width_mm) - 4);
    right = Math.max(right, cx + half(hoop.width_mm) + 4);
    top = Math.min(top, cy - half(hoop.height_mm) - 4);
    bottom = Math.max(bottom, cy + half(hoop.height_mm) + 4);
  }
  const w = right - left;
  const h = bottom - top;
  const paths = stitchPaths(d)
    .map((p) => `<path d="${p.d}" stroke="${p.color}" />`)
    .join("");
  const hoopRect = hoop
    ? `<rect class="hoop" x="${cx - half(hoop.width_mm)}" y="${cy - half(hoop.height_mm)}" width="${hoop.width_mm}" height="${hoop.height_mm}" />`
    : "";
  const cross =
    `<line class="cross" x1="${x0 - CROSS_EXTRA_MM}" y1="${cy}" x2="${x1 + CROSS_EXTRA_MM}" y2="${cy}" />` +
    `<line class="cross" x1="${cx}" y1="${y0 - CROSS_EXTRA_MM}" x2="${cx}" y2="${y1 + CROSS_EXTRA_MM}" />`;
  return (
    `<svg xmlns="http://www.w3.org/2000/svg" width="${w}mm" height="${h}mm" viewBox="${left} ${top} ${w} ${h}">` +
    `<style>path{fill:none;stroke-width:.35;stroke-linecap:round;stroke-linejoin:round}` +
    `.hoop{fill:none;stroke:#888;stroke-width:.3;stroke-dasharray:2 1.5}.cross{stroke:#d33;stroke-width:.25}</style>` +
    hoopRect +
    paths +
    cross +
    `</svg>`
  );
}

function checkBars(): string {
  // 1 inch and 25 mm bars: measure them to confirm the page printed at 100%.
  return (
    `<svg xmlns="http://www.w3.org/2000/svg" width="80mm" height="12mm" viewBox="0 0 80 12">` +
    `<g stroke="#000" stroke-width=".3"><line x1="0" y1="3" x2="25.4" y2="3"/><line x1="0" y1="1" x2="0" y2="5"/><line x1="25.4" y1="1" x2="25.4" y2="5"/>` +
    `<line x1="40" y1="3" x2="65" y2="3"/><line x1="40" y1="1" x2="40" y2="5"/><line x1="65" y1="1" x2="65" y2="5"/></g>` +
    `<g font-size="3" font-family="sans-serif"><text x="0" y="10">1 inch</text><text x="40" y="10">25 mm</text></g></svg>`
  );
}

/** `fabric`: e.g. "T-shirt knit — Stabilizer: …", printed on the thread list. */
export function printHtml(d: Design, hoop: Hoop | null, machineName: string | null, fabric: string | null = null): string {
  const { info } = d;
  const inch = (mm: number) => (mm / 25.4).toFixed(2);
  const counts = blockStitchCounts(d);
  const rows = d.blocks
    .map((b, i) => {
      const t = d.threads[b.thread];
      const brand = [t.brand, t.catalog].filter(Boolean).join(" ");
      return `<tr><td>${i + 1}</td><td><span class="sw" style="background:${safeColor(t.color)}"></span></td><td>${esc(String(t.name || t.color || ""))}</td><td>${esc(brand)}</td><td class="n">${counts[i].toLocaleString()}</td><td class="tick"></td></tr>`;
    })
    .join("");
  const date = new Date().toLocaleDateString();
  return `<!doctype html><html><head><meta charset="utf-8"><title>${esc(d.name)}</title><style>
    @page { margin: 12mm; }
    body { font: 11pt system-ui, sans-serif; color: #111; margin: 0; }
    h1 { font-size: 15pt; margin: 0 0 2mm; }
    .meta { color: #555; margin: 0 0 4mm; }
    .page { page-break-after: always; }
    .page:last-child { page-break-after: auto; }
    .note { font-size: 9pt; color: #555; margin: 3mm 0; }
    table { border-collapse: collapse; width: 100%; }
    th, td { text-align: left; padding: 1.5mm 2mm; border-bottom: .2mm solid #ccc; }
    th { font-size: 9pt; color: #555; }
    .n { text-align: right; font-variant-numeric: tabular-nums; }
    .tick { width: 8mm; border: .2mm solid #999; }
    .sw { display: inline-block; width: 6mm; height: 6mm; border: .2mm solid #0003; border-radius: 1mm; vertical-align: middle;
          -webkit-print-color-adjust: exact; print-color-adjust: exact; }
    svg { display: block; }
  </style></head><body>
  <section class="page">
    <h1>${esc(d.name)} — template</h1>
    <p class="meta">${info.width_mm.toFixed(1)} × ${info.height_mm.toFixed(1)} mm (${inch(info.width_mm)} × ${inch(info.height_mm)} in)${
      hoop ? ` · ${esc(hoop.name)} hoop` : ""
    }${machineName ? ` · ${esc(machineName)}` : ""}</p>
    ${templateSvg(d, hoop)}
    <p class="note">Red lines cross at the design center: line them up with the marks on your fabric. Print at 100% (“Actual size”). Check the bars below measure correctly:</p>
    ${checkBars()}
  </section>
  <section class="page">
    <h1>${esc(d.name)} — thread list</h1>
    <p class="meta">${info.stitches.toLocaleString()} stitches · ${info.colors} colors · ${info.stops} stops · ${info.trims} trims · ${date}</p>
    <table><thead><tr><th>#</th><th></th><th>Thread</th><th>Brand / number</th><th class="n">Stitches</th><th>Done</th></tr></thead>
    <tbody>${rows}</tbody></table>
    ${fabric ? `<p class="note">${esc(fabric)}</p>` : ""}
  </section>
  </body></html>`;
}

/** Open the system print dialog for the open design. */
export function printDesign() {
  const s = useStore.getState();
  if (!s.design) return;
  const fabric = s.checks?.fabric;
  const html = printHtml(s.design, s.showHoop ? selectHoop(s) : null, selectMachine(s)?.name ?? null, fabric ? `${fabric.name}. ${fabric.advice}` : null);
  printPage(html);
}

/** A bare crosshair, for a placement sheet with no design open. */
function crosshairSvg(): string {
  return (
    `<svg xmlns="http://www.w3.org/2000/svg" width="100mm" height="100mm" viewBox="0 0 100 100">` +
    `<g stroke="#d33" fill="none" stroke-width=".25"><line class="cross" x1="0" y1="50" x2="100" y2="50"/>` +
    `<line class="cross" x1="50" y1="0" x2="50" y2="100"/><circle cx="50" cy="50" r="6"/></g></svg>`
  );
}

/** A placement sheet: where the thing's design goes (placement guides), with the 1:1 template of
 *  the open design (or a crosshair on its own), and the bars to check the print size. */
export function placementSheetHtml(p: Placement, d: Design | null, hoop: Hoop | null, machineName: string | null): string {
  const inch = (mm: number) => (mm / 25.4).toFixed(2);
  const measures = p.measures.map((m) => `<li>${esc(m.label)}: <b>${esc(formatMeasure(m))}</b></li>`).join("");
  const size = d
    ? `This design is ${d.info.width_mm.toFixed(1)} × ${d.info.height_mm.toFixed(1)} mm (${inch(d.info.width_mm)} × ${inch(d.info.height_mm)} in)` +
      `${hoop ? ` · ${esc(hoop.name)} hoop` : ""}${machineName ? ` · ${esc(machineName)}` : ""}`
    : "";
  return `<!doctype html><html><head><meta charset="utf-8"><title>${esc(p.name)} placement</title><style>
    @page { margin: 12mm; }
    body { font: 11pt system-ui, sans-serif; color: #111; margin: 0; }
    h1 { font-size: 15pt; margin: 0 0 2mm; }
    p { margin: 2mm 0; }
    .meta { color: #555; }
    .note { font-size: 9pt; color: #555; margin: 3mm 0; }
    .guide { display: flex; gap: 8mm; align-items: flex-start; }
    .guide > svg { width: 45mm; height: auto; flex: none; }
    ul { margin: 0 0 2mm; padding-left: 5mm; }
    svg { display: block; }
  </style></head><body>
    <h1>${esc(p.name)}: placement sheet</h1>
    <p>${esc(p.where)}</p>
    <div class="guide">${diagramSvg(p)}<div><ul>${measures}</ul>${p.tip ? `<p class="meta">${esc(p.tip)}</p>` : ""}<p><b>${esc(PLACEMENT_NOTE)}</b></p></div></div>
    ${size ? `<p class="meta">${size}</p>` : ""}
    ${d ? templateSvg(d, hoop) : crosshairSvg()}
    <p class="note">Mark where the middle of the design goes on your item, using the measurements above, and line the red lines up with that mark. Print at 100% (“Actual size”). Check the bars below measure correctly:</p>
    ${checkBars()}
  </body></html>`;
}

/** Print a placement sheet, with the open design at real size if there is one. */
export function printPlacement(p: Placement) {
  const s = useStore.getState();
  printPage(placementSheetHtml(p, s.design, s.showHoop ? selectHoop(s) : null, selectMachine(s)?.name ?? null));
}

// ---------------------------------------------------------------- positioning stickers

export const STICKER_SIZES = [15, 20, 25] as const;
export type StickerSize = (typeof STICKER_SIZES)[number];
/** One sheet at the biggest size: 6 across, 8 down. */
export const MAX_STICKERS = 48;
const SHEET_WIDTH_MM = 180; // across A4 and Letter paper, inside the margins
const STICKER_GAP_MM = 4;

function checkStickerCount(n: number) {
  if (n > MAX_STICKERS) throw new Error(`LUDD prints up to ${MAX_STICKERS} stickers at a time (this needs ${n}).`);
}

/** A sheet of stickers to cut out: circles `sizeMm` across, each with a cross at its middle, an
 *  arrow pointing up and its label (its number). Real size. */
export function stickersSvg(labels: string[], sizeMm: StickerSize): string {
  checkStickerCount(labels.length);
  if (!STICKER_SIZES.includes(sizeMm)) throw new Error("Stickers are 15, 20 or 25 mm across.");
  const step = sizeMm + STICKER_GAP_MM;
  const cols = Math.max(1, Math.min(labels.length, Math.floor((SHEET_WIDTH_MM + STICKER_GAP_MM) / step)));
  const rows = Math.max(1, Math.ceil(labels.length / cols));
  const w = cols * step - STICKER_GAP_MM;
  const h = rows * step - STICKER_GAP_MM;
  const r = sizeMm / 2;
  const stickers = labels
    .map((label, k) => {
      const cx = (k % cols) * step + r;
      const cy = Math.floor(k / cols) * step + r;
      return (
        `<g><circle class="sticker" cx="${cx}" cy="${cy}" r="${r}" fill="none" stroke="#000" stroke-width=".2"/>` +
        `<path class="cross" d="M${cx - r} ${cy}H${cx + r}M${cx} ${cy - r}V${cy + r}" fill="none" stroke="#d33" stroke-width=".25"/>` +
        `<path class="up" d="M${cx} ${cy - r + 0.6}l${r * 0.2} ${r * 0.34}h${-r * 0.4}z" fill="#000"/>` +
        `<text class="num" x="${cx + r * 0.45}" y="${cy + r * 0.6}" font-size="${r * 0.42}" font-family="sans-serif" text-anchor="middle">${esc(label)}</text></g>`
      );
    })
    .join("");
  return `<svg xmlns="http://www.w3.org/2000/svg" width="${w}mm" height="${h}mm" viewBox="0 0 ${w} ${h}">${stickers}</svg>`;
}

/** A hooping as layout.split_plan gives it: where the machine centers its file (design mm); for
 *  a hoop's position, its name and field too. */
export type Hooping = { center_mm?: number[]; window_mm?: number[]; name?: string };
export type PositioningPlan = { positions?: boolean; sections: Hooping[] };
export type StickerOptions = { sizeMm: StickerSize; machineName?: string | null };

/** The middle of what the machine centers: every record of the design, moves too. */
function designMiddle(d: Design): [number, number] {
  const mid = (v: number[], lo: number, hi: number) => (v.length ? (v.reduce((a, b) => Math.min(a, b)) + v.reduce((a, b) => Math.max(a, b))) / 2 : (lo + hi) / 2);
  const [x0, y0, x1, y1] = d.info.bounds_mm;
  return [mid(d.records.x, x0, x1), mid(d.records.y, y0, y1)];
}

const centerOf = (h: Hooping): [number, number] =>
  h.center_mm ? [h.center_mm[0], h.center_mm[1]] : [(h.window_mm![0] + h.window_mm![2]) / 2, (h.window_mm![1] + h.window_mm![3]) / 2];

/** "64.0 mm right": a distance along one axis, to 0.1 mm. */
function along(v: number, plus: string, minus: string): string {
  const r = Math.round(v * 10) / 10;
  return `${Math.abs(r).toFixed(1)} mm ${r < 0 ? minus : plus}`;
}

/** The design at real size with where each hooping's middle goes: a circle the sticker's size,
 *  numbered (a hoop's positions with their fields too). */
function positioningSvg(d: Design, hoopings: Hooping[], positions: boolean, sizeMm: StickerSize): string {
  const centers = hoopings.map(centerOf);
  const r = sizeMm / 2;
  const fields = positions ? hoopings.flatMap((h) => (h.window_mm ? [h.window_mm] : [])) : [];
  const [x0, y0, x1, y1] = d.info.bounds_mm;
  const left = Math.min(x0, ...centers.map((c) => c[0] - r), ...fields.map((f) => f[0])) - MARGIN_MM;
  const top = Math.min(y0, ...centers.map((c) => c[1] - r), ...fields.map((f) => f[1])) - MARGIN_MM;
  const right = Math.max(x1, ...centers.map((c) => c[0] + r), ...fields.map((f) => f[2])) + MARGIN_MM;
  const bottom = Math.max(y1, ...centers.map((c) => c[1] + r), ...fields.map((f) => f[3])) + MARGIN_MM;
  const paths = stitchPaths(d)
    .map((p) => `<path d="${p.d}" stroke="${p.color}" fill="none" stroke-width=".35" stroke-linecap="round" stroke-linejoin="round"/>`)
    .join("");
  const boxes = fields
    .map((f) => `<rect class="field" x="${f[0]}" y="${f[1]}" width="${f[2] - f[0]}" height="${f[3] - f[1]}" fill="none" stroke="#888" stroke-width=".3" stroke-dasharray="2 1.5"/>`)
    .join("");
  const marks = centers
    .map(
      ([x, y], k) =>
        `<circle class="hooping-mark" cx="${x}" cy="${y}" r="${r}" fill="none" stroke="#d33" stroke-width=".25" stroke-dasharray="1.5 1"/>` +
        `<path d="M${x - r} ${y}H${x + r}M${x} ${y - r}V${y + r}" fill="none" stroke="#d33" stroke-width=".25"/>` +
        `<text x="${x + r * 0.45}" y="${y - r * 0.4}" font-size="4" font-family="sans-serif" fill="#d33">${k + 1}</text>`,
    )
    .join("");
  const w = right - left;
  const h = bottom - top;
  return `<svg xmlns="http://www.w3.org/2000/svg" width="${w}mm" height="${h}mm" viewBox="${left} ${top} ${w} ${h}">${boxes}${paths}${marks}</svg>`;
}

/** The positioning sheets: the design at real size with every hooping's middle marked and
 *  numbered (`plan` null: the design as one hooping), each one's distance from the first, the
 *  stickers, and the bars to check the print size. */
export function positioningHtml(d: Design, hoop: Hoop | null, plan: PositioningPlan | null, opts: StickerOptions): string {
  const hoopings: Hooping[] = plan ? plan.sections : [{ center_mm: designMiddle(d) }];
  checkStickerCount(hoopings.length);
  const positions = !!plan?.positions;
  const [fx, fy] = centerOf(hoopings[0]);
  const where = hoopings.map((h, k) => {
    const [x, y] = centerOf(h);
    const distance = k ? `Hooping ${k + 1}: ${along(x - fx, "right", "left")}, ${along(y - fy, "down", "up")}` : "Hooping 1: measure the others from the middle of its circle";
    return `<li>${distance}${positions && h.name ? ` (attach the hoop at ${esc(h.name)})` : ""}</li>`;
  });
  const how = positions
    ? "This hoop is moved between positions without re-hooping, so hoop the fabric once: when the hoop is at a position, the needle should sit on that number's cross. Take each sticker off before its part sews."
    : hoopings.length > 1
      ? "For each hooping, stick its sticker where its numbered circle is, hoop so the needle sits on its cross, and take the sticker off before you sew. Where a file sews pink alignment crosses, line them up as usual."
      : "Stick the sticker where the circle is on your fabric, hoop so the needle sits on its cross with the design centered, and take the sticker off before you sew.";
  const meta = [hoop ? `${esc(hoop.name)} hoop` : "", opts.machineName ? esc(opts.machineName) : "", `stickers ${opts.sizeMm} mm across`].filter(Boolean).join(" · ");
  const bars = `<p class="note">Print at 100% (“Actual size”). Check the bars below measure correctly:</p>${checkBars()}`;
  const labels = hoopings.map((_, k) => String(k + 1));
  return `<!doctype html><html><head><meta charset="utf-8"><title>${esc(d.name)} positioning</title><style>
    @page { margin: 12mm; }
    body { font: 11pt system-ui, sans-serif; color: #111; margin: 0; }
    h1 { font-size: 15pt; margin: 0 0 2mm; }
    .meta { color: #555; margin: 0 0 4mm; }
    .note { font-size: 9pt; color: #555; margin: 3mm 0; }
    ul { margin: 3mm 0; padding-left: 5mm; }
    .sheet { page-break-before: always; }
    svg { display: block; -webkit-print-color-adjust: exact; print-color-adjust: exact; }
  </style></head><body>
  <section>
    <h1>${esc(d.name)} — where ${hoopings.length > 1 ? "each hooping" : "it"} goes</h1>
    <p class="meta">${meta}</p>
    ${positioningSvg(d, hoopings, positions, opts.sizeMm)}
    <ul>${where.join("")}</ul>
    <p>${how}</p>
    ${bars}
  </section>
  <section class="sheet">
    <h1>Stickers</h1>
    ${stickersSvg(labels, opts.sizeMm)}
    <p class="note">Cut out each circle. The arrow points up: toward the top of the design.</p>
    ${bars}
  </section>
  </body></html>`;
}

/** Print positioning sheets and stickers (positioningHtml). */
export function printPositioning(d: Design, hoop: Hoop | null, plan: PositioningPlan | null, opts: StickerOptions) {
  printPage(positioningHtml(d, hoop, plan, opts));
}

/** Open the system print dialog for a page of HTML. */
function printPage(html: string) {
  const frame = document.createElement("iframe");
  frame.setAttribute("aria-hidden", "true");
  frame.style.cssText = "position:fixed;right:0;bottom:0;width:0;height:0;border:0;visibility:hidden";
  frame.srcdoc = html;
  frame.onload = () => {
    frame.contentWindow?.focus();
    frame.contentWindow?.print();
    // Give the print dialog time to take its snapshot before removing the frame.
    setTimeout(() => frame.remove(), 60_000);
  };
  document.body.appendChild(frame);
}
