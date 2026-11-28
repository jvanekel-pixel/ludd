"""Fixes found while merging the Phase 8 tracks."""

from __future__ import annotations

import math

import pyembroidery as pe

from test_split_positions import HOOP, read_back
from threadline_engine import layout
from threadline_engine.layout.extras import _basting
from threadline_engine.layout.model import Block


def _box_stitches(width_units: float) -> int:
    """How many records the basting box has round a design this wide (0.1 mm units), 5 mm out."""
    recs = [[0.0, 0.0, pe.STITCH, 0, 0], [width_units, 200.0, pe.STITCH, 0, 1]]
    return len(_basting([Block({}, recs)], 5.0).recs)


def test_a_basting_box_counts_its_stitches_the_same_on_every_computer():
    """A side a last digit over a whole number of stitches (30 mm + 5 mm each side = 40 mm, ten 4 mm
    stitches) must not gain an eleventh."""
    assert _box_stitches(math.nextafter(300.0, math.inf)) == _box_stitches(300.0)


def _one_stitch_by_the_edge(tmp_path) -> str:
    """A stitch file: a short line in the hoop's Top field, one in its Bottom field, then, after a
    trimmed jump, one stitch on its own 0.2 mm inside the Bottom field's right edge."""
    p = pe.EmbPattern()
    p.add_thread(pe.EmbThread("#aa0000"))
    for y in (-600, 600):
        if y > 0:
            p.add_stitch_absolute(pe.TRIM, 100, -600)
            p.add_stitch_absolute(pe.JUMP, -100, y)
        for k in range(9):
            p.add_stitch_absolute(pe.STITCH, -100 + 25 * k, y)
    p.add_stitch_absolute(pe.TRIM, 100, 600)
    p.add_stitch_absolute(pe.JUMP, 498, 600)
    p.add_stitch_absolute(pe.STITCH, 498, 600)
    p.add_stitch_absolute(pe.END, 498, 600)
    path = tmp_path / "dot.pes"
    pe.write(p, str(path))
    return str(path)


def test_a_cut_stop_lock_by_a_fields_edge_turns_inward_so_the_position_still_saves(tmp_path):
    """A stitch on its own gets its lock stitch heading right; by a field's right edge that poked
    0.7 mm outside it, and the save was refused as "outside the hoop's positions" though the
    design wasn't."""
    d = {"items": [{"id": "a", "path": _one_stitch_by_the_edge(tmp_path)}]}
    options = {"machine": "brother-pe550d", "hoop": "4x6.75-multi", "cut_stops": {"enabled": True}}
    (tmp_path / "out").mkdir()
    out = layout.export_split(d, str(tmp_path / "out" / "dot.pes"), HOOP, options=options)
    assert out["stops_added"] == 1 and len(out["paths"]) == 2
    bottom = read_back(out["paths"][1])
    xs = [x for x, _, _ in bottom]
    assert max(xs) - min(xs) <= 1000  # never wider than the 100 mm field
    # The dot and its lock, the rightmost stitches: out and back, now toward the middle.
    sewn = [x for x, _, c in bottom if c == pe.STITCH]
    dot = [x for x in sewn if max(sewn) - x <= 20]
    assert len(dot) == 3 and sorted(max(sewn) - x for x in dot) == [0, 0, 7]
