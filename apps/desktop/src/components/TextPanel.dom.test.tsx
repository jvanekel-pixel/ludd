// @vitest-environment jsdom
/** Lettering's "Letters sew" setting (P8-C3). */
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";

vi.mock("@tauri-apps/plugin-dialog", () => ({ save: async () => null, open: async () => null, message: async () => "Cancel" }));
vi.mock("@tauri-apps/api/path", () => ({ resolveResource: async (p: string) => p }));

import "../cmd";
import { whenIdle } from "../actions";
import { newDoc } from "../design/layout";
import type { TextItem } from "../design/types";
import { useStore } from "../store";
import { SelectedText } from "./TextPanel";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const thread = { color: "#000000", name: "", brand: "", catalog: "" };
const text = { id: "t", kind: "text", text: "CAPS", font: { path: "f.ttf", index: 0, family: "F", style: "Regular" }, size_mm: 10, spacing_mm: 0,
  style: "satin", shape: { type: "line" }, monogram: false, thread, transform: { x: 0, y: 0, rotate: 0, scale_x: 1, scale_y: 1, flip_x: false, flip_y: false },
  threads: [], ops: [], letters: { "0": { start_mm: [1, 2] } } } as unknown as TextItem;

let root: Root | null = null;
let host: HTMLElement | null = null;

afterEach(() => {
  act(() => root?.unmount());
  host?.remove();
  root = host = null;
});

const current = () => useStore.getState().history.present!.layout.items[0] as TextItem;

function Panel() {
  const item = useStore((s) => s.history.present!.layout.items[0]) as TextItem;
  return <SelectedText item={item} info={{ id: "t", name: "CAPS", kind: "text", center_mm: [0, 0], bounds_mm: null, source_size_mm: null }} sel="text" />;
}

function show(item: TextItem) {
  const doc = { layout: { ...newDoc().layout, items: [item] }, images: [] };
  const engine = { call: vi.fn(async () => ({ path: "", name: "x", format: "ludd", threads: [], blocks: [], records: { x: [], y: [], kind: [] }, info: {} })) };
  useStore.setState({ history: { past: [], present: doc, future: [] }, savedDoc: doc, selectedId: "t", extraIds: [], design: null, engine: engine as never, fonts: [] });
  host = document.createElement("div");
  document.body.append(host);
  root = createRoot(host);
  act(() => root!.render(<Panel />));
  const more = [...host.querySelectorAll<HTMLButtonElement>("button.acc-sub-head")].find((b) => b.textContent === "More options")!;
  if (more.getAttribute("aria-expanded") !== "true") act(() => more.click());
}

const select = () => host!.querySelector<HTMLSelectElement>('select[aria-label="Letters sew"]')!;
const choose = async (value: string) => {
  await act(async () => {
    select().value = value;
    select().dispatchEvent(new Event("change", { bubbles: true }));
    await whenIdle();
  });
};

describe("Letters sew", () => {
  it("writes sew_order, keeps the letters' dots, and takes it out again", async () => {
    show(text);
    expect([...select().options].map((o) => o.textContent)).toEqual(["Left to right", "From the middle out"]);
    expect(select().value).toBe("normal");
    await choose("center_out");
    expect(current().sew_order).toBe("center_out");
    expect(current().letters).toEqual({ "0": { start_mm: [1, 2] } });
    await choose("normal");
    expect("sew_order" in JSON.parse(JSON.stringify(current()))).toBe(false);
  });

  it("calls the usual order what it is for stacked letters", () => {
    show({ ...text, vertical: true });
    expect(select().options[0].textContent).toBe("Top to bottom");
  });
});
