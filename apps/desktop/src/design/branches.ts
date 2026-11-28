/**
 * Shapes that sew side by side, kept whole through every edit and copy: branches (shapes sewn as
 * one path, P7-B2), which are also listed in the order they sew, and applique sets (appliques that
 * share their two stops, P8-B1). Also the shapes that sew last (a patch's edge): new shapes go in
 * before them.
 */
import { newId } from "./ids";
import { nodeBounds } from "./paths";
import { isObject, type BranchInfo, type Layout, type LayoutItem, type PathNode } from "./types";

/** An item's branch id (drawn shapes and lettering can carry one; stitch files can't). */
export const branchOf = (it: LayoutItem): string | undefined => (it as { branch?: string }).branch;

/** The item in the branch `b`, or in none. */
export function inBranch(it: LayoutItem, b: string | undefined): LayoutItem {
  const { branch: _old, ...rest } = it as LayoutItem & { branch?: string };
  return (b ? { ...rest, branch: b } : rest) as LayoutItem;
}

/** An applique's set id: only appliques can be in a set. */
export const setOf = (it: LayoutItem): string | undefined => (it.kind === "applique" ? it.applique_set || undefined : undefined);

/** The item in the applique set `s`, or in none. */
export function inSet(it: LayoutItem, s: string | undefined): LayoutItem {
  const { applique_set: _old, ...rest } = it as LayoutItem & { applique_set?: string };
  return (s ? { ...rest, applique_set: s } : rest) as LayoutItem;
}

/** What an item sews side by side with, as one key: its branch or its applique set. */
export function unitOf(it: LayoutItem): string | undefined {
  const b = branchOf(it);
  if (b) return `branch:${b}`;
  const s = setOf(it);
  return s ? `set:${s}` : undefined;
}

const countBy = (items: readonly LayoutItem[], key: (it: LayoutItem) => string | undefined) => {
  const count = new Map<string, number>();
  for (const it of items) {
    const k = key(it);
    if (k) count.set(k, (count.get(k) ?? 0) + 1);
  }
  return count;
};

/** A branch or applique set left with one shape (or none) is no branch or set: that shape loses the
 *  id (and a branch its dots). The same layout when there's nothing to dissolve. Every edit goes
 *  through this. */
export function dissolveSingles(layout: Layout): Layout {
  const branches = countBy(layout.items, branchOf);
  const sets = countBy(layout.items, setOf);
  const gone = (b: string | undefined) => !!b && (branches.get(b) ?? 0) < 2;
  const loneSet = (it: LayoutItem) => (it as { applique_set?: string }).applique_set !== undefined && (sets.get(setOf(it) ?? "") ?? 0) < 2;
  const dots = Object.entries(layout.branches ?? {});
  if (!layout.items.some((it) => gone(branchOf(it)) || loneSet(it)) && !dots.some(([b]) => gone(b))) return layout;
  const items = layout.items.map((it) => {
    const out = gone(branchOf(it)) ? inBranch(it, undefined) : it;
    return loneSet(out) ? inSet(out, undefined) : out;
  });
  const kept = dots.filter(([b]) => !gone(b));
  const { branches: _old, ...rest } = layout;
  return kept.length ? { ...rest, items, branches: Object.fromEntries(kept) } : { ...rest, items };
}

/** Whether an item sews last (a patch's edge): new shapes go in before it. */
export const sewsLast = (it: LayoutItem) => !!(it as { sew_last?: boolean }).sew_last;

/** Where the shapes that sew last (a patch's edge) begin at the end of the sewing order. */
export function beforeSewLast(items: readonly LayoutItem[]): number {
  let at = items.length;
  while (at > 0 && sewsLast(items[at - 1])) at--;
  return at;
}

/** `after` (the same items in a new order) with the shapes that sewed last in `before` (a patch's
 *  edge) at the end again, in the order they had. */
export function keepSewLast(before: readonly LayoutItem[], after: readonly LayoutItem[]): LayoutItem[] {
  const last = before.slice(beforeSewLast(before)).map((it) => it.id);
  const kept = new Set(last);
  return [...after.filter((it) => !kept.has(it.id)), ...last.flatMap((id) => after.filter((it) => it.id === id))];
}

/** Shapes added at the end of the sewing order: before the ones that sew last, except those of
 *  them that sew last themselves. */
export function appendToOrder(items: readonly LayoutItem[], added: readonly LayoutItem[]): LayoutItem[] {
  const at = beforeSewLast(items);
  return [...items.slice(0, at), ...added.filter((it) => !sewsLast(it)), ...items.slice(at), ...added.filter(sewsLast)];
}

/** A copy to add: what it copies, and where it would go by itself (after that item, or at the end). */
export type NewCopy = { item: LayoutItem; source: string; after: string | null };

/**
 * The layout with these copies added (Paste, Duplicate and Repeat), keeping branches and applique
 * sets whole:
 * - one shape of a branch or set copied: the copy (Repeat: every copy) joins it, sewn right after
 *   its last shape; into a design without it, the copy is an ordinary shape;
 * - two or more shapes of one branch or set copied: their copies make a new one of their own (a
 *   branch without the dots set by hand), sewn together (never in the middle of the original);
 * - anything else goes where it would by itself, and at the end it goes before the shapes that sew
 *   last.
 */
export function addCopies(layout: Layout, copies: readonly NewCopy[]): Layout {
  const sources = new Map<string, Set<string>>();
  for (const c of copies) {
    const u = unitOf(c.item);
    if (u) sources.set(u, (sources.get(u) ?? new Set()).add(c.source));
  }
  const lastMember = (u: string) => [...layout.items].reverse().find((it) => unitOf(it) === u)?.id ?? null;
  const isMember = (id: string | null, u: string) => layout.items.some((it) => it.id === id && unitOf(it) === u);
  const moveTo = (it: LayoutItem, u: string, id: string | undefined) => (u.startsWith("branch:") ? inBranch(it, id) : inSet(it, id));
  const own = new Map<string, { id: string; after: string | null }>();
  const placed = copies.map((c) => {
    const u = unitOf(c.item);
    if (!u) return { item: c.item, after: c.after };
    if (sources.get(u)!.size > 1) {
      let mine = own.get(u);
      const prefix = u.startsWith("branch:") ? "b" : "a";
      if (!mine) own.set(u, (mine = { id: `${prefix}${newId()}`, after: isMember(c.after, u) ? lastMember(u) : c.after }));
      return { item: moveTo(c.item, u, mine.id), after: mine.after };
    }
    const last = lastMember(u);
    return last ? { item: c.item, after: last } : { item: moveTo(c.item, u, undefined), after: c.after };
  });
  const known = new Set(layout.items.map((it) => it.id));
  const items = layout.items.flatMap((it) => [it, ...placed.filter((p) => p.after === it.id).map((p) => p.item)]);
  const atEnd = placed.filter((p) => p.after === null || !known.has(p.after)).map((p) => p.item);
  return { ...layout, items: appendToOrder(items, atEnd) };
}

/** The item a new shape that is neither a piece nor a copy of a branch's or set's shape is sewn
 *  after, so it doesn't land between its shapes: `id`, or, when `id` is a shape of a branch or set
 *  with more of it sewn later, the last of them. */
export function afterBranch(items: readonly LayoutItem[], id: string): string {
  const at = items.findIndex((it) => it.id === id);
  const u = at < 0 ? undefined : unitOf(items[at]);
  if (!u) return id;
  for (let k = items.length - 1; k > at; k--) if (unitOf(items[k]) === u) return items[k].id;
  return id;
}

/** Where shapes made from the shape `id` (a border, outlines) go: after it, after its whole branch
 *  or set, and before the shapes that sew last. The id to put them after, or undefined: at the end
 *  of the order (before the shapes that sew last, as appendToOrder does). */
export function derivedAfter(items: readonly LayoutItem[], id: string): string | undefined {
  const after = afterBranch(items, id);
  const at = items.findIndex((it) => it.id === after);
  const end = beforeSewLast(items);
  return at >= 0 && at < end ? after : items[end - 1]?.id;
}

/** `after` (the same items in a new order) with each branch or set whose shapes sat together in
 *  `before` sitting together again, in the order they had, where the first of them comes in `after`. */
export function keepBranchesTogether(before: readonly LayoutItem[], after: readonly LayoutItem[]): LayoutItem[] {
  const together = new Map<string, LayoutItem[]>();
  for (const u of new Set(before.map(unitOf))) {
    const spots = before.flatMap((it, i) => (u && unitOf(it) === u ? [i] : []));
    if (u && spots[spots.length - 1] - spots[0] === spots.length - 1) together.set(u, spots.map((i) => before[i]));
  }
  const done = new Set<string>();
  return after.flatMap((it) => {
    const u = unitOf(it);
    const members = u ? together.get(u) : undefined;
    if (!members) return [it];
    if (done.has(u!)) return [];
    done.add(u!);
    return members.map((m) => after.find((x) => x.id === m.id) ?? m);
  });
}

/** How far a satin or an applique's border can reach past its points, for telling whether two
 *  shapes might overlap. */
const REACH_MM = 2;

/** The box a drawn shape's stitches lie in (roughly), or null if there's no telling. */
function box(it: LayoutItem): [number, number, number, number] | null {
  if (!isObject(it)) return null;
  const g = it.geometry as Partial<Record<"nodes" | "outline" | "rail_a" | "rail_b", PathNode[]>>;
  const b = nodeBounds([g.nodes ?? [], g.outline ?? [], g.rail_a ?? [], g.rail_b ?? []]);
  return b ? [b[0] - REACH_MM, b[1] - REACH_MM, b[2] + REACH_MM, b[3] + REACH_MM] : null;
}

function mayOverlap(a: LayoutItem, b: LayoutItem): boolean {
  const [p, q] = [box(a), box(b)];
  return !p || !q || !(p[2] < q[0] || q[2] < p[0] || p[3] < q[1] || q[3] < p[1]);
}

/** `layout` with the shape `id` taken out of the applique set `set`. If it sat between the set's
 *  shapes, it moves just after the last of them (or before the first), so the set stays whole,
 *  unless that would change what lies on top where it overlaps them: then it stays where it is. */
export function takenOutOfSet(layout: Layout, id: string, set: string): Layout {
  const at = layout.items.findIndex((it) => it.id === id);
  if (at < 0) return layout;
  const items = layout.items.map((it, i) => (i === at ? inSet(it, undefined) : it));
  const others = items.flatMap((it, i) => (i !== at && setOf(it) === set ? [i] : []));
  const first = others[0];
  const last = others[others.length - 1];
  if (!others.length || first > at || last < at) return { ...layout, items };
  const me = items[at];
  const clear = (from: number, to: number) => !items.slice(from, to).some((o) => mayOverlap(me, o));
  const rest = items.filter((_, i) => i !== at);
  if (clear(at + 1, last + 1)) rest.splice(last, 0, me);
  else if (clear(first, at)) rest.splice(first, 0, me);
  else return { ...layout, items };
  return { ...layout, items: rest };
}

/** The items as the list shows them: each branch's shapes in the order the last render sewed
 *  them (the engine chooses it), everything else as in the layout. */
export function inSewingOrder(items: readonly LayoutItem[], branches: readonly BranchInfo[] | undefined): LayoutItem[] {
  const out = [...items];
  for (const b of branches ?? []) {
    const rank = new Map(b.items.map((id, k) => [id, k]));
    const spots = out.flatMap((it, i) => (rank.has(it.id) ? [i] : []));
    const members = spots.map((i) => out[i]).sort((x, y) => rank.get(x.id)! - rank.get(y.id)!);
    spots.forEach((i, k) => (out[i] = members[k]));
  }
  return out;
}

/**
 * The layout after a row is dragged or stepped to place `to` of the list as shown (`rows`, from
 * inSewingOrder). Outside branches that is its place in the layout too. A branch the shape stays
 * in, or lands in the middle of, takes the order shown, so what the user put before and after it
 * stays before and after it; other branches keep the layout's order.
 */
export function moveShown(layout: Layout, rows: readonly LayoutItem[], id: string, to: number): Layout {
  const from = rows.findIndex((it) => it.id === id);
  const at = Math.max(0, Math.min(rows.length - 1, Math.round(to)));
  if (from < 0 || at === from) return layout;
  const moved = rows.filter((it) => it.id !== id);
  moved.splice(at, 0, rows[from]);
  const shownOrder = new Set<string>();
  const mine = branchOf(rows[from]);
  const beside = [moved[at - 1], moved[at + 1]].map((it) => it && branchOf(it));
  if (mine && beside.includes(mine)) shownOrder.add(mine); // still among its own branch
  if (beside[0] && beside[0] === beside[1]) shownOrder.add(beside[0]); // in the middle of one
  // Every other branch's shapes go back to the layout's order, in the places the rows give them.
  const queue = new Map<string, LayoutItem[]>();
  for (const it of layout.items) {
    const b = branchOf(it);
    if (b && !shownOrder.has(b) && it.id !== id) queue.set(b, [...(queue.get(b) ?? []), it]);
  }
  const items = moved.map((it) => {
    const b = branchOf(it);
    return b && it.id !== id && queue.get(b)?.length ? queue.get(b)!.shift()! : it;
  });
  return items.every((it, k) => it === layout.items[k]) ? layout : { ...layout, items };
}
