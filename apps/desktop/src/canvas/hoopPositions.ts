/**
 * Hoops with positions (P8-C1), which the machine moves between fixed fields without re-hooping:
 * whether a design needs them, and the fields outlined on the hoop (registered when the app
 * loads: cmd/production.ts imports this file).
 */
import { hoopFit } from "../design/machine";
import type { DesignInfo, Hoop } from "../design/types";
import { selectHoop, useStore } from "../store";
import { registerOverlay, type CanvasCtx } from "./hooks";

/** Whether the design, as it sews, is too big for every one of the hoop's positions, turned or
 *  not: then it's saved one file per position. */
export function tooBigForOneField(info: Pick<DesignInfo, "width_mm" | "height_mm">, hoop: Hoop): boolean {
  return !!hoop.positions?.length && hoop.positions.every((p) => hoopFit(info, p) === "too_big");
}

/** As the export window numbers them (components/ExportDialog.tsx and the canvas's split preview). */
const FIELD_COLORS = [0x2b7bd6, 0xe0218a, 0x2f8f4e, 0xe08a00];

let canvas: CanvasCtx | null = null; // kept, to draw again when only the hoop changes

registerOverlay({
  id: "hoop-positions",
  draw(g, px, ctx) {
    canvas = ctx;
    const s = useStore.getState();
    const hoop = selectHoop(s);
    if (!s.showHoop || !hoop?.positions) return;
    hoop.positions.forEach((p, k) => {
      const color = FIELD_COLORS[k % FIELD_COLORS.length];
      g.rect(p.x_mm - p.width_mm / 2, p.y_mm - p.height_mm / 2, p.width_mm, p.height_mm).stroke({ width: px, color, alpha: 0.65 });
      const m = 3 * px;
      g.moveTo(p.x_mm - m, p.y_mm).lineTo(p.x_mm + m, p.y_mm).moveTo(p.x_mm, p.y_mm - m).lineTo(p.x_mm, p.y_mm + m).stroke({ width: px, color, alpha: 0.8 });
    });
  },
});

// The canvas draws overlays again for the design, not when only the hoop changes.
useStore.subscribe((s, before) => {
  if (selectHoop(s) !== selectHoop(before) || s.showHoop !== before.showHoop) canvas?.redraw();
});
