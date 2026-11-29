import { describe, expect, it } from "vitest";
import { Kind, type Design, type Hoop } from "./design/types";
import { blockStitchCounts, MAX_STICKERS, positioningHtml, printHtml, stickersSvg, stitchPaths, templateSvg } from "./print";

const S = Kind.Stitch;
const J = Kind.Jump;
const C = Kind.ColorChange;

const design: Design = {
  path: "x.pes",
  name: "A <b>&",
  format: "pes",
  info: { stitches: 5, jumps: 1, trims: 0, stops: 0, color_changes: 1, colors: 2, width_mm: 30, height_mm: 10, bounds_mm: [0, 0, 30, 10] },
  threads: [
    { color: "#ff0000", name: "Red", catalog: "1", brand: "Madeira" },
    { color: "#0000ff", name: "Blue", catalog: "", brand: "" },
  ],
  blocks: [
    { thread: 0, start: 0, end: 5 },
    { thread: 1, start: 6, end: 8 },
  ],
  records: {
    x: [0, 10, 10, 20, 30, 30, 0, 10],
    y: [0, 0, 0, 0, 0, 0, 10, 10],
    kind: [S, S, J, S, S, C, S, S],
  },
};

describe("print", () => {
  it("draws stitches as paths, lifting the pen at jumps", () => {
    expect(stitchPaths(design)).toEqual([
      { color: "#ff0000", d: "M0.00 0.00L10.00 0.00M20.00 0.00L30.00 0.00" },
      { color: "#0000ff", d: "M0.00 10.00L10.00 10.00" },
    ]);
    expect(blockStitchCounts(design)).toEqual([4, 2]);
  });

  it("sizes the template in real millimetres, including the hoop", () => {
    const svg = templateSvg(design, { id: "h", name: "4x4", width_mm: 100, height_mm: 100 });
    expect(svg).toMatch(/width="108mm" height="108mm"/);
    expect(svg).toContain('class="hoop"');
    expect(templateSvg(design, null)).toMatch(/width="54mm" height="34mm"/);
  });

  it("escapes names and lists every color", () => {
    const html = printHtml(design, null, "Brother PE550D");
    expect(html).toContain("A &lt;b&gt;&amp;");
    expect(html).not.toContain("<b>&");
    expect(html).toContain("Madeira 1");
    expect((html.match(/<tr><td>/g) ?? []).length).toBe(2);
  });
});

describe("positioning stickers (P8-C2)", () => {
  const hoop: Hoop = { id: "h", name: "4x4", width_mm: 100, height_mm: 100 };
  const sheetOf = (html: string) => html.slice(html.indexOf('class="sheet"'));
  const count = (s: string, what: RegExp) => (s.match(what) ?? []).length;

  it("stickers are the size asked, in millimeters", () => {
    for (const size of [15, 20, 25] as const) {
      const svg = stickersSvg(["1", "2", "3"], size);
      // The drawing's units are millimeters: its size and its view box are the same numbers.
      const [, w, h, vw, vh] = /width="([\d.]+)mm" height="([\d.]+)mm" viewBox="0 0 ([\d.]+) ([\d.]+)"/.exec(svg)!;
      expect([w, h]).toEqual([vw, vh]);
      expect(Number(w)).toBeLessThanOrEqual(180); // fits across A4 and Letter paper
      const circles = [...svg.matchAll(/<circle class="sticker" cx="([\d.]+)" cy="([\d.]+)" r="([\d.]+)"/g)];
      expect(circles.map((c) => Number(c[3]))).toEqual([size / 2, size / 2, size / 2]);
      // Each with a cross through its middle, an arrow for "up" and its number.
      for (const [, cx, cy] of circles) {
        expect(svg).toContain(`<path class="cross" d="M${Number(cx) - size / 2} ${cy}H${Number(cx) + size / 2}M${cx} ${Number(cy) - size / 2}V${Number(cy) + size / 2}"`);
      }
      expect(count(svg, /<path class="up"/g)).toBe(3);
      expect([...svg.matchAll(/<text class="num"[^>]*>([^<]*)<\/text>/g)].map((m) => m[1])).toEqual(["1", "2", "3"]);
    }
    expect(() => stickersSvg(["1"], 30 as never)).toThrow("15, 20 or 25 mm");
    const most = Array.from({ length: MAX_STICKERS }, (_, k) => String(k + 1));
    expect(count(stickersSvg(most, 25), /class="sticker"/g)).toBe(MAX_STICKERS);
    expect(() => stickersSvg([...most, "x"], 15)).toThrow(`up to ${MAX_STICKERS} stickers`);
  });

  it("each hooping's distance from the first is listed", () => {
    const plan = { sections: [{ center_mm: [0, 0] }, { center_mm: [64, 0] }, { center_mm: [-0.04, -36] }, { center_mm: [-12.34, 40.06] }] };
    const html = positioningHtml(design, hoop, plan, { sizeMm: 20 });
    expect(html).toContain("Hooping 2: 64.0 mm right, 0.0 mm down");
    expect(html).toContain("Hooping 3: 0.0 mm right, 36.0 mm up");
    expect(html).toContain("Hooping 4: 12.3 mm left, 40.1 mm down");
    // Every hooping's middle is marked and numbered on the real-size template, and has a sticker.
    const marks = [...html.matchAll(/<circle class="hooping-mark" cx="([-\d.]+)" cy="([-\d.]+)" r="10"/g)].map((m) => [Number(m[1]), Number(m[2])]);
    expect(marks).toEqual([[0, 0], [64, 0], [-0.04, -36], [-12.34, 40.06]]);
    expect(count(sheetOf(html), /class="sticker"/g)).toBe(4);
    // "This design": one sticker, for the middle of what the machine centers (every record).
    const one = positioningHtml(design, hoop, null, { sizeMm: 15 });
    expect(one).toMatch(/<circle class="hooping-mark" cx="15" cy="5" r="7.5"/);
    expect(count(sheetOf(one), /class="sticker"/g)).toBe(1);
    expect(one).not.toContain("Hooping 2");
    // A hoop's positions are named: which one to attach it at.
    const positions = positioningHtml(design, hoop, {
      positions: true,
      sections: [{ name: "Top", center_mm: [0, -36], window_mm: [-50, -86, 50, 14] }, { name: "Bottom", center_mm: [0, 36], window_mm: [-50, -14, 50, 86] }],
    }, { sizeMm: 20 });
    expect(positions).toContain("Hooping 2: 0.0 mm right, 72.0 mm down");
    expect(positions).toContain("attach the hoop at Bottom");
    expect(count(positions, /<rect class="field"/g)).toBe(2);
  });

  it("the check bars are on the sheet", () => {
    const html = positioningHtml(design, hoop, null, { sizeMm: 20 });
    const sheet = sheetOf(html);
    expect(sheet).toContain("1 inch");
    expect(sheet).toContain("25 mm");
    expect(sheet).toContain('x2="25.4"');
    expect(sheet.indexOf("1 inch")).toBeGreaterThan(sheet.indexOf('class="sticker"'));
    expect(html).toContain("100%");
  });

  it("labels and colors are made safe", () => {
    const labels = stickersSvg(['<img src=x onerror="a()">', "A&B"], 20);
    expect(labels).not.toContain("<img");
    expect(labels).toContain("&lt;img src=x onerror=&quot;a()&quot;&gt;");
    expect(labels).toContain("A&amp;B");
    const bad: Design = { ...design, name: "<script>1</script>", threads: [{ ...design.threads[0], color: 'red" onload="x' }, design.threads[1]] };
    const html = positioningHtml(bad, { ...hoop, name: "<b>hoop" }, {
      positions: true, sections: [{ name: "<i>Top", center_mm: [0, 0] }, { name: "x</title>", center_mm: [0, 36] }],
    }, { sizeMm: 20, machineName: "<u>m" });
    for (const raw of ["<script>", "<b>hoop", "<i>Top", "x</title>", "<u>m", 'onload="x']) expect(html).not.toContain(raw);
    expect(html).toContain("&lt;script&gt;");
    expect(html).toContain("&lt;i&gt;Top");
    expect(html).toContain('stroke="#808080"');
    const many = { sections: Array.from({ length: MAX_STICKERS + 1 }, () => ({ center_mm: [0, 0] })) };
    // Too many are refused before the template is drawn.
    const untouched = { ...design, get blocks(): Design["blocks"] { throw new Error("drew the template first"); } };
    expect(() => positioningHtml(untouched, hoop, many, { sizeMm: 20 })).toThrow(`up to ${MAX_STICKERS} stickers`);
  });
});

describe("QA C22: the installed app lets the print page use its styles", () => {
  it("keeps Tauri from adding a style nonce, which would switch off 'unsafe-inline'", async () => {
    const { readFileSync } = await import("node:fs");
    const conf = JSON.parse(readFileSync(new URL("../src-tauri/tauri.conf.json", import.meta.url), "utf8"));
    expect(conf.app.security.csp).toContain("style-src 'self' 'unsafe-inline'");
    expect(conf.app.security.dangerousDisableAssetCspModification).toContain("style-src");
  });
});
