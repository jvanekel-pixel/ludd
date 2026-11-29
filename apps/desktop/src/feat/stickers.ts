/** Positioning stickers (Ctrl+Alt+K): crosshair stickers and a sheet showing where each
 *  hooping's center goes. */
import { tooBigForOneField } from "../canvas/hoopPositions";
import { hoopFit } from "../design/machine";
import type { DesignInfo, Hoop } from "../design/types";
import { useStore } from "../store";

/** The overlap between hoopings the last split save used, so stickers match those files. */
export const lastSplit = { overlap_mm: 10 };

/** Whether "Save for machine" saves this design as several files: it's too big for the hoop, or,
 *  in a hoop with positions, for every position. */
export function savesInParts(info: Pick<DesignInfo, "width_mm" | "height_mm">, hoop: Hoop): boolean {
  return hoop.positions ? tooBigForOneField(info, hoop) : hoopFit(info, hoop) === "too_big";
}

/** Open the positioning stickers window. */
export function openStickers(): void {
  useStore.getState().setDialog("stickers");
}
