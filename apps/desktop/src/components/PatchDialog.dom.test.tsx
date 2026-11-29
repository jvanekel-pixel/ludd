// @vitest-environment jsdom
/** The Make a patch window and an applique's extra settings (a fake engine). */
import { act, createElement } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("@tauri-apps/plugin-dialog", () => ({ save: async () => null, open: async () => null, message: async () => "Cancel" }));
vi.mock("@tauri-apps/api/path", () => ({ resolveResource: async (p: string) => p }));

import { command, whenIdle } from "../actions";
import { useOpenEdges } from "../canvas/openEdgesTool";
import "../cmd";
import { newDoc } from "../design/layout";
import type { LayoutItem, Machine, ObjectItem } from "../design/types";
import { DialogHost } from "../dialogs";
import { heldCount, letGoNewest } from "../escape";
import { onKeyDown } from "../keys";
import { useStore } from "../store";
import { AppliqueExtras } from "./AppliqueExtras";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

beforeAll(() => {
  // jsdom has the <dialog> element but not showModal() or close(): enough of both for the app.
  HTMLDialogElement.prototype.showModal = function (this: HTMLDialogElement) {
    this.open = true;
  };
  HTMLDialogElement.prototype.close = function (this: HTMLDialogElement) {
    if (!this.open) return;
    this.open = false;
    this.dispatchEvent(new Event("close"));
  };
});

const asked: [string, Record<string, unknown>][] = [];
let refusal: string | null = null;
const engine = {
  async call<T>(method: string, params: Record<string, unknown> = {}): Promise<T> {
    if (method === "patch.build") {
      asked.push([method, params]);
      if (refusal) throw new Error(refusal);
      return { objects: [{ kind: "applique", name: "Patch base", geometry: { outline: [] }, params: { no_cover: true } }], warnings: [] } as T;
    }
    if (method !== "layout.render") return null as T;
    const items = (params.layout as { items: LayoutItem[] }).items;
    return { path: "", name: "x", format: "layout", info: {}, threads: [], blocks: [], records: { x: [], y: [], kind: [] }, items: items.map((it) => ({ id: it.id, name: it.id, kind: it.kind, center_mm: [0, 0], bounds_mm: null, source_size_mm: null })) } as T;
  },
};

const brother = { id: "pe550d", name: "PE550D", brand: "Brother", formats: ["pes"], needles: 1, cuts: "color_change", max_stitch_mm: 12, max_stitches: null, max_colors: null, notes: "", builtin: true, hoops: [{ id: "4x4", name: '4" × 4"', width_mm: 100, height_mm: 100 }] } as unknown as Machine;

const square = { id: "a", kind: "applique", geometry: { outline: [[0, 0, "c"], [40, 0, "c"], [40, 30, "c"], [0, 30, "c"]] }, params: {}, thread: { color: "#111111", name: "", brand: "", catalog: "" }, transform: { x: 0, y: 0, rotate: 0, scale_x: 1, scale_y: 1, flip_x: false, flip_y: false }, threads: [], ops: [] } as unknown as ObjectItem;

let root: Root | null = null;
let host: HTMLElement | null = null;

function mount(node: React.ReactNode) {
  host = document.createElement("div");
  document.body.append(host);
  root = createRoot(host);
  act(() => root!.render(node));
}

beforeEach(async () => {
  await whenIdle();
  while (letGoNewest());
  localStorage.clear();
  asked.length = 0;
  refusal = null;
  const doc = { ...newDoc(), layout: { ...newDoc().layout, items: [square] } };
  useStore.setState({ engine: engine as never, history: { past: [], present: doc, future: [] }, savedDoc: doc, design: null, selectedId: null, extraIds: [], dialog: null, tool: "select", pen: null, notice: null, machines: [brother], machineId: "pe550d", hoopId: "4x4" });
  window.addEventListener("keydown", onKeyDown);
});

afterEach(() => {
  window.removeEventListener("keydown", onKeyDown);
  act(() => root?.unmount());
  host?.remove();
  root = host = null;
});

const dialog = () => host!.querySelector<HTMLDialogElement>("dialog");
const labeled = <T extends Element>(label: string, tag: string) =>
  [...host!.querySelectorAll<HTMLLabelElement>("label")].find((l) => l.textContent!.startsWith(label))?.querySelector<T & Element>(tag) ?? null;
const box = (label: string) => labeled<HTMLInputElement>(label, "input");
const button = (label: string) => [...host!.querySelectorAll<HTMLButtonElement>("button")].find((b) => b.textContent === label)!;
const select = (label: string) => host!.querySelector<HTMLSelectElement>(`select[aria-label="${label}"]`)!;
async function settled() {
  await whenIdle();
  await new Promise((r) => setTimeout(r, 0));
}
async function click(el: HTMLElement) {
  await act(async () => {
    el.click();
    await settled();
  });
}
async function press(target: EventTarget, key: string) {
  await act(async () => {
    target.dispatchEvent(new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true }));
    await settled();
  });
}
function change(el: HTMLInputElement | HTMLSelectElement, value: string) {
  const proto = el instanceof HTMLSelectElement ? HTMLSelectElement.prototype : HTMLInputElement.prototype;
  act(() => {
    Object.getOwnPropertyDescriptor(proto, "value")!.set!.call(el, value);
    el.dispatchEvent(new Event(el instanceof HTMLSelectElement ? "change" : "input", { bubbles: true }));
  });
}
const items = () => useStore.getState().history.present!.layout.items as ObjectItem[];

describe("the Make a patch window", () => {
  const open = () => {
    mount(createElement(DialogHost));
    act(() => command("tool.patch").run());
  };

  it("offers the shapes, says what to sew on, warns about the hoop, and adds the patch", async () => {
    open();
    expect(dialog()!.querySelector("h2")!.textContent).toBe("Make a patch");
    expect([...select("Shape").options].map((o) => o.textContent)).toEqual(
      ["Circle", "Oval", "Rectangle", "Rounded rectangle", "Shield"]); // nothing selected: no outline to use
    expect(box("Size")!.value).toBe("60");
    expect(box("Height")).toBeNull();
    expect(box("Border")!.value).toBe("3.5");
    expect(dialog()!.textContent).toContain("Sew on wash-away or tear-away stabilizer. The edge is sewn last.");
    const warned = () => dialog()!.querySelector(".warn")?.textContent ?? null;
    expect(warned()).toBeNull();
    change(box("Size")!, "100");
    expect(warned()).toMatch(/3 mm to spare/);
    change(box("Size")!, "70");
    change(select("Shape"), "rectangle");
    change(box("Height")!, "50");
    await click(button("Thread"));
    await click(button("Add"));
    expect(asked).toEqual([["patch.build", { shape: "rectangle", width_mm: 70, height_mm: 50, border_mm: 3.5, base: "thread" }]]);
    expect(dialog()).toBeNull();
    expect(heldCount()).toBe(0);
  });

  it("starts the outline's size at the selected shape's", () => {
    useStore.setState({ selectedId: "a" });
    open();
    change(select("Shape"), "outline");
    expect([box("Width")!.value, box("Height")!.value]).toEqual(["40", "30"]);
  });

  it("shows the engine's refusal and stays open; Esc closes it and adds nothing", async () => {
    refusal = "Width must be between 20 and 120 mm";
    open();
    change(box("Size")!, "10");
    await press(box("Size")!, "Enter");
    expect(dialog()!.querySelector('[role="alert"]')!.textContent).toBe(refusal);
    await press(box("Size")!, "Escape");
    expect(dialog()).toBeNull();
    expect(items()).toHaveLength(1);
    expect(heldCount()).toBe(0);
  });
});

describe("an applique's extra settings", () => {
  const extras = (item: ObjectItem) => mount(createElement(AppliqueExtras, { item }));

  it("chooses what happens where a later shape covers the edge", async () => {
    extras(square);
    const choice = select("Where a later shape covers the edge");
    expect([...choice.options].map((o) => o.textContent)).toEqual(["Sew the border anyway", "Leave the border out there"]);
    expect(choice.value).toBe("keep");
    change(choice, "skip");
    await act(settled);
    expect((items()[0].params as { cover_under?: string }).cover_under).toBe("skip");
    // It belongs to this shape: new appliques don't start with it.
    expect(localStorage.getItem("ludd.prefs") ?? "").not.toContain("cover_under");
  });

  it("turns choosing open edges on and off, and says how many are open", async () => {
    useStore.setState({ selectedId: "a" });
    extras({ ...square, params: { open_edges: [1, 2] } } as ObjectItem);
    expect(host!.textContent).toContain("2 edges left unsewn");
    await click(button("Choose open edges"));
    expect(useOpenEdges.getState().id).toBe("a");
    expect(button("Choose open edges").getAttribute("aria-pressed")).toBe("true");
    await click(button("Choose open edges"));
    expect(useOpenEdges.getState().id).toBeNull();
  });

  it("a patch's base has no border to choose about", () => {
    extras({ ...square, params: { no_cover: true } } as ObjectItem);
    expect(select("Where a later shape covers the edge")).toBeNull();
    expect(host!.textContent).toContain("placed and tacked down only");
  });
});
