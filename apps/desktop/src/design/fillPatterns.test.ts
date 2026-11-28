import { describe, expect, it } from "vitest";
import { fillPatternDef, fixedFillEnd, hasDirectionDots } from "./fillPatterns";

/** The six patterns of 1.0.1: what the canvas does for them must not change. */
const SIX = ["tatami", "gradient", "wave", "contour", "stipple", "cross"];

describe("fill pattern descriptors", () => {
  it("fillPatternDef falls back to tatami", () => {
    expect(fillPatternDef("nope").id).toBe("tatami");
    expect(fillPatternDef(undefined).id).toBe("tatami");
    expect(fillPatternDef("wave").id).toBe("wave");
  });

  it("contour, stipple and cross-stitch end where their pattern does", () => {
    expect(SIX.filter(fixedFillEnd)).toEqual(["contour", "stipple", "cross"]);
    expect(fixedFillEnd(undefined)).toBe(false);
  });

  it("direction dots show for the same patterns as before", () => {
    expect(SIX.filter(hasDirectionDots)).toEqual(["tatami", "gradient", "wave", "cross"]);
    expect(hasDirectionDots(undefined)).toBe(true);
    expect(hasDirectionDots("nope")).toBe(true);
  });

  it("Lace shows Cell size and the lattice choice", () => {
    const lace = fillPatternDef("lace");
    expect(lace).toMatchObject({ id: "lace", label: "Lace", open: true, noSpacing: true, maxStitch: 2.5, summary: "label" });
    expect(lace.fields).toHaveLength(1);
    expect(lace.fields[0]).toMatchObject({ key: "lace_mm", label: "Cell size", def: 3, min: 1.5, max: 8, step: 0.5, digits: 1, suffix: "mm" });
    expect(lace.choices).toHaveLength(1);
    expect(lace.choices![0]).toMatchObject({ key: "lace_lattice", label: "Lattice", def: "grid" });
    expect(lace.choices![0].options.map((o) => o.id)).toEqual(["grid", "diamonds", "honeycomb"]);
    expect(lace.hint).toBe("For freestanding lace, set Stitching on to Wash-away stabilizer and add a satin border (Shift+B).");
    // Its lines are fixed: no end to drag and no direction dots.
    expect(fixedFillEnd("lace")).toBe(true);
    expect(hasDirectionDots("lace")).toBe(false);
  });

  it("spiral has Ring spacing 1.5 (0.4 to 6)", () => {
    const spiral = fillPatternDef("spiral");
    expect(spiral).toMatchObject({ id: "spiral", label: "Spiral", open: true, noSpacing: true, maxStitch: 4, summary: "label" });
    expect(spiral.noLength).toBeFalsy();
    expect(spiral.fields).toHaveLength(1);
    expect(spiral.fields[0]).toMatchObject({ key: "spiral_mm", label: "Ring spacing", def: 1.5, min: 0.4, max: 6, step: 0.1, digits: 1, suffix: "mm" });
    // An open pattern: its end can't be moved, and it has no rows to point the direction dots along.
    expect(fixedFillEnd("spiral")).toBe(true);
    expect(hasDirectionDots("spiral")).toBe(false);
  });
});
