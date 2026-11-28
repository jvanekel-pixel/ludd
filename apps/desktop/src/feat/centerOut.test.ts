/** Sew from the center out (P8-C3): the engine's order and the chosen lettering, in one undo
 *  step, saying what changed. */
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("@tauri-apps/plugin-dialog", () => ({ save: async () => null, open: async () => null, message: async () => "Cancel" }));
vi.mock("@tauri-apps/api/path", () => ({ resolveResource: async (p: string) => p }));

import { newDoc } from "../design/layout";
import type { LayoutItem, TextItem } from "../design/types";
import { useStore } from "../store";
import { sewCenterOut } from "./centerOut";

const thread = { color: "#000000", name: "", brand: "", catalog: "" };
const shape = (id: string) => ({ id, kind: "fill", geometry: { outline: [] }, params: {}, thread, transform: {}, threads: [], ops: [] }) as unknown as LayoutItem;
const words = (id: string, text: string, sew_order?: "center_out") =>
  ({ id, kind: "text", text, font: { path: "f", index: 0, family: "F", style: "R" }, size_mm: 10, spacing_mm: 0, style: "satin", shape: { type: "line" }, monogram: false, thread, transform: {}, threads: [], ops: [], ...(sew_order ? { sew_order } : {}) }) as unknown as TextItem;

let answer: { order: string[]; moved: string[]; texts: string[] };
const asked: { method: string; params: { ids?: string[] } }[] = [];
const engine = {
  async call<T>(method: string, params: { ids?: string[] } = {}): Promise<T> {
    asked.push({ method, params });
    if (method === "layout.center_out") return answer as T;
    return { path: "", name: "x", format: "ludd", threads: [], blocks: [], records: { x: [], y: [], kind: [] }, info: {} } as T;
  },
};

function open(items: LayoutItem[], selected: string[] = []) {
  const doc = { layout: { ...newDoc().layout, items }, images: [] };
  useStore.setState({ history: { past: [], present: doc, future: [] }, savedDoc: doc, selectedId: selected[0] ?? null, extraIds: selected.slice(1), engine: engine as never, notice: null });
}

const items = () => useStore.getState().history.present!.layout.items;
const said = () => useStore.getState().notice?.text ?? "";

beforeEach(() => {
  asked.length = 0;
});

describe("sew from the center out", () => {
  it("applies the order and the lettering's setting in one undo step, and says what moved", async () => {
    open([shape("a"), words("t", "CAPS"), shape("b")], ["t", "a"]);
    answer = { order: ["b", "a", "t"], moved: ["b", "a", "t"], texts: ["t"] };
    await sewCenterOut();
    expect(asked[0]).toMatchObject({ method: "layout.center_out", params: { ids: ["t", "a"] } });
    expect(items().map((it) => it.id)).toEqual(["b", "a", "t"]);
    expect((items()[2] as TextItem).sew_order).toBe("center_out");
    expect(useStore.getState().history.past).toHaveLength(1);
    expect(said()).toContain("3 things changed places");
    expect(said()).toContain("“CAPS” sews from its middle letter out");
  });

  it("says so when there's nothing to change, without an undo step", async () => {
    open([shape("a"), words("t", "CAPS", "center_out")]);
    answer = { order: ["a", "t"], moved: [], texts: ["t"] };
    await sewCenterOut();
    expect(useStore.getState().history.past).toHaveLength(0);
    expect(said()).toContain("Nothing to change");
  });

  it("changes nothing if the design changed while the order was worked out", async () => {
    open([shape("a"), shape("b")]);
    answer = { order: ["b", "a"], moved: ["b", "a"], texts: [] };
    const slow = engine.call.bind(engine);
    const spy = vi.spyOn(engine, "call").mockImplementationOnce(async <T,>(m: string, p: { ids?: string[] } = {}) => {
      const doc = useStore.getState().history.present!;
      useStore.setState({ history: { past: [doc], present: { ...doc, layout: { ...doc.layout, items: [...doc.layout.items, shape("c")] } }, future: [] } });
      return slow<T>(m, p);
    });
    await sewCenterOut();
    spy.mockRestore();
    expect(items().map((it) => it.id)).toEqual(["a", "b", "c"]);
    expect(said()).toContain("try again");
  });
});
