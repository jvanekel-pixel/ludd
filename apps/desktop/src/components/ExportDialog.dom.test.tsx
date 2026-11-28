// @vitest-environment jsdom
/** "Save for machine" with a hoop that sews in positions (P8-C1): a design bigger than every
 *  position is only ever saved one file per position, and the window says so first. */
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

const saved = vi.hoisted(() => ({ path: "C:/out/Name.pes" }));
vi.mock("@tauri-apps/plugin-dialog", () => ({ save: async () => saved.path, open: async () => null, message: async () => "Cancel" }));
vi.mock("@tauri-apps/api/path", () => ({ resolveResource: async (p: string) => p }));

import { newDoc } from "../design/layout";
import type { Design, Machine, ObjectItem } from "../design/types";
import { useStore } from "../store";
import { ExportDialog } from "./ExportDialog";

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

const FIELDS = [["Top", -36], ["Middle", 0], ["Bottom", 36]] as const;
const MULTI = {
  id: "4x6.75-multi", name: "4×6.75 multi", width_mm: 100, height_mm: 172,
  positions: FIELDS.map(([name, y], k) => ({ id: "abc"[k], name, x_mm: 0, y_mm: y, width_mm: 100, height_mm: 100, rotate: 0 as const })),
};
const MACHINE: Machine = {
  id: "pe", name: "PE550D", brand: "Brother", formats: ["pes"], needles: 1,
  hoops: [{ id: "4x4", name: "4x4", width_mm: 100, height_mm: 100 }, MULTI],
  cuts: "color_change", max_stitch_mm: null, max_stitches: null, max_colors: null, speed_spm: 650, notes: "", builtin: true,
};

function design(width: number, height: number): Design {
  return {
    path: "", name: "Name", format: "ludd", threads: [], blocks: [], records: { x: [], y: [], kind: [] },
    info: { stitches: 10, jumps: 0, trims: 0, stops: 0, color_changes: 0, colors: 1, width_mm: width, height_mm: height, bounds_mm: [-width / 2, -height / 2, width / 2, height / 2] },
  };
}

const asked: { method: string; params: Record<string, unknown> }[] = [];
let planFails: string | null = null;
const allParts = () => FIELDS.map(([name, y]) => ({
  index: 0, name: name as string, window_mm: [-50, y - 50, 50, y + 50], stitches: 10, colors: 1, marks: [] as number[][], center_mm: [0, y], label: name as string,
}));
let planParts = allParts();

const engine = {
  async call<T>(method: string, params: Record<string, unknown> = {}): Promise<T> {
    asked.push({ method, params });
    if (method === "layout.preview_export") {
      return { stops_added: 0, warnings: [{ level: "warning", code: "hoop_positions", message: "one file can't sew all of it" }], info: design(90, 170).info } as T;
    }
    if (method === "layout.split_plan") {
      if (planFails) throw new Error(planFails);
      return { cols: 1, rows: planParts.length, positions: true, sections: planParts } as T;
    }
    if (method === "layout.export_split") {
      return { paths: planParts.map((s) => `C:/out/Name (${s.label}).pes`), positions: true, stops_added: 0 } as T;
    }
    return { path: saved.path, stops_added: 0, warnings: [] } as T;
  },
};

let root: Root | null = null;
let host: HTMLElement | null = null;

beforeEach(() => {
  vi.useFakeTimers();
  asked.length = 0;
  planFails = null;
  planParts = allParts();
});

afterEach(() => {
  act(() => root?.unmount());
  host?.remove();
  root = host = null;
  vi.useRealTimers();
  useStore.setState({ exportOpen: false, splitPreview: null, notice: null });
});

async function show(width: number, height: number, hoopId = "4x6.75-multi") {
  const d = newDoc();
  const item = { id: "a", kind: "fill", geometry: { outline: [] }, params: {}, thread: { color: "#000000", name: "", brand: "", catalog: "" },
    transform: { x: 0, y: 0, rotate: 0, scale_x: 1, scale_y: 1, flip_x: false, flip_y: false }, threads: [], ops: [] } as unknown as ObjectItem;
  const doc = { layout: { ...d.layout, items: [item] }, images: [] };
  useStore.setState({ history: { past: [], present: doc, future: [] }, savedDoc: doc, design: design(width, height), machines: [MACHINE], machineId: "pe", hoopId, engine: engine as never, exportOpen: true });
  host = document.createElement("div");
  document.body.append(host);
  root = createRoot(host);
  await act(async () => root!.render(<ExportDialog />));
  await act(async () => void (await vi.advanceTimersByTimeAsync(400)));
}

const text = () => host!.textContent ?? "";
const saveButton = () => [...host!.querySelectorAll("button")].find((b) => /Save…|Save anyway…/.test(b.textContent ?? ""))!;
const clickSave = async () => {
  await act(async () => {
    saveButton().click();
    await vi.advanceTimersByTimeAsync(50);
  });
};
const exports = () => asked.filter((a) => a.method === "layout.export" || a.method === "layout.export_split");

describe("Save for machine: a hoop with positions", () => {
  it("says it saves one file per position, lists them and saves them", async () => {
    await show(90, 170);
    expect(text()).toContain("This hoop sews in 3 positions. LUDD saves one file for each: attach the hoop at Top for the first");
    for (const name of ["Top", "Middle", "Bottom"]) expect(text()).toContain(`name (${name}).pes`);
    expect(text()).toContain("sews in 3 positions");
    expect(text()).not.toContain("Split it across hoopings");
    expect(text()).not.toContain("alignment crosses");
    expect(text()).not.toContain("Overlap between hoopings");
    expect(text()).not.toContain("one file can't sew all of it"); // saved by position: that doesn't apply
    expect(useStore.getState().splitPreview?.length).toBe(3);
    await clickSave();
    expect(exports().map((a) => a.method)).toEqual(["layout.export_split"]);
    expect((exports()[0].params.hoop as { positions: unknown[] }).positions).toHaveLength(3);
    expect(useStore.getState().notice?.text).toContain("3 files, one per position");
  });

  it("names the files as the engine will", async () => {
    planParts = planParts.slice(0, 2).map((s, k) => ({ ...s, label: ["Top", "Top 2"][k] }));
    await show(90, 120);
    expect(text()).toContain("This hoop sews in 3 positions. LUDD saves a file for each of the 2 this design needs: attach the hoop at Top for the first");
    expect(text()).toContain("name (Top 2).pes");
  });

  it("never saves one file for a design bigger than every position", async () => {
    planFails = "Part of the design is outside the hoop's positions. Move it or make it smaller.";
    await show(105, 170);
    expect(text()).toContain("Part of the design is outside the hoop's positions. Move it or make it smaller.");
    expect(saveButton().disabled).toBe(true);
    await clickSave();
    expect(exports()).toEqual([]);
  });

  it("saves a design that fits one position as one file, as usual", async () => {
    await show(90, 90);
    expect(text()).toContain("Fits the 4×6.75 multi hoop");
    expect(text()).not.toContain("positions. LUDD saves");
    expect(asked.some((a) => a.method === "layout.split_plan")).toBe(false);
    await clickSave();
    expect(exports().map((a) => a.method)).toEqual(["layout.export"]);
  });
});
