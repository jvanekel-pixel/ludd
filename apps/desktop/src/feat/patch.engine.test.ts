/**
 * Patches and applique sets with the real engine (P8-B1, P8-B5): the Make a patch window's numbers
 * are the engine's; a patch under a star sews with two stops, its edge last, and saves its cut
 * file; a patch round a chosen shape follows the shape as shown; and three shapes made one applique
 * set stop the machine twice, not six times, on screen and in the saved PES and JEF.
 */
import path from "node:path";
import { afterAll, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("@tauri-apps/plugin-dialog", () => ({ save: async () => null, open: async () => null, message: async () => "Cancel" }));
vi.mock("@tauri-apps/api/path", () => ({ resolveResource: async (p: string) => p }));

import { command, whenIdle } from "../actions";
import "../cmd";
import { inSet, setOf } from "../design/branches";
import { newDoc } from "../design/layout";
import { flatten, nodeBounds } from "../design/paths";
import { Kind, type Design, type Layout, type LayoutItem, type ObjectItem, type PathNode, type Transform } from "../design/types";
import { useStore } from "../store";
import { addPatch, PATCH, selectedOutline } from "./patch";
import { ENGINE_START_MS as LONG_MS, startEngine } from "./testEngine";

let engine: ReturnType<typeof startEngine>;

beforeAll(() => {
  engine = startEngine();
});

afterAll(async () => {
  await engine?.stop();
});

const BLUE = { color: "#2244cc", name: "Blue", brand: "", catalog: "" };
const T: Transform = { x: 0, y: 0, rotate: 0, scale_x: 1, scale_y: 1, flip_x: false, flip_y: false };
const nodes = (points: [number, number][]): PathNode[] => points.map(([x, y]) => [x, y, "c"]);
const fill = (id: string, outline: PathNode[], transform: Partial<Transform> = {}): ObjectItem =>
  ({ id, kind: "fill", name: id, geometry: { outline }, params: {}, thread: BLUE, transform: { ...T, ...transform }, threads: [], ops: [] }) as ObjectItem;
/** A five-pointed star, 30 mm across. */
const STAR = nodes(
  Array.from({ length: 10 }, (_, k): [number, number] => {
    const [r, a] = [k % 2 ? 6 : 15, (Math.PI * k) / 5 - Math.PI / 2];
    return [Math.round(r * Math.cos(a) * 100) / 100, Math.round(r * Math.sin(a) * 100) / 100];
  }),
);

beforeEach(async () => {
  await whenIdle();
});

async function start(items: LayoutItem[], selected: string[] = []) {
  const blank = newDoc();
  const doc = { ...blank, layout: { ...blank.layout, items } };
  useStore.setState({ engine: engine as never, history: { past: [], present: doc, future: [] }, savedDoc: doc, selectedId: selected[0] ?? null, extraIds: selected.slice(1), selectedNode: null, design: null, notice: null, dialog: null, pen: null, tool: "select" });
}

const layout = () => useStore.getState().history.present!.layout;
const design = () => useStore.getState().design!;
/** The sewn stitches' item numbers, in sewing order. */
const sewn = () => design().records.kind.flatMap((k, i) => (k === Kind.Stitch ? [design().records.item![i]] : []));
/** How often the machine stops (a stop, or a change of color) in a saved file, read back. */
async function pauses(saved: Layout, ext: "pes" | "jef"): Promise<number> {
  const dest = path.join(engine.dataDir, `set-${saved.items.some(setOf) ? "set" : "each"}.${ext}`);
  await engine.call("layout.export", { layout: saved, dest });
  const read = await engine.call<Design>("design.open", { path: dest });
  return read.info.stops + read.info.color_changes;
}

describe("patches with the real engine", () => {
  it(
    "the window's standard patch is the engine's",
    async () => {
      expect(await engine.call("patch.build", { ...PATCH })).toEqual(await engine.call("patch.build"));
    },
    LONG_MS,
  );

  it(
    "a 60 mm fabric patch with a star: the base first, the edge last, two stops, and its cut file",
    async () => {
      await start([fill("Star", STAR)]);
      expect(await addPatch({ ...PATCH })).toBe(true);
      await whenIdle();
      const items = layout().items as ObjectItem[];
      expect(items.map((it) => it.name)).toEqual(["Patch base", "Star", "Patch edge"]);
      expect(design().info.stops).toBe(2);
      const order = sewn();
      expect([...new Set(order)]).toEqual([0, 1, 2]); // each in one go, the edge last
      const cut = await engine.call<{ path: string; pieces: number }>("applique.export_svg", { layout: layout(), dest: path.join(engine.dataDir, "patch.svg") });
      expect(cut.pieces).toBe(1);
      // A thread base needs no stops.
      await start([fill("Star", STAR)]);
      expect(await addPatch({ ...PATCH, base: "thread", shape: "shield", height_mm: 70 })).toBe(true);
      await whenIdle();
      expect(layout().items.map((it) => it.kind)).toEqual(["fill", "fill", "satin"]);
      expect(design().info.stops).toBe(0);
    },
    LONG_MS,
  );

  it(
    "a patch round a chosen shape follows it as it is shown, moved, turned and mirrored",
    async () => {
      const wedge = fill("Wedge", nodes([[0, 0], [40, 0], [8, 26]]), { x: 6, y: -4, rotate: 35, scale_x: 1.2, flip_x: true });
      await start([wedge], ["Wedge"]);
      const chosen = selectedOutline()!;
      // The engine sews the shape where the app says it shows.
      useStore.getState().notify(null);
      await engine.call<Design>("layout.render", { layout: layout() }).then((d) => useStore.getState().setDesign(d));
      const r = design().records;
      const stitched = r.kind.flatMap((k, i): PathNode[] => (k === Kind.Stitch ? [[r.x[i], r.y[i], "c"]] : []));
      const [shown, sewnAt] = [nodeBounds([chosen.nodes])!, nodeBounds([stitched])!];
      shown.forEach((v, k) => expect(Math.abs(v - sewnAt[k])).toBeLessThan(1.5));
      expect(await addPatch({ ...PATCH, shape: "outline", width_mm: chosen.width_mm, height_mm: chosen.height_mm })).toBe(true);
      await whenIdle();
      const base = layout().items[0] as ObjectItem;
      expect(base.name).toBe("Patch base");
      const made = nodeBounds([flatten((base.geometry as { outline: PathNode[] }).outline, true).map(([x, y]): PathNode => [x, y, "c"])])!;
      shown.forEach((v, k) => expect(Math.abs(v - made[k])).toBeLessThan(0.1));
      expect(design().info.stops).toBe(2);
    },
    LONG_MS,
  );
});

describe("applique sets with the real engine", () => {
  it(
    "three shapes made one set stop the machine twice, not six times, also in the saved PES and JEF",
    async () => {
      const square = (x: number) => nodes([[x, -10], [x + 20, -10], [x + 20, 10], [x, 10]]);
      await start([fill("a", square(-35)), fill("b", square(-10)), fill("c", square(15))], ["a", "b", "c"]);
      await command("applique.fromSelection").run();
      await new Promise((done) => setTimeout(done, 0));
      await whenIdle();
      expect(layout().items.map(setOf).every(Boolean)).toBe(true);
      expect([design().info.stops, design().info.color_changes]).toEqual([2, 0]);
      const each: Layout = { ...layout(), items: layout().items.map((it) => inSet(it, undefined)) };
      expect((await engine.call<Design>("layout.render", { layout: each })).info.stops).toBe(6);
      for (const ext of ["pes", "jef"] as const) {
        expect(await pauses(layout(), ext), ext).toBe(2);
        expect(await pauses(each, ext), ext).toBe(6);
      }
    },
    LONG_MS,
  );
});
