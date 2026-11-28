/** A multi-position hoop's fields drawn on the hoop (P8-C1). */
import type { Graphics } from "pixi.js";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { Machine } from "../design/types";
import { useStore } from "../store";
import { drawOverlays, type CanvasCtx } from "./hooks";
import { tooBigForOneField } from "./hoopPositions";

const positions = [-36, 0, 36].map((y, k) => ({ id: "abc"[k], name: ["Top", "Middle", "Bottom"][k], x_mm: 0, y_mm: y, width_mm: 100, height_mm: 100 }));
const multi = { id: "multi", name: "Multi", width_mm: 100, height_mm: 172, positions };
const machine = { id: "pe", name: "PE", brand: "", formats: ["pes"], needles: 1, hoops: [{ id: "4x4", name: "4x4", width_mm: 100, height_mm: 100 }, multi], cuts: "color_change", max_stitch_mm: null, max_stitches: null, max_colors: null, notes: "", builtin: true } as Machine;

function draw() {
  const rects: number[][] = [];
  const g = { rect: (...a: number[]) => (rects.push(a), g), stroke: () => g, moveTo: () => g, lineTo: () => g } as unknown as Graphics;
  const redraw = vi.fn();
  const ctx: CanvasCtx = { toMm: () => [0, 0], pxMm: () => 0.1, redraw };
  drawOverlays(g, 0.1, ctx);
  return { rects, redraw };
}

beforeEach(() => useStore.setState({ machines: [machine], machineId: "pe", hoopId: "multi", showHoop: true }));

describe("the hoop's positions on the canvas", () => {
  it("outlines each position's field on the hoop, while the hoop shows", () => {
    expect(draw().rects).toEqual([[-50, -86, 100, 100], [-50, -50, 100, 100], [-50, -14, 100, 100]]);
    useStore.setState({ showHoop: false });
    expect(draw().rects).toEqual([]);
    useStore.setState({ showHoop: true, hoopId: "4x4" });
    expect(draw().rects).toEqual([]);
  });

  it("redraws when the hoop changes, which the canvas doesn't do for overlays by itself", () => {
    const { redraw } = draw();
    useStore.setState({ hoopId: "4x4" });
    expect(redraw).toHaveBeenCalledTimes(1);
    useStore.setState({ showHoop: false });
    expect(redraw).toHaveBeenCalledTimes(2);
    useStore.setState({ units: "in" });
    expect(redraw).toHaveBeenCalledTimes(2);
  });

  it("a design is too big for one position only when it fits none, turned or not", () => {
    expect(tooBigForOneField({ width_mm: 100, height_mm: 100 }, multi)).toBe(false);
    expect(tooBigForOneField({ width_mm: 100.2, height_mm: 90 }, multi)).toBe(true);
    expect(tooBigForOneField({ width_mm: 90, height_mm: 170 }, multi)).toBe(true);
    const wide = { ...multi, positions: [{ ...positions[0], height_mm: 60 }] };
    expect(tooBigForOneField({ width_mm: 55, height_mm: 90 }, wide)).toBe(false); // turned on the machine
    expect(tooBigForOneField({ width_mm: 90, height_mm: 170 }, { ...multi, positions: undefined })).toBe(false);
  });
});
