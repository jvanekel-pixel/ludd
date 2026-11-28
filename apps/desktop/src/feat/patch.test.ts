// @vitest-environment jsdom
/** Make a patch in the app (P8-B5), with a fake engine: what it asks for, where the patch goes in
 *  the sewing order, the hoop warning. The real engine is in patch.engine.test.ts. */
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("@tauri-apps/plugin-dialog", () => ({ save: async () => null, open: async () => null, message: async () => "Cancel" }));
vi.mock("@tauri-apps/api/path", () => ({ resolveResource: async (p: string) => p }));

import * as A from "../actions";
import "../cmd";
import { newDoc } from "../design/layout";
import type { Doc, LayoutItem, ObjectItem, PathNode } from "../design/types";
import { useStore } from "../store";
import { addPatch, fitWarning, PATCH, selectedOutline } from "./patch";

const NAVY = { color: "#000080", name: "Navy", brand: "", catalog: "" };
const T = { x: 0, y: 0, rotate: 0, scale_x: 1, scale_y: 1, flip_x: false, flip_y: false };
const ring: PathNode[] = [[30, 0, "s"], [0, 30, "s"], [-30, 0, "s"], [0, -30, "s"]];

/** What the engine makes (patch.build) for a fabric patch. */
const MADE = {
  objects: [
    { kind: "applique", name: "Patch base", geometry: { outline: ring }, params: { no_cover: true } },
    { kind: "satin", name: "Patch edge", geometry: { nodes: ring, width_mm: 3.5, closed: true }, params: { merrow: true }, sew_last: true },
  ],
  warnings: [] as string[],
};

const star = { id: "star", kind: "fill", geometry: { outline: [[0, 0, "c"], [10, 0, "c"], [10, 10, "c"], [0, 10, "c"]] }, params: {}, thread: { ...NAVY, color: "#ffcc00" }, transform: { ...T }, threads: [], ops: [] } as unknown as ObjectItem;

const asked: [string, Record<string, unknown>][] = [];
let answer: typeof MADE | Error = MADE;

const engine = {
  async call<R>(method: string, params: Record<string, unknown> = {}): Promise<R> {
    if (method === "patch.build") {
      asked.push([method, params]);
      if (answer instanceof Error) throw answer;
      return structuredClone(answer) as R;
    }
    if (method !== "layout.render") return null as R;
    const layout = params.layout as { items: LayoutItem[] };
    return {
      path: "", name: "x", format: "layout", threads: [], blocks: [], records: { x: [], y: [], kind: [] }, info: {},
      items: layout.items.map((it) => ({ id: it.id, name: it.id, kind: it.kind, center_mm: [0, 0], bounds_mm: [0, 0, 10, 10], source_size_mm: null })),
    } as R;
  },
};

function setDoc(items: LayoutItem[] | null, selected: string | null = null) {
  const doc: Doc | null = items === null ? null : { ...newDoc(), layout: { ...newDoc().layout, items } };
  useStore.setState({ engine: engine as never, history: { past: [], present: doc, future: [] }, savedDoc: doc, design: null, selectedId: selected, extraIds: [], tool: "select", pen: null, notice: null, drawThread: NAVY });
}

const items = () => (useStore.getState().history.present!.layout.items ?? []) as ObjectItem[];
const notice = () => useStore.getState().notice?.text ?? "";

beforeEach(async () => {
  await A.whenIdle();
  localStorage.clear();
  asked.length = 0;
  answer = MADE;
});

describe("Make a patch", () => {
  it("a patch is added with its edge last", async () => {
    setDoc([star]);
    expect(await addPatch(PATCH)).toBe(true);
    expect(asked).toEqual([["patch.build", { shape: "circle", width_mm: 60, height_mm: 60, border_mm: 3.5, base: "fabric" }]]);
    // The base sews first (what's on the patch sews on top of it) and the edge last.
    expect(items().map((it) => it.name ?? it.id)).toEqual(["Patch base", "star", "Patch edge"]);
    const [base, , edge] = items();
    expect(edge.sew_last).toBe(true);
    expect(base.sew_last).toBeUndefined();
    expect([base.thread, edge.thread]).toEqual([NAVY, NAVY]);
    expect(base.group).toBeTruthy();
    expect(edge.group).toBe(base.group);
    expect(edge.transform).toEqual(T);
    expect(useStore.getState().history.past).toHaveLength(1); // one undo step
    expect([useStore.getState().selectedId, ...useStore.getState().extraIds]).toEqual([base.id, edge.id]);
    // Whatever is drawn on the patch later still sews before its edge.
    await A.addShape("circle");
    await A.whenIdle();
    expect(items().at(-1)!.name).toBe("Patch edge");
    expect(items().map((it) => it.kind)).toEqual(["applique", "fill", "fill", "satin"]);
  });

  it("lettering and an added design go in before the patch edge too", async () => {
    setDoc([star]);
    await addPatch(PATCH);
    useStore.setState({ fonts: [{ path: "arial.ttf", index: 0, family: "Arial", style: "Regular", kind: "outline" }] as never });
    await A.addText(0, 0);
    await A.whenIdle();
    expect(items().map((it) => it.kind)).toEqual(["applique", "fill", "text", "satin"]);
    await A.addDesign("extra.pes");
    await A.whenIdle();
    const [added, edge] = items().slice(-2);
    expect([added.kind, edge.name]).toEqual(["file", "Patch edge"]);
    // The added design, not the edge, is the one moved into place and selected.
    expect(edge.transform).toEqual(T);
    expect(useStore.getState().selectedId).toBe(added.id);
  });

  it("a patch with no design open makes one", async () => {
    setDoc(null);
    await addPatch(PATCH);
    expect(items().map((it) => it.name)).toEqual(["Patch base", "Patch edge"]);
  });

  it("makes a patch from the selected shape's own outline, as it's shown, and keeps the shape", async () => {
    const moved = { ...star, transform: { ...T, x: 5, scale_x: 2 } } as ObjectItem;
    setDoc([moved], "star");
    expect(selectedOutline()).toMatchObject({ width_mm: 20, height_mm: 10, name: "Fill 1" });
    await addPatch({ ...PATCH, shape: "outline", width_mm: 20, height_mm: 10 });
    expect(asked[0][1]).toEqual({ shape: "outline", width_mm: 20, height_mm: 10, border_mm: 3.5, base: "fabric",
      outline: [[0, 0, "c"], [20, 0, "c"], [20, 10, "c"], [0, 10, "c"]] });
    expect(items().map((it) => it.name ?? it.id)).toEqual(["Patch base", "star", "Patch edge"]);
    expect(notice()).toMatch(/Fill 1.*still there.*delete it/);
  });

  it("only offers a closed shape's outline", () => {
    const open = { ...star, id: "o", kind: "run", geometry: { nodes: [[0, 0, "c"], [10, 0, "c"], [10, 10, "c"]] }, params: {} } as unknown as ObjectItem;
    setDoc([star, open], "o");
    expect(selectedOutline()).toBeNull();
    setDoc([star, { ...open, geometry: { nodes: (open.geometry as { nodes: PathNode[] }).nodes, closed: true } } as ObjectItem], "o");
    expect(selectedOutline()).not.toBeNull();
    setDoc([star]);
    expect(selectedOutline()).toBeNull(); // nothing selected
  });

  it("says what the engine refuses, and adds nothing", async () => {
    setDoc([star]);
    answer = new Error("Width must be between 20 and 120 mm");
    await expect(addPatch({ ...PATCH, width_mm: 10 })).rejects.toThrow("Width must be between 20 and 120 mm");
    expect(items()).toHaveLength(1);
  });

  it("warns when the patch won't fit the hoop with 3 mm to spare, edge and all", () => {
    const hoop = { name: '4" × 4"', width_mm: 100, height_mm: 100 };
    expect(fitWarning({ ...PATCH, width_mm: 93 }, hoop)).toBeNull(); // 93 + 3.5 + 0.3 + 3 = 99.8
    expect(fitWarning({ ...PATCH, width_mm: 93.5 }, hoop)).toMatch(/97\.3 × 97\.3 mm.*4" × 4".*3 mm to spare/);
    // A circle is as tall as it is wide; the other shapes as tall as asked.
    expect(fitWarning({ ...PATCH, width_mm: 60, height_mm: 110 }, hoop)).toBeNull();
    expect(fitWarning({ ...PATCH, shape: "ellipse", width_mm: 60, height_mm: 110 }, hoop)).toMatch(/63\.8 × 113\.8 mm/);
    expect(fitWarning({ ...PATCH, width_mm: Number.NaN }, hoop)).toBeNull();
    expect(fitWarning(PATCH, null)).toBeNull();
  });
});
