/** "Print positioning stickers" (P8-C2), for machines with no camera: crosshair stickers for the
 *  design, or for each hooping, with a sheet showing where each goes. */
import { useEffect, useState, type KeyboardEvent } from "react";
import { splitPlan } from "../actions";
import { holdEscape, letGoNewest } from "../escape";
import { lastSplit, savesInParts } from "../feat/stickers";
import { printPositioning, STICKER_SIZES, type PositioningPlan, type StickerSize } from "../print";
import { selectHoop, selectLayout, selectMachine, useStore } from "../store";
import { useModal } from "./ThreadDialogs";

const close = () => useStore.getState().setDialog(null);
const message = (err: unknown) => (err instanceof Error ? err.message : String(err));

export function StickersDialog() {
  const ref = useModal(true);
  const design = useStore((s) => s.design);
  const layout = useStore(selectLayout);
  const hoop = useStore(selectHoop);
  const machine = useStore(selectMachine);
  const parts = !!design && !!hoop && savesInParts(design.info, hoop);
  const [each, setEach] = useState(false);
  const [size, setSize] = useState<StickerSize>(20);
  const [overlap, setOverlap] = useState(lastSplit.overlap_mm);
  const [plan, setPlan] = useState<PositioningPlan | null>(null);
  const [error, setError] = useState<string | null>(null);
  const wanted = each && parts;

  // Esc closes it through the app's one list of things Esc lets go of.
  useEffect(() => holdEscape(close), []);

  // The hoopings, as "Save for machine" would split the design.
  useEffect(() => {
    setPlan(null);
    setError(null);
    if (!wanted) return;
    let stale = false;
    const t = setTimeout(() => {
      splitPlan(overlap)
        .then((p) => !stale && setPlan(p as PositioningPlan))
        .catch((err: unknown) => !stale && setError(message(err)));
    }, 150);
    return () => {
      stale = true;
      clearTimeout(t);
    };
  }, [wanted, overlap, layout, hoop]);

  const ready = !!design && (!wanted || !!plan);
  const print = () => {
    if (!design || !ready) return;
    try {
      printPositioning(design, hoop, wanted ? plan : null, { sizeMm: size, machineName: machine?.name ?? null });
      close();
    } catch (err) {
      setError(message(err));
    }
  };

  // The app's keyboard handler leaves open dialogs alone, so Esc and Enter are handled here.
  const onKeyDown = (e: KeyboardEvent) => {
    const esc = e.key === "Escape";
    if (!esc && (e.key !== "Enter" || e.target instanceof HTMLButtonElement || e.target instanceof HTMLSelectElement)) return;
    e.preventDefault();
    e.stopPropagation();
    if (e.repeat) return;
    if (esc) letGoNewest();
    else print();
  };

  return (
    <dialog ref={ref} className="modal" onClose={close} onKeyDown={onKeyDown} aria-labelledby="stickers-title">
      <h2 id="stickers-title">Print positioning stickers</h2>
      <p className="hint">
        For a machine with no camera: print the sheet, stick a sticker where the middle of the design goes, and hoop so the needle sits on its cross.
        The sheet also shows where each sticker goes.
      </p>
      <fieldset>
        <legend>Stickers for</legend>
        <label className="check">
          <input type="radio" name="stickers-for" checked={!wanted} onChange={() => setEach(false)} />
          This design
        </label>
        <label className="check" title={parts ? undefined : "This design sews in one hooping"}>
          <input type="radio" name="stickers-for" checked={wanted} disabled={!parts} onChange={() => setEach(true)} />
          Each hooping{wanted && plan ? ` (${plan.sections.length})` : ""}
        </label>
      </fieldset>
      <label className="field">
        Sticker size
        <select value={size} onChange={(e) => setSize(Number(e.target.value) as StickerSize)}>
          {STICKER_SIZES.map((s) => (
            <option key={s} value={s}>
              {s} mm
            </option>
          ))}
        </select>
      </label>
      {wanted && !hoop?.positions && (
        <details className="more">
          <summary>More options</summary>
          <label className="slider">
            Overlap between hoopings <strong>{overlap} mm</strong>
            <input type="range" min={6} max={30} step={1} value={overlap} onChange={(e) => setOverlap(Number(e.target.value))} />
          </label>
          <p className="hint">Save the files with the same overlap, so the stickers match them.</p>
        </details>
      )}
      {error && <p className="error">{error}</p>}
      <div className="actions">
        <button onClick={close}>Cancel</button>
        <button className="primary" onClick={print} disabled={!ready}>
          Print
        </button>
      </div>
    </dialog>
  );
}
