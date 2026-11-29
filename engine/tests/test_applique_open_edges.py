"""Open edges chosen by hand (P8-B3): outline segments that get no placement, tack-down or border."""

from __future__ import annotations

import math

import pyembroidery as pe
import pytest
from shapely.geometry import LineString, Point, Polygon

import invariants
from applique_util import applique, circle, rect

from threadline_engine import layout as L
from threadline_engine.digitize.paths import flatten
from threadline_engine.digitize.stitches import DigitizeError, generate

SQUARE = rect(0, 0, 30, 30)  # segment 0 the top, 1 the right side, 2 the bottom, 3 the left side


def sections_of(outline: list, params: dict, holes: list | None = None) -> list[list]:
    """The placement, tack-down and border as an applique sews them (split at the stops)."""
    item = applique("a", outline, params=params, holes=holes)
    parts: list[list] = [[]]
    for rec in generate(item)[0]:
        if rec[2] == pe.STOP:
            parts.append([])
        else:
            parts[-1].append(rec)
    return parts


def sewn_lines(recs: list) -> list[LineString]:
    return [LineString([a[:2], b[:2]]) for a, b in zip(recs, recs[1:]) if a[2] == b[2] == pe.STITCH and a[:2] != b[:2]]


def touches(recs: list, zone) -> bool:
    """Whether the needle goes into `zone`, or thread is sewn across it."""
    return (any(zone.contains(Point(r[:2])) for r in recs if r[2] == pe.STITCH)
            or any(ln.intersects(zone) for ln in sewn_lines(recs)))


def sews(recs: list, point: tuple, reach: float) -> bool:
    return any(ln.distance(Point(point)) <= reach for ln in sewn_lines(recs))


def test_an_open_segment_gets_no_stitches():
    whole = sections_of(SQUARE, {})
    cut = sections_of(SQUARE, {"open_edges": [1]})
    along = LineString([(30, 4), (30, 26)]).buffer(1.4)
    for was, part, reach in zip(whole, cut, (0.2, 0.8, 0.4)):
        assert touches(was, along) and not touches(part, along)
        for side in ((15, 0), (0, 15), (15, 30)):  # the other sides are sewn
            assert sews(part, side, reach), side
    # Two open sides next to each other leave their corner bare too.
    cut = sections_of(SQUARE, {"open_edges": [1, 2]})
    for part in cut:
        assert not touches(part, Point(30, 30).buffer(2.5)) and sews(part, (15, 0), 0.8)
    # A curved segment (a circle's from 45 to 90 degrees) is left out along its curve.
    round_one = circle(0, 0, 20)
    flat, index = flatten(round_one, True)
    middle = LineString(flat[index[1]:index[2] + 1]).interpolate(0.5, normalized=True)
    cut = sections_of(round_one, {"open_edges": [1]})
    for part in cut:
        assert not touches(part, middle.buffer(2.0))
        assert sews(part, (20 * math.cos(math.pi / 8), 20 * math.sin(math.pi / 8)), 1.0)
    # A hole's edge isn't part of the outline: it is sewn whole.
    hole = rect(10, 10, 20, 20)
    cut = sections_of(SQUARE, {"open_edges": [0]}, [hole])
    for part in cut:
        for side in ((15, 10), (20, 15), (15, 20), (10, 15)):
            assert sews(part, side, 0.8), side
    # A number past the last segment opens nothing.
    assert sections_of(SQUARE, {"open_edges": [7]}) == whole


def test_open_edges_are_checked():
    with pytest.raises(DigitizeError, match="at least one edge"):
        sections_of(SQUARE, {"open_edges": [0, 1, 2, 3]})
    for bad in ("1", [1.5], [-1], [True], ["1"], list(range(1001))):
        with pytest.raises(DigitizeError, match="Open edges"):
            sections_of(SQUARE, {"open_edges": bad})


def test_an_open_line_is_closed_with_an_open_edge():
    # What the app makes of an open curved line (feat/applique.ts): its last point sharp and its
    # first straight into, so the segment back to the start is straight, and left open.
    outline = [[0, 0, "l"], [24, 0, "s"], [28, 14, "s"], [14, 22, "s"], [0, 18, "c"]]
    flat, index = flatten(outline, True)
    assert flat[index[4]:] == [(0.0, 18.0), (0.0, 0.0)]  # segment 4, back to the start, is straight
    for part in sections_of(outline, {"open_edges": [4]}):
        assert not touches(part, LineString([(0, 4), (0, 14)]).buffer(1.4))
        assert sews(part, (12, 0), 2.0)


def test_the_cut_file_keeps_the_whole_outline():
    whole = applique("a", SQUARE)
    opened = applique("a", SQUARE, params={"open_edges": [1, 2]})
    assert L.applique_svg({"items": [opened]}) == L.applique_svg({"items": [whole]})
    assert L.render({"items": [opened]}).pattern.stitches != L.render({"items": [whole]}).pattern.stitches


def test_open_edges_pass_the_invariants():
    item = applique("a", circle(0, 0, 25), params={"open_edges": [2, 5]})
    recs = generate(item)[0]
    invariants.assert_sane(recs, inside=Polygon(flatten(circle(0, 0, 25), True)[0]).buffer(1.7), max_stitch_mm=7.15)
    invariants.assert_deterministic(lambda: generate(item)[0])
    invariants.assert_moves_with_shape(item, 7.3, -4.1)
