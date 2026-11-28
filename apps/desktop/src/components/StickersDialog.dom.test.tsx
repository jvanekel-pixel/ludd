// @vitest-environment jsdom
/** "Print positioning stickers" (P8-C2): this design's one sticker, or one per hooping, printed
 *  with the sheet that says where each goes. */
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("@tauri-apps/plugin-dialog", () => ({ save: async () => null, open: async () => null, message: async () => "Cancel" }));
vi.mock("@tauri-apps/api/path", () => ({ resolveResource: async (p: string) => p }));

import "../cmd";
import { command } from "../actions";
import { newDoc } from "../design/layout";
import type { Design, Hoop, Machine } from "../design/types";
import { DialogHost } from "../dialogs";
import { lastSplit } from "../feat/stickers";
import { useStore } from "../store";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

beforeAll(() => {
  HTMLDialogElement.prototype.showModal = function (this: HTMLDialogElement) {
    this.open = true;
  };
  HTMLDialogElement.prototype.close = function (this: HTMLDialogElement) {
    if (!this.open) return;
    this.open = false;
    this.dispatchEvent(new Event("close"));
  };
});

const HOOP: Hoop = { id: "4x4", name: "4x4", width_mm: 100, height_mm: 100 };
const MACHINE: Machine = {
  id: "pe", name: "PE550D", brand: "Brother", formats: ["pes"], needles: 1, hoops: [HOOP],
  cuts: "color_change", max_stitch_mm: null, max_stitches: null, max_colors: null, speed_spm: 650, notes: "", builtin: true,
};

function design(width: number): Design {
  return {
    path: "", name: "Banner", format: "ludd", threads: [{ color: "#ff0000", name: "", brand: "", catalog: "" }],
    blocks: [{ thread: 0, start: 0, end: 2 }], records: { x: [0, width], y: [0, 40], kind: [0, 0] },
    info: { stitches: 2, jumps: 0, trims: 0, stops: 0, color_changes: 0, colors: 1, width_mm: width, height_mm: 40, bounds_mm: [0, 0, width, 40] },
  };
}

const asked: { method: string; params: Record<string, unknown> }[] = [];
const engine = {
  async call<T>(method: string, params: Record<string, unknown> = {}): Promise<T> {
    asked.push({ method, params });
    return { cols: 2, rows: 1, sections: [
      { index: 0, window_mm: [-9, -29, 89, 69], stitches: 1, colors: 1, marks: [], center_mm: [40, 20] },
      { index: 1, window_mm: [71, -29, 169, 69], stitches: 1, colors: 1, marks: [], center_mm: [104, 20] },
    ] } as T;
  },
};

let root: Root | null = null;
let host: HTMLElement | null = null;
const printed: string[] = [];

beforeEach(() => {
  vi.useFakeTimers();
  asked.length = 0;
  printed.length = 0;
  const append = document.body.appendChild.bind(document.body);
  vi.spyOn(document.body, "appendChild").mockImplementation(<T extends Node>(node: T): T => {
    if (node instanceof HTMLIFrameElement) printed.push(node.srcdoc);
    return append(node) as T;
  });
});

afterEach(() => {
  act(() => useStore.getState().setDialog(null));
  act(() => root?.unmount());
  host?.remove();
  root = host = null;
  vi.restoreAllMocks();
  vi.useRealTimers();
});

async function show(width: number) {
  const doc = { layout: { ...newDoc().layout, items: [{ id: "a" } as never] }, images: [] };
  useStore.setState({ history: { past: [], present: doc, future: [] }, savedDoc: doc, design: design(width), machines: [MACHINE], machineId: "pe", hoopId: "4x4", engine: engine as never });
  host = document.createElement("div");
  document.body.append(host);
  root = createRoot(host);
  await act(async () => root!.render(<DialogHost />));
  await act(async () => {
    command("file.printStickers").run();
    await vi.advanceTimersByTimeAsync(10);
  });
}

const radio = (label: string) => [...host!.querySelectorAll("label")].find((l) => l.textContent?.includes(label))!.querySelector("input")!;
const button = (label: string) => [...host!.querySelectorAll("button")].find((b) => b.textContent === label)!;
const wait = () => act(async () => void (await vi.advanceTimersByTimeAsync(400)));
const click = async (el: HTMLElement) => {
  await act(async () => {
    el.click();
    await vi.advanceTimersByTimeAsync(400);
  });
};

describe("Print positioning stickers", () => {
  it("prints one sticker for the design, at the size chosen", async () => {
    await show(60);
    expect(radio("Each hooping").disabled).toBe(true); // it fits the hoop: one hooping
    const size = host!.querySelector("select")!;
    await act(async () => {
      size.value = "25";
      size.dispatchEvent(new Event("change", { bubbles: true }));
    });
    await click(button("Print"));
    expect(printed).toHaveLength(1);
    expect(printed[0].match(/class="sticker"/g)).toHaveLength(1);
    expect(printed[0]).toContain('r="12.5"');
    expect(asked).toEqual([]);
    expect(useStore.getState().dialog).toBeNull();
  });

  it("prints a sticker for each hooping, with its distance from the first", async () => {
    lastSplit.overlap_mm = 14;
    await show(150);
    expect(radio("Each hooping").disabled).toBe(false);
    await click(radio("Each hooping"));
    await wait();
    expect(asked.map((a) => a.method)).toEqual(["layout.split_plan"]);
    expect(asked[0].params.overlap_mm).toBe(14); // as the last split save had it
    await click(button("Print"));
    expect(printed[0]).toContain("Hooping 2: 64.0 mm right, 0.0 mm down");
    expect(printed[0].match(/class="sticker"/g)).toHaveLength(2);
    lastSplit.overlap_mm = 10;
  });
});
