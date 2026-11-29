/** Applique sets and open edges in the app (P8-B1, P8-B3): the command, the canvas tool, and every
 *  command that moves or makes shapes keeping a set whole. The engine is a fake here; the real one
 *  is in feat/patch.engine.test.ts. */
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("@tauri-apps/plugin-dialog", () => ({ save: async () => null, open: async () => null, message: async () => "Cancel" }));
vi.mock("@tauri-apps/api/path", () => ({ resolveResource: async (p: string) => p }));

import * as A from "../actions";
import { withOrder } from "../ai";
import { drawOverlays, runCanvasTool, type CanvasCtx } from "../canvas/hooks";
import { segmentAt, startOpenEdges, useOpenEdges } from "../canvas/openEdgesTool";
import "../cmd";
import { branchOf, setOf } from "../design/branches";
import { newDoc } from "../design/layout";
import type { Doc, Layout, LayoutItem, ObjectItem, PathNode, Thread } from "../design/types";
import { heldCount, letGoNewest } from "../escape";
import { addOffset, cutOutSelected, finishKnife, mergeSelected } from "../features";
import { useStore } from "../store";
import { openAfterDelete, openAfterInsert } from "./applique";

const RED = { color: "#cc2222", name: "Red", brand: "", catalog: "" };
const BLUE = { color: "#2244cc", name: "Blue", brand: "", catalog: "" };
const T = { x: 0, y: 0, rotate: 0, scale_x: 1, scale_y: 1, flip_x: false, flip_y: false };
const sq = (x: number, y = 0, w = 10): PathNode[] => [[x, y, "c"], [x + w, y, "c"], [x + w, y + w, "c"], [x, y + w, "c"]];
type Extra = Partial<{ branch: string; applique_set: string; sew_last: boolean; name: string; thread: Thread }>;
const shape = (id: string, kind: ObjectItem["kind"], geometry: unknown, params: Record<string, unknown>, extra: Extra = {}) =>
  ({ id, kind, geometry, params, thread: RED, transform: { ...T }, threads: [], ops: [], ...extra }) as ObjectItem;
const fill = (id: string, x: number, extra: Extra = {}, params: Record<string, unknown> = {}) =>
  shape(id, "fill", { outline: sq(x) }, params, extra);
const app = (id: string, x: number, set?: string, extra: Extra = {}, params: Record<string, unknown> = {}) =>
  shape(id, "applique", { outline: sq(x) }, params, { ...(set ? { applique_set: set } : {}), ...extra });
const line = (id: string, nodes: PathNode[], closed = false, extra: Extra = {}) =>
  shape(id, "run", { nodes, ...(closed ? { closed: true } : {}) }, { style: "single" }, extra);
const ribbon = (id: string, x: number) => shape(id, "satin", { nodes: [[x, 0, "c"], [x + 10, 0, "c"]], width_mm: 3 }, {});

const lay = (items: LayoutItem[]): Layout => ({ ...newDoc().layout, items });
/** The items' ids with their sets and branches, as "a=S b:B c". */
const shapes = (items: readonly LayoutItem[] = now().items) =>
  items.map((it) => it.id + (setOf(it) ? `=${setOf(it)}` : "") + (branchOf(it) ? `:${branchOf(it)}` : "")).join(" ");

const asked: [string, Record<string, unknown>][] = [];
let answers: Record<string, unknown> = {};

const engine = {
  async call<R>(method: string, params: Record<string, unknown> = {}): Promise<R> {
    if (method !== "layout.render") {
      asked.push([method, structuredClone(params)]);
      return (answers[method] ?? null) as R;
    }
    const layout = params.layout as Layout;
    return {
      path: "", name: "x", format: "layout", threads: [], blocks: [], records: { x: [], y: [], kind: [] },
      info: { stitches: 1, jumps: 0, trims: 0, stops: 0, color_changes: 0, colors: 1, width_mm: 1, height_mm: 1 },
      items: layout.items.map((it) => ({ id: it.id, name: it.id, kind: it.kind, center_mm: [5, 5], bounds_mm: [0, 0, 10, 10], source_size_mm: null })),
    } as R;
  },
};

function setDoc(layout: Layout, selected: string[]) {
  const doc: Doc = { layout, images: [] };
  useStore.setState({
    engine: engine as never, history: { past: [], present: doc, future: [] }, savedDoc: doc,
    selectedId: selected[0] ?? null, extraIds: selected.slice(1), selectedNode: null, notice: null, tool: "select", pen: null,
    knife: null, stitchEdit: null, ruler: null, angleFor: null, measure: null,
    design: { items: layout.items.map((it) => ({ id: it.id, name: it.id, kind: it.kind, center_mm: [5, 5], bounds_mm: [0, 0, 10, 10], source_size_mm: null })), threads: [], blocks: [], records: { x: [], y: [], kind: [] }, info: {} } as never,
  });
}

const now = () => useStore.getState().history.present!.layout;
const item = (id: string) => now().items.find((it) => it.id === id) as ObjectItem;
const steps = () => useStore.getState().history.past.length;
const notice = () => useStore.getState().notice?.text ?? "";
const select = (...ids: string[]) => useStore.getState().setSelection(ids[0], ids.slice(1));
async function run(id: string) {
  await A.command(id).run();
  await A.whenIdle();
  await new Promise((r) => setTimeout(r, 0));
}

beforeEach(async () => {
  await A.whenIdle();
  while (letGoNewest());
  asked.length = 0;
  answers = {};
});

describe("Make an applique from the selection", () => {
  it("the selection becomes one set, next to each other, in one undo step", async () => {
    setDoc(lay([fill("a", 0), ribbon("s", 20), fill("b", 40, { branch: "B" }), fill("c", 60, { branch: "B" }),
                line("d", sq(80), true), fill("e", 100)]), ["a", "d", "b", "s"]);
    await run("applique.fromSelection");
    const set = setOf(item("a"))!;
    expect(set).toBeTruthy();
    // Together where the first one was; b left its branch (and c, left alone in it, is no branch now).
    expect(shapes()).toBe(`a=${set} b=${set} d=${set} s c e`);
    expect(["a", "b", "d"].map((id) => item(id).kind)).toEqual(["applique", "applique", "applique"]);
    expect((item("d").geometry as { outline: PathNode[] }).outline).toEqual(sq(80));
    expect(item("a").params).toMatchObject({ cover_width_mm: 3, tack: "zigzag" });
    expect(steps()).toBe(1);
    expect(notice()).toMatch(/3 shapes are now one applique set: the machine stops twice for all of them/);
    expect(notice()).toMatch(/left its branch/);
    expect(notice()).toMatch(/Left as it is: Satin 2/);
    expect(useStore.getState().selectedId).toBe("a");
  });

  it("one closed shape simply becomes an applique", async () => {
    setDoc(lay([fill("a", 0), fill("b", 20)]), ["b"]);
    await run("applique.fromSelection");
    expect(item("b").kind).toBe("applique");
    expect(shapes()).toBe("a b");
    expect(notice()).toMatch(/is now an applique/);
  });

  it("an open line is closed with a straight edge left open", async () => {
    const nodes: PathNode[] = [[0, 0, "s"], [24, 0, "s"], [28, 14, "s"], [14, 22, "s"], [0, 18, "s"]];
    setDoc(lay([line("o", nodes)]), ["o"]);
    await run("applique.fromSelection");
    const o = item("o");
    expect(o.kind).toBe("applique");
    // The first point is straight into (so the closing edge is straight) and the last one sharp.
    expect((o.geometry as { outline: PathNode[] }).outline).toEqual([[0, 0, "l"], [24, 0, "s"], [28, 14, "s"], [14, 22, "s"], [0, 18, "c"]]);
    expect(o.params).toMatchObject({ open_edges: [4] });
    expect(notice()).toMatch(/closing edge is left unsewn/);
  });

  it("the set never lands in the middle of a branch or of another set", async () => {
    setDoc(lay([fill("x", 0, { branch: "B" }), fill("a", 20, { branch: "B" }), fill("y", 40, { branch: "B" }), fill("z", 60)]), ["a", "z"]);
    await run("applique.fromSelection");
    const s = setOf(item("a"));
    expect(shapes()).toBe(`x:B y:B a=${s} z=${s}`);
    setDoc(lay([app("p", 0, "P"), fill("a", 20), app("q", 40, "P"), fill("z", 60)]), ["a", "z"]);
    await run("applique.fromSelection");
    const t = setOf(item("a"));
    expect(shapes()).toBe(`p=P q=P a=${t} z=${t}`);
  });

  it("leaves what can't be an applique alone, naming it, and doesn't remake a set", async () => {
    setDoc(lay([ribbon("s", 0), line("two", [[0, 0, "c"], [9, 9, "c"]])]), ["s", "two"]);
    await run("applique.fromSelection");
    expect(steps()).toBe(0);
    expect(notice()).toMatch(/Satin 1 and Running stitch 2/);
    setDoc(lay([app("a", 0, "S"), app("b", 20, "S")]), ["a", "b"]);
    await run("applique.fromSelection");
    expect(steps()).toBe(0);
    expect(notice()).toMatch(/already one applique set/);
  });

  it("says when the set's shapes are in different threads", async () => {
    setDoc(lay([fill("a", 0), fill("b", 20, { thread: BLUE })]), ["a", "b"]);
    await run("applique.fromSelection");
    expect(setOf(item("a"))).toBe(setOf(item("b")));
    expect(notice()).toMatch(/different threads/);
  });
});

describe("open edges", () => {
  const open = (id: string) => (item(id).params as { open_edges?: number[] }).open_edges;

  it("inserting a point keeps an open edge open on both halves", async () => {
    setDoc(lay([app("a", 0, undefined, {}, { open_edges: [1] })]), ["a"]);
    A.insertNode("a", "outline", 1, 10, 5);
    await A.whenIdle();
    expect(open("a")).toEqual([1, 2]);
    expect((item("a").geometry as { outline: PathNode[] }).outline).toHaveLength(5);
    // A point put into an earlier edge moves the later numbers along.
    A.insertNode("a", "outline", 0, 5, 0);
    await A.whenIdle();
    expect(open("a")).toEqual([2, 3]);
    // A hole's points are another outline's: nothing changes.
    expect(openAfterInsert([1], 3)).toEqual([1]);
    expect(openAfterInsert([3], 3)).toEqual([3, 4]);
  });

  it("removing a point leaves the joined edge open only when both halves were", async () => {
    setDoc(lay([app("a", 0, undefined, {}, { open_edges: [1, 2] })]), ["a"]);
    A.deleteNode("a", "outline", 2);
    await A.whenIdle();
    expect(open("a")).toEqual([1]);
    A.insertNode("a", "outline", 0, 5, 0);
    await A.whenIdle();
    A.deleteNode("a", "outline", 3); // edge 2 is open, edge 3 now sewn: the joined one is sewn
    await A.whenIdle();
    expect(open("a")).toBeUndefined();
    // Removing the first point joins the last edge and the first.
    expect(openAfterDelete([0, 3], 0, 4)).toEqual([2]);
    expect(openAfterDelete([3], 0, 4)).toEqual([]);
    expect(openAfterDelete([1, 3], 2, 5)).toEqual([2]);
  });

  /** Add points (K), then click these points after the old ones and finish. */
  async function addPoints(id: string, redraw: (old: PathNode[]) => PathNode[]) {
    select(id);
    A.continueDrawing();
    const pen = useStore.getState().pen!;
    useStore.getState().setPen({ ...pen, a: redraw(pen.a) });
    await A.penFinish();
    await A.whenIdle();
  }

  it("Add points (K) keeps an open closing edge open on every new part of it", async () => {
    setDoc(lay([app("a", 0, undefined, {}, { open_edges: [1, 3] })]), ["a"]);
    await addPoints("a", (old) => [...old, [-3, 8, "c"], [-3, 3, "c"]]);
    expect((item("a").geometry as { outline: PathNode[] }).outline).toHaveLength(6);
    expect(open("a")).toEqual([1, 3, 4, 5]); // edge 3 was the closing one: now 3, 4 and 5
  });

  it("Add points (K) sews whatever it redraws", async () => {
    setDoc(lay([app("a", 0, undefined, {}, { open_edges: [1, 2, 3] })]), ["a"]);
    // Backspace takes the last point back, and another goes in its place: edges 2 and 3 are new.
    await addPoints("a", (old) => [...old.slice(0, 3), [2, 14, "c"], [0, 10, "c"]]);
    expect(open("a")).toEqual([1]);
  });

  const ctx: CanvasCtx = { toMm: (e) => [e.clientX, e.clientY], pxMm: () => 0.1, redraw: () => undefined };
  const click = (x: number, y: number, button = 0) => runCanvasTool("down", { clientX: x, clientY: y, button, pointerId: 1 } as PointerEvent, ctx);

  it("clicking an edge leaves it open and clicking again sews it; Esc ends it", async () => {
    setDoc(lay([app("a", 0)]), ["a"]);
    startOpenEdges("a");
    expect(useOpenEdges.getState().id).toBe("a");
    expect(heldCount()).toBe(1);
    expect(click(10.5, 5)).toBe(true); // the right side, edge 1
    await A.whenIdle();
    expect(open("a")).toEqual([1]);
    expect(click(5, 0.4)).toBe(true); // the top, edge 0
    await A.whenIdle();
    expect(open("a")).toEqual([0, 1]);
    click(10.5, 5);
    await A.whenIdle();
    expect(open("a")).toEqual([0]);
    expect(click(5, 5)).toBe(false); // away from the edges: the canvas's own click
    expect(click(10, 5, 2)).toBe(false); // not the left button
    expect(steps()).toBe(3);
    // The last sewn edge can't be opened.
    for (const [x, y] of [[10, 5], [5, 10]]) {
      click(x, y);
      await A.whenIdle();
    }
    click(0, 5);
    await A.whenIdle();
    expect(open("a")).toEqual([0, 1, 2]);
    expect(notice()).toMatch(/at least one edge/);
    expect(letGoNewest()).toBe(true);
    expect(useOpenEdges.getState().id).toBeNull();
    expect(click(10, 5)).toBe(false);
  });

  it("the open edges are drawn dashed, and only them", () => {
    setDoc(lay([app("a", 0, undefined, {}, { open_edges: [1] })]), ["a"]);
    const calls: [string, number[]][] = [];
    const g: unknown = new Proxy({}, { get: (_, name) => (...args: number[]) => (calls.push([String(name), args]), g) });
    drawOverlays(g as never, 0.1, ctx);
    const red = calls.findIndex(([name, [style]]) => name === "stroke" && (style as unknown as { color: number }).color === 0xd9381e);
    const since = calls.slice(0, red).map(([name]) => name).lastIndexOf("stroke") + 1;
    const ends = calls.slice(since, red).filter(([name]) => name === "moveTo" || name === "lineTo");
    // Ten 0.6 mm dashes, 0.4 mm apart (6 and 4 screen pixels), down the open right side.
    expect(ends.map(([name]) => name)).toEqual(Array(10).fill(["moveTo", "lineTo"]).flat());
    ends.forEach(([, [x, y]], k) => {
      expect(x).toBeCloseTo(10);
      expect(y).toBeCloseTo(Math.floor(k / 2) + (k % 2 ? 0.6 : 0));
    });
    // Nothing is drawn for a shape with no open edges.
    setDoc(lay([app("a", 0)]), ["a"]);
    calls.length = 0;
    drawOverlays(g as never, 0.1, ctx);
    expect(calls.filter(([name]) => name === "moveTo")).toEqual([]);
  });

  it("selecting something else ends it, and its Esc goes with it", () => {
    setDoc(lay([app("a", 0), app("b", 20)]), ["a"]);
    startOpenEdges("a");
    select("b");
    expect(useOpenEdges.getState().id).toBeNull();
    expect(heldCount()).toBe(0);
    // A curved edge is found along its curve.
    const curve: PathNode[] = [[0, 0, "s"], [20, -8, "s"], [40, 0, "s"], [20, 20, "s"]];
    expect(segmentAt(curve, [10, -7], 1.5)).toBe(0);
    expect(segmentAt(curve, [31, -7], 1.5)).toBe(1);
    expect(segmentAt(curve, [20, 5], 1.5)).toBeNull();
  });
});

describe("keeping applique sets whole", () => {
  const trio = () => [app("a", 0, "S"), app("b", 20, "S"), app("c", 40, "S"), fill("x", 60)];

  it("deleting shapes leaves a set of one an ordinary applique", async () => {
    setDoc(lay(trio()), ["b"]);
    await run("arrange.delete");
    expect(shapes()).toBe("a=S c=S x");
    select("c");
    await run("arrange.delete");
    expect(shapes()).toBe("a x");
    expect(item("a")).not.toHaveProperty("applique_set");
  });

  it("one copy joins the set after its last shape; two make a set of their own", async () => {
    setDoc(lay(trio()), ["a"]);
    await run("arrange.duplicate");
    const copy = now().items[3].id;
    expect(shapes()).toBe(`a=S b=S c=S ${copy}=S x`);
    setDoc(lay(trio()), ["c", "a"]);
    await run("arrange.duplicate");
    const [c2, a2] = [now().items[4].id, now().items[3].id];
    const own = setOf(item(a2))!;
    expect(own).not.toBe("S");
    expect(shapes()).toBe(`a=S b=S c=S ${a2}=${own} ${c2}=${own} x`);
    setDoc(lay(trio()), ["b"]);
    A.repeatSelected({ kind: "row", columns: 3, rows: 1, step_x: 30, step_y: 0 });
    await A.whenIdle();
    expect(now().items.map(setOf)).toEqual(["S", "S", "S", "S", "S", undefined]);
  });

  it("pasting: one into another design is an ordinary applique, two keep a set of their own", async () => {
    setDoc(lay(trio()), ["a"]);
    await run("edit.copy");
    setDoc(lay([fill("y", 0)]), []);
    await run("edit.paste");
    expect(now().items.map(setOf)).toEqual([undefined, undefined]);
    setDoc(lay(trio()), ["a", "b"]);
    await run("edit.copy");
    setDoc(lay([app("edge", 0, undefined, { sew_last: true })]), []);
    await run("edit.paste");
    const sets = now().items.map(setOf);
    expect(sets[0]).toBeTruthy();
    expect(sets[1]).toBe(sets[0]);
    expect(sets[0]).not.toBe("S");
    expect(now().items[2].id).toBe("edge"); // pasted before the shape that sews last
    // Cut one and paste it back: it joins its set again.
    setDoc(lay(trio()), ["b"]);
    await run("edit.cut");
    await run("edit.paste");
    expect(now().items.map(setOf)).toEqual(["S", "S", "S", undefined]);
  });

  it("the knife's pieces and a cut-out's stay in the set, without the open edges", async () => {
    const opened = app("b", 20, "S", { name: "Moon" }, { open_edges: [1] });
    // A shape that sews last stays at the end, and is never taken for a piece.
    const edge = () => app("edge", 80, undefined, { sew_last: true });
    setDoc(lay([app("a", 0, "S"), opened, app("c", 40, "S"), edge()]), ["b"]);
    answers["shape.split"] = { geometries: [{ outline: sq(20, 0, 5) }, { outline: sq(25, 0, 5) }] };
    useStore.getState().setKnife({ id: "b", points: [] });
    await finishKnife([25, -5], [25, 15]);
    await A.whenIdle();
    expect(now().items.map(setOf)).toEqual(["S", "S", "S", "S", undefined]);
    expect(now().items.map((it) => (it as ObjectItem).name ?? it.id)).toEqual(["a", "Moon 1", "Moon 2", "c", "edge"]);
    expect(now().items.slice(1, 3).map((it) => (it as ObjectItem).params)).toEqual([{}, {}]);
    expect(notice()).toMatch(/open edges aren't kept \(Moon had some\)/i);
    setDoc(lay([app("a", 0, "S"), opened, app("c", 40, "S"), fill("k", 22), edge()]), ["b", "k"]);
    answers["shape.cut_out"] = { geometries: [{ outline: sq(20, 0, 5) }, { outline: sq(26, 0, 4) }] };
    await cutOutSelected();
    await A.whenIdle();
    expect(now().items.map(setOf)).toEqual(["S", "S", "S", "S", undefined, undefined]);
    expect(now().items.at(-1)).toEqual(edge());
    expect(now().items.slice(1, 3).map((it) => (it as ObjectItem).geometry)).toEqual([{ outline: sq(20, 0, 5) }, { outline: sq(26, 0, 4) }]);
    expect(now().items.slice(1, 3).every((it) => !("open_edges" in (it as ObjectItem).params))).toBe(true);
    expect(notice()).toMatch(/open edges aren't kept/i);
    // A patch edge's own pieces still sew last.
    const rim = shape("rim", "satin", { nodes: sq(20), width_mm: 3, closed: true }, { merrow: true }, { sew_last: true });
    setDoc(lay([fill("p", 0), rim]), ["rim"]);
    answers["shape.split"] = { geometries: [{ nodes: [[20, 0, "c"], [30, 0, "c"]] }, { nodes: [[30, 10, "c"], [20, 10, "c"]] }] };
    useStore.getState().setKnife({ id: "rim", points: [] });
    await finishKnife([25, -5], [25, 15]);
    await A.whenIdle();
    expect(now().items.map((it) => [it.kind, !!(it as ObjectItem).sew_last])).toEqual([["fill", false], ["satin", true], ["satin", true]]);
  });

  it("a merge keeps the set only when every merged shape was in it", async () => {
    answers["shape.merge"] = { geometry: { outline: sq(0, 0, 30) } };
    setDoc(lay(trio()), ["a", "b"]);
    await mergeSelected();
    await A.whenIdle();
    expect(shapes()).toBe("a=S c=S x");
    setDoc(lay([app("a", 0, "S", {}, { open_edges: [2] }), app("b", 20, "S"), app("c", 40, "S"), fill("x", 60)]), ["a", "x"]);
    await mergeSelected();
    await A.whenIdle();
    // Merged with a shape outside the set, it leaves it, and is sewn after the set's other shapes.
    expect(shapes()).toBe("b=S c=S a");
    expect(item("a").params).not.toHaveProperty("open_edges");
    expect(notice()).toMatch(/open edges aren't kept/i);
  });

  it("Stitch as another kind leaves the set, and moves out from between its shapes", async () => {
    setDoc(lay(trio()), ["b"]);
    await A.convertObject("b", "fill");
    await A.whenIdle();
    expect(shapes()).toBe("a=S c=S b x");
    expect(steps()).toBe(1);
    // Where moving it would change what lies on top, it stays put.
    setDoc(lay([app("a", 0, "S"), app("b", 2, "S"), app("c", 4, "S")]), ["b"]);
    await A.convertObject("b", "run");
    await A.whenIdle();
    expect(shapes()).toBe("a=S b c=S");
    // At either end it stays where it is.
    setDoc(lay(trio()), ["c"]);
    await A.convertObject("c", "fill");
    await A.whenIdle();
    expect(shapes()).toBe("a=S b=S c x");
  });

  it("borders and outlines are sewn after the whole set, and before the shapes that sew last", async () => {
    setDoc(lay([...trio(), fill("edge", 80, { sew_last: true })]), ["a"]);
    await run("object.border");
    expect(now().items.map((it) => it.kind)).toEqual(["applique", "applique", "applique", "satin", "fill", "fill"]);
    setDoc(lay(trio()), ["a"]);
    answers["shape.offset"] = { rings: [sq(-2, -2, 14)] };
    await addOffset({ distance_mm: 2, as: "run", width_mm: 3, holes: false });
    await A.whenIdle();
    expect(now().items.map(setOf)).toEqual(["S", "S", "S", undefined, undefined]);
    expect(now().items[3].kind).toBe("run");
    setDoc(lay([fill("p", 0), app("edge", 20, undefined, { sew_last: true })]), ["edge"]);
    await addOffset({ distance_mm: 2, as: "run", width_mm: 3, holes: false });
    await A.whenIdle();
    expect(now().items.map((it) => it.kind)).toEqual(["fill", "run", "applique"]);
  });

  it("the accepted AI order keeps a set together", () => {
    const l = lay(trio());
    expect(shapes(withOrder(l, ["x", "a", "b", "c"]).items)).toBe("x a=S b=S c=S");
    expect(shapes(withOrder(l, ["b", "x", "a", "c"]).items)).toBe("a=S b=S c=S x");
    // A patch's edge stays last, wherever the advice puts it.
    const patched = lay([app("a", 0, "S"), app("b", 20, "S"), fill("x", 60), fill("edge", 80, { sew_last: true })]);
    expect(shapes(withOrder(patched, ["edge", "x", "a", "b"]).items)).toBe("x a=S b=S edge");
  });

  it("Branch leaves a patch edge out, saying why", async () => {
    setDoc(lay([fill("a", 0), fill("b", 10), fill("edge", 20, { sew_last: true, name: "Patch edge" })]), ["a", "b", "edge"]);
    answers["layout.branch_plan"] = { ok: true, reason: "", order: ["a", "b", "edge"] };
    await run("layout.branch");
    expect(asked.at(-1)).toEqual(["layout.branch_plan", expect.objectContaining({ ids: ["a", "b"] })]);
    expect(now().items.map(branchOf)).toEqual([expect.any(String), expect.any(String), undefined]);
    expect(notice()).toMatch(/Patch edge sews last/);
    setDoc(lay([fill("a", 0), fill("edge", 20, { sew_last: true, name: "Patch edge" })]), ["a", "edge"]);
    asked.length = 0;
    await run("layout.branch");
    expect(asked).toEqual([]);
    expect(notice()).toMatch(/Patch edge sews last.*two or more/);
  });
});
