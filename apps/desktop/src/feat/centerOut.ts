/** Sew from the center out (Alt+Shift+K), for caps: shapes and letters sew from the middle out. */
import { commit, currentLayout, engine, fail, info, whenIdle } from "../actions";
import { isText, type LayoutItem, type TextItem } from "../design/types";
import { useStore } from "../store";

const TIMEOUT_MS = 60_000;

type CenterOut = { order: string[]; moved: string[]; texts: string[] };

const quoted = (t: TextItem) => `“${t.text.replace(/\s*\n\s*/g, " ").trim().slice(0, 24)}”`;

/** What changed, in plain words. */
function said(moved: number, texts: TextItem[]): string {
  const parts = [
    moved ? `${moved} thing${moved === 1 ? "" : "s"} changed places in the sewing order` : "",
    texts.length === 1 ? `${quoted(texts[0])} sews from its middle letter out` : texts.length ? `${texts.length} texts sew from their middle letters out` : "",
  ].filter(Boolean);
  return `Sewing from the center out: ${parts.join(", and ")}. Colors and shapes that overlap keep their order.`;
}

/** Put the design in center-out order (the selected lettering, or all of it, sewn from its middle
 *  letter), in one undo step. */
export async function sewCenterOut(): Promise<void> {
  await whenIdle();
  const layout = currentLayout();
  if (!layout) return;
  const s = useStore.getState();
  const ids = [s.selectedId, ...s.extraIds].filter((x): x is string => !!x);
  try {
    const r = await engine().call<CenterOut>("layout.center_out", { layout, ids }, TIMEOUT_MS);
    if (currentLayout() !== layout) return info("The design changed while working out the order: try again.");
    const texts = new Set(r.texts);
    const changed = layout.items.filter((it): it is TextItem => isText(it) && texts.has(it.id) && it.sew_order !== "center_out");
    if (!r.moved.length && !changed.length) {
      return info("Nothing to change: this is already as center-out as its colors and overlapping shapes allow.");
    }
    const byId = new Map(layout.items.map((it) => [it.id, it]));
    const items = r.order
      .map((id) => byId.get(id)!)
      .map((it): LayoutItem => (isText(it) && texts.has(it.id) ? { ...it, sew_order: "center_out" as const } : it));
    if (await commit({ ...layout, items })) info(said(r.moved.length, changed));
  } catch (err) {
    fail(err);
  }
}
