/**
 * Choosing an applique's open edges (P8-B3). While it's on ("Choose open edges" in the panel), a
 * click on an edge of the shape leaves it unsewn, or sews it again; a selected applique's open
 * edges are always drawn dashed. Esc, selecting something else or another tool ends it. Registered
 * when the app loads (cmd/specialty.ts imports this file).
 */
import { create } from "zustand";
import { currentLayout, editObject, info } from "../actions";
import { distToSegment, type Pt } from "../design/paths";
import type { ObjectItem, PathNode } from "../design/types";
import { holdEscape } from "../escape";
import { openEdgesOf, withOpenEdges } from "../feat/applique";
import { endStitchEdit } from "../features";
import { selectCanvasDark, useStore } from "../store";
import { registerCanvasTool, registerOverlay, type CanvasCtx } from "./hooks";

type Applique = ObjectItem & { kind: "applique" };

/** How near an edge a click counts, and how the open ones are dashed, in screen pixels. */
const NEAR_PX = 8;
const DASH_PX = 6;
const GAP_PX = 4;
/** Samples along one curved edge (as design/paths.ts flatten). */
const STEP_MM = 0.25;
const MOST_SAMPLES = 96;

/** The applique whose open edges are being chosen (null: none). */
export const useOpenEdges = create<{ id: string | null }>(() => ({ id: null }));

let release: (() => void) | null = null;
/** What the canvas drew with last, to ask it to draw again. */
let canvas: CanvasCtx | null = null;

function applique(id: string | null): Applique | null {
  const it = id ? currentLayout()?.items.find((x) => x.id === id) : undefined;
  return it?.kind === "applique" ? it : null;
}

/** A closed outline's edge from point `i` to the next one, as a line (the curve rule of
 *  design/paths.ts flatten). */
export function edgePoints(nodes: readonly PathNode[], i: number): Pt[] {
  const n = nodes.length;
  const at = (k: number): Pt => [nodes[(k + n) % n][0], nodes[(k + n) % n][1]];
  const tangent = (k: number): Pt =>
    nodes[(k + n) % n][2] !== "s" ? [0, 0] : [(at(k + 1)[0] - at(k - 1)[0]) / 2, (at(k + 1)[1] - at(k - 1)[1]) / 2];
  const [p0, p1, t0, t1] = [at(i), at(i + 1), tangent(i), tangent(i + 1)];
  if ((!t0[0] && !t0[1] && !t1[0] && !t1[1]) || nodes[(i + 1) % n][2] === "l") return [p0, p1];
  const c1: Pt = [p0[0] + t0[0] / 3, p0[1] + t0[1] / 3];
  const c2: Pt = [p1[0] - t1[0] / 3, p1[1] - t1[1] / 3];
  const length = Math.hypot(c1[0] - p0[0], c1[1] - p0[1]) + Math.hypot(c2[0] - c1[0], c2[1] - c1[1]) + Math.hypot(p1[0] - c2[0], p1[1] - c2[1]);
  const k = Math.max(2, Math.min(MOST_SAMPLES, Math.ceil(length / STEP_MM)));
  return Array.from({ length: k + 1 }, (_, s) => {
    const t = s / k;
    const u = 1 - t;
    return [0, 1].map((d) => u * u * u * p0[d] + 3 * u * u * t * c1[d] + 3 * u * t * t * c2[d] + t * t * t * p1[d]) as Pt;
  });
}

/** The outline edge nearest `p`, if it is within `reach` mm (of equally near ones, the first). */
export function segmentAt(nodes: readonly PathNode[], p: Pt, reach: number): number | null {
  let best: { edge: number; d: number } | null = null;
  for (let i = 0; i < nodes.length; i++) {
    const line = edgePoints(nodes, i);
    for (let k = 0; k + 1 < line.length; k++) {
      const d = distToSegment(p, line[k], line[k + 1]);
      if (d <= reach && (!best || d < best.d)) best = { edge: i, d };
    }
  }
  return best?.edge ?? null;
}

/** Leave edge `edge` of an applique unsewn, or sew it again. One edge always stays sewn. */
export function toggleOpenEdge(id: string, edge: number): Promise<boolean> {
  const o = applique(id);
  if (!o) return Promise.resolve(false);
  const open = openEdgesOf(o);
  const next = open.includes(edge) ? open.filter((e) => e !== edge) : [...open, edge].sort((a, b) => a - b);
  if (next.length >= o.geometry.outline.length) {
    info("Keep at least one edge sewn.");
    return Promise.resolve(false);
  }
  return editObject(id, (x) => ({ ...x, params: withOpenEdges(x.params, next) }) as ObjectItem);
}

const swallowDoubleClick = (e: Event) => {
  // A double-click on the design puts a point on the outline: not while edges are being chosen.
  if ((e.target as Element | null)?.closest?.(".stitch-canvas")) e.stopPropagation();
};
/** The window, if there is one (the tests run without it). */
const page = (): Window | null => (typeof window === "undefined" ? null : window);

export function stopOpenEdges(): void {
  if (!useOpenEdges.getState().id) return;
  useOpenEdges.setState({ id: null });
  release?.();
  release = null;
  page()?.removeEventListener("dblclick", swallowDoubleClick, true);
  canvas?.redraw();
}

export function startOpenEdges(id: string): void {
  if (!applique(id)) return;
  stopOpenEdges();
  // One mode at a time: the canvas gives clicks to just one.
  const s = useStore.getState();
  s.setKnife(null);
  if (s.stitchEdit) endStitchEdit();
  s.setRuler(null);
  s.setAngleFor(null);
  s.setMeasure(null);
  if (s.tool !== "select") s.setTool("select");
  if (useStore.getState().selectedId !== id) s.select(id);
  useOpenEdges.setState({ id });
  release = holdEscape(stopOpenEdges);
  page()?.addEventListener("dblclick", swallowDoubleClick, true);
  canvas?.redraw();
  info("Click an edge of the shape to leave it unsewn, or to sew it again. Press Esc when you're done.");
}

// Whatever else takes over (another selection or tool, another mode, the shape gone) ends it.
useStore.subscribe((s) => {
  const id = useOpenEdges.getState().id;
  if (id && (s.selectedId !== id || s.tool !== "select" || s.pen || s.knife || s.stitchEdit || s.ruler || s.angleFor || s.measure || !applique(id)))
    stopOpenEdges();
});

registerCanvasTool({
  id: "open-edges",
  cursor: "pointer",
  active: () => useOpenEdges.getState().id !== null,
  down(p, e, ctx) {
    const o = applique(useOpenEdges.getState().id);
    if (!o || e.button !== 0) return false;
    const edge = segmentAt(o.geometry.outline, p, NEAR_PX * ctx.pxMm());
    if (edge === null) return false; // away from the edges: the canvas's own click
    void toggleOpenEdge(o.id, edge).then(() => ctx.redraw());
    return true;
  },
});

/** A line drawn dashed, the dashes running on through its corners. */
function dashed(g: { moveTo(x: number, y: number): unknown; lineTo(x: number, y: number): unknown }, line: Pt[], px: number): void {
  const [dash, gap] = [DASH_PX * px, GAP_PX * px];
  let into = 0; // how far into the current dash and gap
  for (let k = 0; k + 1 < line.length; k++) {
    const [a, b] = [line[k], line[k + 1]];
    const length = Math.hypot(b[0] - a[0], b[1] - a[1]);
    const point = (d: number): Pt => [a[0] + ((b[0] - a[0]) * d) / length, a[1] + ((b[1] - a[1]) * d) / length];
    for (let d = 0; d < length - 1e-9; ) {
      const on = into < dash;
      const step = Math.min((on ? dash : dash + gap) - into, length - d);
      if (on) {
        g.moveTo(...point(d));
        g.lineTo(...point(d + step));
      }
      d += step;
      into = (into + step) % (dash + gap);
    }
  }
}

registerOverlay({
  id: "open-edges",
  draw(g, px, ctx) {
    canvas = ctx;
    const s = useStore.getState();
    const choosing = useOpenEdges.getState().id;
    const o = applique(choosing ?? (s.tool === "select" && !s.pen ? s.selectedId : null));
    if (!o) return;
    const open = new Set(openEdgesOf(o));
    if (!choosing && !open.size) return;
    const color = selectCanvasDark(s) ? 0xc8ff2e : 0x4f7300;
    const edges = o.geometry.outline.map((_, i) => edgePoints(o.geometry.outline, i));
    if (choosing) {
      // While choosing, the edges that will be sewn show too.
      for (const line of edges.filter((_, i) => !open.has(i))) {
        g.moveTo(...line[0]);
        for (const q of line.slice(1)) g.lineTo(...q);
      }
      if (open.size < edges.length) g.stroke({ width: 3 * px, color, alpha: 0.5 });
    }
    if (!open.size) return;
    for (const i of open) if (edges[i]) dashed(g, edges[i], px);
    g.stroke({ width: 2 * px, color: 0xd9381e, alpha: 1 });
  },
});
