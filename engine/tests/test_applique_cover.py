"""Partial cover (P8-B2): "Leave the border out there" where a later shape covers an applique's edge."""

from __future__ import annotations

import json
import math

import pyembroidery as pe
import pytest
from shapely.geometry import LineString, Point, Polygon, box

import invariants
from applique_util import (BLUE, applique, at_stops, circle, exported, fill, heart, own, points, rect, rows,
                           run_line, satin)
from snapshot_util import SNAPSHOT_DIR, check, digest_pattern_steady
from steady_util import forget_stitches, nudge_trig

from threadline_engine import layout as L
from threadline_engine.digitize import applique as ap
from threadline_engine.digitize import paths
from threadline_engine.digitize import stitches as dz
from threadline_engine.layout import appliques
from threadline_engine.repair import overlap

SKIP = {"cover_under": "skip"}


def square(params: dict | None = SKIP) -> dict:
    return applique("a", rect(0, 0, 30, 30), params=params)


#: A fill over the square's right half (and well past it above and below), in another thread.
FILL = fill("f", rect(15, -8, 45, 38), BLUE)
#: Well under the fill, past where the cut ends reach under it.
DEEP = box(19, -10, 47, 40)


def render(items: list):
    return L.render({"items": items})


def parts(items: list, item: int = 0) -> list:
    """An applique's placement, tack-down and cover, as rendered."""
    return at_stops(own(render(items), item))


def cover_of(items: list, item: int = 0) -> list:
    return points(parts(items, item)[2])


def inside(area, found: list) -> list:
    return [p for p in found if area.contains(Point(p))]


def stretches(records: list) -> list[list]:
    """A part's stretches: its stitches split where it jumps or trims."""
    out: list[list] = [[]]
    for row in records:
        if row[2] == pe.STITCH:
            out[-1].append((row[0], row[1]))
        elif out[-1]:
            out.append([])
    return [s for s in out if s]


def test_cover_is_whole_by_default():
    whole = points(own(render([square(None)]), 0))
    assert points(own(render([square(None), FILL]), 0)) == whole
    assert points(own(render([square({"cover_under": "keep"}), FILL]), 0)) == whole
    # Gaps are worked out on every render: whatever a project file holds there is never used.
    for saved in ([[[0, 120]]], {"by": "someone", "edges": [[[0, 120]]]}):
        bad = square({"cover_gaps": saved})
        assert points(own(render([bad, FILL]), 0)) == whole, saved
        assert render([bad, FILL]).items[0]["bounds_mm"] == render([square(None)]).items[0]["bounds_mm"], saved
        assert points(own(render([square({**SKIP, "cover_gaps": saved})]), 0)) == whole, saved


def test_cover_skips_what_a_later_fill_covers():
    whole = cover_of([square()])
    cut = cover_of([square(), FILL])
    assert inside(DEEP, whole) and not inside(DEEP, cut)
    # The rest of the border is sewn, all along the left side.
    assert all(min(math.dist((0, y), p) for p in cut) < 2.0 for y in range(0, 31, 2))
    # The shapes as they sew: a fill moved there by its transform covers the same.
    moved = fill("f", rect(45, -8, 75, 38), BLUE, transform={**FILL["transform"], "x": -30})
    assert cover_of([square(), moved]) == cut
    # A later applique, a patch's base (its fabric covers) and a satin hide the right side too.
    right_side = box(28, 3, 32, 27)  # the border's stitches reach 1.6 mm either side of x = 30
    assert inside(right_side, whole)
    hiders = [applique("h", rect(15, -8, 45, 38), thread=BLUE),
              applique("h", rect(15, -8, 45, 38), thread=BLUE, params={"no_cover": True}),
              satin("s", [[30, -8, "c"], [30, 38, "c"]], 8, BLUE)]
    for hider in hiders:
        assert not inside(right_side, cover_of([square(), hider])), hider["kind"]
    # Stitching that lets what's under it show doesn't count, and neither does a line.
    for open_one in ({"pattern": "stipple"}, {"pattern": "gradient"}, {"spacing_mm": 1.0}, {"pattern": "mesh"}):
        thin = fill("f", rect(15, -8, 45, 38), BLUE, open_one)
        assert cover_of([square(), thin]) == whole, open_one
    line = run_line("l", [[30, -8, "c"], [30, 38, "c"]], BLUE, {"style": "triple"})
    assert cover_of([square(), line]) == whole
    # A hole's edge is left out too, where it is under a later shape.
    ring = applique("r", circle(0, 0, 18), holes=[circle(0, 0, 9)], params=SKIP)
    half = fill("f", rect(1, -30, 30, 30), BLUE)
    left_of = box(-40, -40, -6, 40)
    right_of = box(4, -40, 40, 40)
    cut = cover_of([ring, half])
    assert inside(left_of, cut) and not inside(right_of, cut)


def test_tack_down_stays_whole():
    alone = parts([square()])
    cut = parts([square(), FILL])
    assert cut[0] == alone[0] and cut[1] == alone[1] and cut[2] != alone[2]


def test_an_earlier_shape_does_not_count():
    assert points(own(render([FILL, square()]), 1)) == points(own(render([square()]), 0))


def test_cut_ends_are_locked_and_tucked_under():
    # One stretch of border is left, round the left side (through the edge's own start).
    (stretch,) = stretches(parts([square(), FILL])[2])
    # Locked at both ends: a little way back and forth.
    for a, b, c in (stretch[:3], stretch[-3:][::-1]):
        assert math.dist(a, c) < 1e-6 and 0 < math.dist(a, b) <= 0.7 + 1e-6
    # Each cut end reaches about 1 mm under the fill past where the gap starts (0.5 mm in).
    for y in (0, 30):
        reach = max(x for x, py in stretch if abs(py - y) < 2)
        assert 16.5 <= reach <= 17.4, (y, reach)
    # Two covers leave two stretches; the long move between them is trimmed, never sewn.
    top = fill("t", rect(8, -8, 22, 6), BLUE)
    bottom = fill("u", rect(8, 24, 22, 38), BLUE)
    cover = parts([square(), top, bottom])[2]
    assert len(stretches(cover)) == 2
    between = [row[2] for row in cover]
    assert pe.TRIM in between and pe.JUMP in between
    assert not [p for p in points(cover) if box(11, -3, 19, 3).contains(Point(p))]
    # A gap too short to be worth cutting (under 3 mm of edge) is sewn through.
    sliver = satin("s", [[15, -6, "c"], [15, 6, "c"]], 2.5, BLUE)
    assert cover_of([square(), sliver]) == cover_of([square()])
    # Under a shape all round, no border is sewn at all, and the rest still sews and saves.
    over = fill("o", rect(-8, -8, 38, 38), BLUE)
    assert points(parts([square(), over])[2]) == []
    assert parts([square(), over])[1] == parts([square()])[1]


def test_cut_covers_pass_the_invariants():
    lay = [square(), FILL]
    sewn = [row[:3] for row in own(render(lay), 0)]
    invariants.assert_sane(sewn, inside=Polygon(paths.flatten(rect(0, 0, 30, 30), True)[0]).buffer(1.7, join_style="mitre"))
    invariants.assert_deterministic(lambda: render(lay).pattern.stitches)
    # The positions along an edge are the ones the satin's own sampling gives.
    for edge in ap._edges(circle(0, 0, 20)) + ap._edges(heart(0, 0, 30)):
        for step in (0.4, 1.2):
            sampled, along = ap._sampled_at(edge, step)
            assert sampled == ap._sampled(edge, step)
            assert along[0] == 0 and along == sorted(along)
            assert along[-1] == pytest.approx(LineString(edge).length)


def test_cut_covers_save_for_the_machine(tmp_path):
    back = exported({"items": [square(), FILL]}, tmp_path, "pes")
    assert sum(1 for *_, c in back.stitches if c & pe.COMMAND_MASK == pe.STOP) == 2


# ---------------------------------------------------------------- snapshots


#: Well away from (0, 0): a stitch on the zero line would hash as 0.0 or -0.0, by its last digit.
SNAPSHOT_CASES = {
    "two_overlapping": {"items": [applique("a", rect(50, 40, 80, 70), params=SKIP),
                                  applique("b", heart(84, 60, 30), thread=BLUE)]},
    "ring_under_a_fill": {"items": [
        applique("r", circle(60, 45, 18), holes=[circle(60, 45, 9)], params=SKIP),
        fill("f", rect(58, 19, 86, 71), BLUE, transform={**FILL["transform"], "rotate": 20})]},
}


@pytest.mark.parametrize("name", sorted(SNAPSHOT_CASES))
def test_applique_cover_snapshots(name):
    check("applique_cover", name, digest_pattern_steady(L.render(SNAPSHOT_CASES[name]).pattern))


@pytest.mark.parametrize("seed", [1, 2, 3, 4, 5])
def test_snapshots_do_not_hang_on_the_last_digit_of_a_sine(seed, monkeypatch):
    path = SNAPSHOT_DIR / "applique_cover.json"
    if not path.exists():
        pytest.skip("snapshots not recorded yet")
    recorded = json.loads(path.read_text(encoding="utf-8"))

    def forget():
        forget_stitches()
        overlap._areas_cache.clear()  # the covers' areas, worked out with the nudged maths too

    forget()
    try:
        nudge_trig(monkeypatch, seed, dz, ap, appliques, paths, overlap, rotations=True, names=("sin", "cos", "hypot"))
        for name, lay in SNAPSHOT_CASES.items():
            assert digest_pattern_steady(L.render(lay).pattern) == recorded[name], name
    finally:
        monkeypatch.undo()
        forget()
