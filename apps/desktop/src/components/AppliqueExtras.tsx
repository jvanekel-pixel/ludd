/** An applique's extra settings, shown with its other settings: partial cover and open edges. */
import { setObjectParams } from "../actions";
import { startOpenEdges, stopOpenEdges, useOpenEdges } from "../canvas/openEdgesTool";
import type { ObjectItem } from "../design/types";
import { openEdgesOf } from "../feat/applique";
import { Row } from "./Accordion";

export function AppliqueExtras({ item }: { item: ObjectItem }) {
  const choosing = useOpenEdges((s) => s.id === item.id);
  if (item.kind !== "applique") return null;
  const open = openEdgesOf(item).length;
  return (
    <>
      {item.params.no_cover ? (
        <p className="hint">No border: this piece is placed and tacked down only (a patch's base).</p>
      ) : (
        <Row label="Covered edge" hint="Where a later shape covers the edge">
          <select
            value={item.params.cover_under === "skip" ? "skip" : "keep"}
            onChange={(e) => setObjectParams(item.id, { cover_under: e.target.value === "skip" ? "skip" : undefined })}
            aria-label="Where a later shape covers the edge"
          >
            <option value="keep" title="The border is sewn all round, even under shapes sewn later">
              Sew the border anyway
            </option>
            <option value="skip" title="No border under a later fill, satin or applique, so there's no ridge there. The placement line and tack-down stay whole.">
              Leave the border out there
            </option>
          </select>
        </Row>
      )}
      <Row label="Open edges" hint="Edges left unsewn (no placement line, tack-down or border): for a side that goes into a seam or off the piece">
        <button aria-pressed={choosing} onClick={() => (choosing ? stopOpenEdges() : startOpenEdges(item.id))}>
          Choose open edges
        </button>
      </Row>
      {open > 0 && (
        <p className="hint">
          {open} {open === 1 ? "edge" : "edges"} left unsewn (drawn dashed on the design). The cut file keeps the whole outline.
        </p>
      )}
    </>
  );
}
