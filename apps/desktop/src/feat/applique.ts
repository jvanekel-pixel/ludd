/**
 * Applique sets (Alt+Shift+Q): the selected closed shapes become appliques that share two stops,
 * sewn next to each other (P8-B1). And open edges (P8-B3): an open line becomes an applique whose
 * closing edge is left unsewn, and the numbers of open edges follow points put in or taken out.
 *
 * actions.ts imports the renumbering from here: nothing here may call actions.ts while it loads.
 */
import { closedLoop, commit, currentLayout, defaultsFor, info, selectionIds } from "../actions";
import { branchOf, inBranch, inSet, setOf, unitOf } from "../design/branches";
import { itemLabel, newId } from "../design/layout";
import type { LayoutItem, ObjectItem, PathNode, Thread } from "../design/types";
import { useStore } from "../store";

// ---------------------------------------------------------------- open edges: their numbers

const tidy = (edges: number[]) => [...new Set(edges)].sort((a, b) => a - b);

/** The open edges once a point is put into edge `at` (it splits it): the later numbers move on,
 *  and an open edge stays open on both halves. */
export function openAfterInsert(open: readonly number[], at: number): number[] {
  const out = open.map((s) => (s > at ? s + 1 : s));
  if (open.includes(at)) out.push(at + 1);
  return tidy(out);
}

/** The open edges once point `k` of an outline of `n` points is removed: the edges either side of
 *  it become one, left open only if both were (so no edge that was to be sewn is left bare). */
export function openAfterDelete(open: readonly number[], k: number, n: number): number[] {
  const before = (k - 1 + n) % n;
  const out = open.filter((s) => s !== k && s !== before).map((s) => (s > k ? s - 1 : s));
  if (open.includes(k) && open.includes(before)) out.push(before > k ? before - 1 : before);
  return tidy(out);
}

/** The open edges once the pen redraws an outline from `before` to `after` (Add points, K): edges
 *  between points it left alone stay as they were; if every old point is still there, an open
 *  closing edge stays open on each new part of it; whatever was redrawn is sewn. */
export function openAfterRedraw(open: readonly number[], before: readonly PathNode[], after: readonly PathNode[]): number[] {
  let same = 0;
  while (same < before.length && same < after.length && before[same][0] === after[same][0] && before[same][1] === after[same][1]) same++;
  const kept = open.filter((s) => s < same - 1);
  const closing = before.length - 1;
  if (same === before.length && open.includes(closing)) for (let s = closing; s < after.length; s++) kept.push(s);
  return tidy(kept);
}

/** A shape's settings with these open edges (none: the setting goes). */
export function withOpenEdges<T extends object>(params: T, open: readonly number[]): T {
  const { open_edges: _old, ...rest } = params as Record<string, unknown>;
  return (open.length ? { ...rest, open_edges: [...open] } : rest) as T;
}

/** The open edges an applique has, if any. */
export const openEdgesOf = (it: LayoutItem): number[] => (it.kind === "applique" ? (it.params.open_edges ?? []) : []);

/** An applique after an edit to its outline, its open edges renumbered by `renumber`. */
export function renumbered(o: ObjectItem, renumber: (open: number[]) => number[]): ObjectItem {
  const open = openEdgesOf(o);
  return open.length ? ({ ...o, params: withOpenEdges(o.params, renumber(open)) } as ObjectItem) : o;
}

// ---------------------------------------------------------------- the command

/** `it` as an applique (the conversion "Stitch as" makes; an applique is one already), or null if
 *  it can't be one. An open line's ends are joined by a straight edge, left open (`opened`). */
export function asApplique(it: LayoutItem): { item: ObjectItem; opened: boolean } | null {
  if (it.kind === "applique") return { item: it, opened: false };
  const make = (o: ObjectItem, outline: PathNode[], holes?: PathNode[][], open?: number[]) =>
    ({ ...o, kind: "applique", geometry: { outline, ...(holes ? { holes } : {}) }, params: { ...defaultsFor("applique"), ...(open ? { open_edges: open } : {}) } }) as ObjectItem;
  if (it.kind === "fill") return { item: make(it, it.geometry.outline, it.geometry.holes), opened: false };
  if (it.kind !== "run") return null;
  const nodes = it.geometry.nodes;
  const loop = closedLoop(nodes, !!it.geometry.closed);
  if (loop) return { item: make(it, loop), opened: false };
  if (nodes.length < 3) return null;
  const n = nodes.length;
  // The first point comes straight in, so the edge back to the start is straight, and a last curve
  // point is made sharp, so the line keeps its shape up to it.
  const outline = nodes.map((p, i) => [p[0], p[1], i === 0 ? "l" : i === n - 1 && p[2] === "s" ? "c" : p[2]] as PathNode);
  return { item: make(it, outline, undefined, [n - 1]), opened: true };
}

/** The items with those in `ids` next to each other, at the place of the first, never between two
 *  shapes of one branch or applique set (after all of it). */
export function togetherAt(items: readonly LayoutItem[], ids: ReadonlySet<string>): LayoutItem[] {
  const first = items.findIndex((it) => ids.has(it.id));
  const chosen = items.filter((it) => ids.has(it.id));
  const rest = items.filter((it) => !ids.has(it.id));
  let at = Math.max(0, first);
  const same = (a: LayoutItem, b: LayoutItem) => unitOf(a) !== undefined && unitOf(a) === unitOf(b);
  while (at > 0 && at < rest.length && same(rest[at - 1], rest[at])) at++;
  return [...rest.slice(0, at), ...chosen, ...rest.slice(at)];
}

/** The thread a shape sews in, as the engine tells threads apart. */
function threadKey(it: ObjectItem): string {
  const t: Partial<Thread> = it.threads?.[0] ?? it.thread;
  return [t.color?.toLowerCase(), t.brand?.toLowerCase(), t.catalog || t.name?.toLowerCase()].join("|");
}

/** Names as a sentence lists them: "A", "A and B", "A, B and C". */
export const listed = (names: string[]) => (names.length < 2 ? names.join("") : `${names.slice(0, -1).join(", ")} and ${names.at(-1)}`);
const those = (names: string[], one: string, many: string) => (names.length === 1 ? one : many);

/** Whether the shapes `ids` are already one whole applique set, side by side. */
function alreadyOneSet(items: readonly LayoutItem[], ids: string[]): boolean {
  const set = ids.map((id) => setOf(items.find((it) => it.id === id)!));
  if (!set[0] || set.some((s) => s !== set[0])) return false;
  const spots = items.flatMap((it, i) => (setOf(it) === set[0] ? [i] : []));
  return spots.length === ids.length && spots.at(-1)! - spots[0] === spots.length - 1;
}

/** Make an applique (or one applique set) from the selected closed shapes, in one undo step. */
export async function appliqueFromSelection(): Promise<void> {
  const layout = currentLayout();
  if (!layout) return;
  const chosen = new Set(selectionIds());
  const made = new Map<string, ObjectItem>();
  const left: string[] = []; // what can't be an applique
  const unbranched: string[] = [];
  const opened: string[] = [];
  let before = "";
  layout.items.forEach((it, i) => {
    if (!chosen.has(it.id)) return;
    const r = asApplique(it);
    if (!r) return void left.push(itemLabel(it, i));
    before = itemLabel(it, i);
    const name = itemLabel(r.item, i);
    if (branchOf(it)) unbranched.push(name);
    if (r.opened) opened.push(name);
    made.set(it.id, branchOf(r.item) ? (inBranch(r.item, undefined) as ObjectItem) : r.item);
  });
  const kept = left.length ? `Left as ${those(left, "it is", "they are")}: ${listed(left)} (only fills, lines and appliques can be appliques).` : "";
  if (!made.size) return info(left.length ? `Nothing here can be an applique. ${kept}` : "Select a fill, a line or an applique first, then make an applique from it.");
  const ids = [...made.keys()];
  const alone = ids.length === 1;
  if (!alone && alreadyOneSet(layout.items, ids)) return info(`These are already one applique set: the machine stops twice for them all. ${kept}`.trim());
  const unchanged = layout.items.every((it) => !made.has(it.id) || made.get(it.id) === it);
  if (alone && unchanged) return info(`${before} is already an applique. ${kept}`.trim());
  const set = alone ? undefined : `a${newId()}`;
  let items = layout.items.map((it) => {
    const o = made.get(it.id);
    return o ? (set ? inSet(o, set) : o) : it;
  });
  if (set) items = togetherAt(items, new Set(ids));
  if (!(await commit({ ...layout, items }))) return;
  useStore.getState().setSelection(ids[0], ids.slice(1));
  const said = [alone ? `${before} is now an applique.` : `${ids.length} shapes are now one applique set: the machine stops twice for all of them (to lay the fabric, then to trim it).`];
  if (set && new Set(ids.map((id) => threadKey(made.get(id)!))).size > 1)
    said.push("They sew in different threads, so they can't all share the two stops: give them the same thread.");
  if (unbranched.length)
    said.push(`${listed(unbranched)} left ${those(unbranched, "its", "their")} branch: an applique stops the machine, so it can't sew inside one path.`);
  if (opened.length)
    said.push(`${listed(opened)} ${those(opened, "was", "were")} open, so ${those(opened, "its", "their")} closing edge is left unsewn (Choose open edges changes that).`);
  if (kept) said.push(kept);
  info(said.join(" "));
}
