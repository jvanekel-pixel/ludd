/** "Make a patch": a shape, its size and its border, on a fabric or an all-thread base. The engine
 *  makes ordinary shapes (feat/patch.ts); if it refuses a size or an outline it says why here, and
 *  the window stays open to fix it. */
import { useEffect, useRef, useState, type KeyboardEvent } from "react";
import { holdEscape, letGoNewest } from "../escape";
import { addPatch, fitWarning, PATCH, selectedOutline, type PatchBase, type PatchShape, type PatchSpec } from "../feat/patch";
import { selectHoop, useStore } from "../store";
import { useModal } from "./ThreadDialogs";

const close = () => useStore.getState().setDialog(null);

const SHAPES: { id: PatchShape; label: string }[] = [
  { id: "circle", label: "Circle" },
  { id: "ellipse", label: "Oval" },
  { id: "rectangle", label: "Rectangle" },
  { id: "roundedRect", label: "Rounded rectangle" },
  { id: "shield", label: "Shield" },
];
const BASES: { id: PatchBase; label: string; says: string }[] = [
  { id: "fabric", label: "Fabric", says: "A piece of fabric sewn on: the machine stops to lay it and again to trim it (or cut it first, with the applique cut file)." },
  { id: "thread", label: "Thread", says: "All thread: a filled background, with no stops." },
];
type Size = "width_mm" | "height_mm" | "border_mm";

export function PatchDialog() {
  const ref = useModal(true);
  const first = useRef<HTMLSelectElement>(null);
  const shown = useRef(true);
  const hoop = useStore(selectHoop);
  const [outline] = useState(selectedOutline); // the selected closed shape, if any
  const [shape, setShape] = useState<PatchShape>(PATCH.shape);
  const [base, setBase] = useState<PatchBase>(PATCH.base);
  const [text, setText] = useState<Record<Size, string>>({ width_mm: String(PATCH.width_mm), height_mm: String(PATCH.height_mm), border_mm: String(PATCH.border_mm) });
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  // Esc closes it through the app's one list of things Esc lets go of.
  useEffect(() => holdEscape(close), []);
  useEffect(() => first.current?.focus(), []);
  useEffect(() => {
    shown.current = true;
    return () => void (shown.current = false);
  }, []);

  /** A box's number; an empty box means the standard one. */
  const value = (key: Size) => (text[key].trim() ? Number(text[key]) : PATCH[key]);
  const spec: PatchSpec = { shape, base, width_mm: value("width_mm"), height_mm: value(shape === "circle" ? "width_mm" : "height_mm"), border_mm: value("border_mm") };
  const warning = fitWarning(spec, hoop ?? null);
  /** A change puts away what was refused: it was about the choices before. */
  const change = (patch: () => void) => {
    patch();
    setError(null);
  };
  const pick = (next: PatchShape) =>
    change(() => {
      setShape(next);
      // The selected shape's outline starts at its own size.
      if (next === "outline" && outline) setText((t) => ({ ...t, width_mm: String(outline.width_mm), height_mm: String(outline.height_mm) }));
    });

  const add = async () => {
    if (busy) return;
    setBusy(true);
    setError(null);
    try {
      await addPatch(spec, () => shown.current);
      if (shown.current) close();
    } catch (err) {
      if (!shown.current) return;
      setError(err instanceof Error ? err.message : String(err));
      setBusy(false);
    }
  };

  // The app's keyboard handler leaves open dialogs alone, so Esc and Enter are handled here, and
  // go no further, so nothing else acts on them as well.
  const onKeyDown = (e: KeyboardEvent) => {
    const esc = e.key === "Escape";
    if (!esc && (e.key !== "Enter" || e.target instanceof HTMLButtonElement || e.target instanceof HTMLSelectElement)) return;
    e.preventDefault();
    e.stopPropagation();
    if (e.repeat) return;
    if (esc) letGoNewest();
    else void add();
  };

  const field = (key: Size, label: string, min: number, max: number) => (
    <label className="field" key={key}>
      {label}
      <span className="row">
        <input type="number" min={min} max={max} step={key === "border_mm" ? 0.5 : 1} value={text[key]} onChange={(e) => change(() => setText((t) => ({ ...t, [key]: e.target.value })))} />
        <small>{`${min} to ${max} mm`}</small>
      </span>
    </label>
  );

  return (
    <dialog ref={ref} className="modal" onClose={close} onKeyDown={onKeyDown} aria-labelledby="patch-title">
      <h2 id="patch-title">Make a patch</h2>
      <label className="field">
        Shape
        <span className="row">
          <select ref={first} value={shape} onChange={(e) => pick(e.target.value as PatchShape)} aria-label="Shape">
            {SHAPES.map((s) => (
              <option key={s.id} value={s.id}>
                {s.label}
              </option>
            ))}
            {outline && <option value="outline">The selected shape's outline</option>}
          </select>
        </span>
      </label>
      {shape === "circle" ? field("width_mm", "Size", 20, 120) : [field("width_mm", "Width", 20, 120), field("height_mm", "Height", 20, 120)]}
      {field("border_mm", "Border width", 2.5, 6)}
      <div className="field">
        Base
        <div className="seg" role="group" aria-label="Base">
          {BASES.map((b) => (
            <button key={b.id} type="button" aria-pressed={base === b.id} onClick={() => change(() => setBase(b.id))}>
              {b.label}
            </button>
          ))}
        </div>
      </div>
      <p className="hint">{BASES.find((b) => b.id === base)!.says}</p>
      {warning && <p className="panel-warning warn">{warning}</p>}
      <p className="hint">Sew on wash-away or tear-away stabilizer. The edge is sewn last.</p>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <div className="actions">
        <button onClick={close}>Cancel</button>
        <button className="primary" disabled={busy} onClick={() => void add()}>
          Add
        </button>
      </div>
    </dialog>
  );
}
