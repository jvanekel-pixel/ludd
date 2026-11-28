/**
 * Make a patch (Alt+Shift+C): the engine's patch.build makes ordinary shapes, a base (an applique
 * with no border, or a fill) and an edge that sews last. They're added in one undo step, grouped,
 * the base first in the sewing order (so anything already drawn on the patch sews on top of it) and
 * the edge last. components/PatchDialog.tsx asks for the sizes.
 */
import { closedLoop, commit, currentLayout, engine, info, newProject } from "../actions";
import { IDENTITY, itemLabel, newId, objectCenter } from "../design/layout";
import { flatten, nodeBounds } from "../design/paths";
import { isObject, type Hoop, type ObjectItem, type PathNode, type Transform } from "../design/types";
import { useStore } from "../store";

export type PatchShape = "circle" | "ellipse" | "rectangle" | "roundedRect" | "shield" | "outline";
export type PatchBase = "fabric" | "thread";
export type PatchSpec = { shape: PatchShape; width_mm: number; height_mm: number; border_mm: number; base: PatchBase };

/** The standard patch (the engine's own defaults). */
export const PATCH: PatchSpec = { shape: "circle", width_mm: 60, height_mm: 60, border_mm: 3.5, base: "fabric" };

/** The edge reaches this far past its width, half each side (the engine's least edge pad). */
const EDGE_PAD_MM = 0.3;
/** The room the patch should leave in the hoop. */
const HOOP_SPARE_MM = 3;

/** Open the Make a patch window. */
export function openPatch(): void {
  if (!useStore.getState().engine) return info("LUDD's engine is still starting. Try again in a moment.");
  useStore.getState().setDialog("patch");
}

/** A point of a shape as the engine shows it (its transform, about the middle of its points). */
function shown(t: Transform, [cx, cy]: [number, number]): (n: PathNode) => PathNode {
  const a = (t.rotate * Math.PI) / 180;
  const [ca, sa] = [Math.cos(a), Math.sin(a)];
  const round = (v: number) => Math.round(v * 1000) / 1000 + 0;
  return ([x, y, kind]) => {
    const px = (x - cx) * (t.flip_x ? -1 : 1) * t.scale_x;
    const py = (y - cy) * (t.flip_y ? -1 : 1) * t.scale_y;
    return [round(px * ca - py * sa + cx + t.x), round(px * sa + py * ca + cy + t.y), kind];
  };
}

/** The selected closed shape's outline as it sews, its size and its name; null unless exactly one
 *  closed shape (a fill, an applique, a closed line or satin ribbon) is selected. */
export function selectedOutline(): { nodes: PathNode[]; width_mm: number; height_mm: number; name: string } | null {
  const s = useStore.getState();
  const items = currentLayout()?.items ?? [];
  const i = items.findIndex((it) => it.id === s.selectedId);
  const o = items[i];
  if (!o || !isObject(o) || s.extraIds.length) return null;
  const outline =
    o.kind === "fill" || o.kind === "applique"
      ? o.geometry.outline
      : "nodes" in o.geometry
        ? closedLoop(o.geometry.nodes, !!(o.geometry as { closed?: boolean }).closed)
        : null;
  if (!outline || outline.length < 3) return null;
  const nodes = outline.map(shown(o.transform, objectCenter(o)));
  const b = nodeBounds([flatten(nodes, true).map(([x, y]) => [x, y, "c"] as PathNode)])!;
  const size = (v: number) => Math.round(v * 10) / 10;
  return { nodes, width_mm: size(b[2] - b[0]), height_mm: size(b[3] - b[1]), name: itemLabel(o, i) };
}

/** Why the patch (its edge and all) won't fit the hoop with 3 mm to spare, or null if it does. */
export function fitWarning(spec: PatchSpec, hoop: Pick<Hoop, "name" | "width_mm" | "height_mm"> | null): string | null {
  const tall = spec.shape === "circle" ? spec.width_mm : spec.height_mm;
  if (!hoop || !Number.isFinite(spec.width_mm + tall + spec.border_mm)) return null;
  const [w, h] = [spec.width_mm, tall].map((v) => Math.round((v + spec.border_mm + EDGE_PAD_MM) * 10) / 10);
  if (w + HOOP_SPARE_MM <= hoop.width_mm + 1e-9 && h + HOOP_SPARE_MM <= hoop.height_mm + 1e-9) return null;
  return `With its edge the patch is ${w} × ${h} mm: too big for the ${hoop.name} hoop (${hoop.width_mm} × ${hoop.height_mm} mm) with ${HOOP_SPARE_MM} mm to spare. Make it smaller, or choose a bigger hoop.`;
}

type Made = { objects: Pick<ObjectItem, "kind" | "geometry" | "params" | "name" | "sew_last">[]; warnings: string[] };

/** Ask the engine for a patch and add it. The engine's refusal is thrown; false means nothing was
 *  added. `wanted` is asked once the shapes arrive: the window may have been closed meanwhile. */
export async function addPatch(spec: PatchSpec, wanted: () => boolean = () => true): Promise<boolean> {
  const chosen = spec.shape === "outline" ? selectedOutline() : null;
  if (spec.shape === "outline" && !chosen) throw new Error("Select one closed shape (a fill, an applique or a closed line) first.");
  const params = { ...spec, height_mm: spec.shape === "circle" ? spec.width_mm : spec.height_mm, ...(chosen ? { outline: chosen.nodes } : {}) };
  const made = await engine().call<Made>("patch.build", params);
  if (!wanted()) return false;
  if (!useStore.getState().history.present) {
    await newProject(); // nothing to lose, so it asks nothing
    useStore.getState().notify(null);
  }
  const { drawThread } = useStore.getState();
  const group = `g${newId()}`;
  const shapes = made.objects.map(
    (o) => ({ ...o, id: newId(), thread: drawThread, group, transform: { ...IDENTITY }, threads: [], ops: [] }) as ObjectItem,
  );
  const layout = currentLayout()!;
  const items = [...shapes.filter((o) => !o.sew_last), ...layout.items, ...shapes.filter((o) => o.sew_last)];
  if (!(await commit({ ...layout, items }))) return false;
  useStore.getState().setTool("select");
  useStore.getState().setSelection(shapes[0].id, shapes.slice(1).map((o) => o.id));
  const said = [...made.warnings];
  if (chosen) said.push(`${chosen.name}, the shape the patch was made from, is still there: delete it if it was only the outline.`);
  if (said.length) info(said.join(" "));
  return true;
}
