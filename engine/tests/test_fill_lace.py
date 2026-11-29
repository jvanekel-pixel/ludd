"""Freestanding lace (digitize/fills/lace.py): a lattice of lines (fills/lattice.py), every one sewn
twice, that holds together with no fabric under it. Pieces of the lattice that lie apart are joined
along the lattice's lines and the shape's edges, so the fill sews as one path with no thread across
an open cell."""

import json
import math
import zipfile
from collections import Counter

import numpy as np
import pytest
import shapely
from shapely.geometry import LineString, Point
from shapely.ops import unary_union

import invariants
from snapshot_util import SNAPSHOT_DIR, check, digest_recs_steady
from steady_util import forget_stitches, nudge_trig
from threadline_engine import layout, project
from threadline_engine.digitize import fills, paths
from threadline_engine.digitize import stitches as dz
from threadline_engine.digitize.fills import lace, lattice, motif, spiral
from threadline_engine.digitize.stitches import JUMP, STITCH, TRIM, DigitizeError, FillParams, fill_parts, generate

LATTICES = ("grid", "diamonds", "honeycomb")
THREAD = {"color": "#1f3a93", "name": "Navy", "catalog": "", "brand": ""}


def _nodes(points):
    return [[x, y, "c"] for x, y in points]


def _circle(r, n=72, middle=(20.0, 20.0)):
    return [(middle[0] + r * math.cos(2 * math.pi * i / n), middle[1] + r * math.sin(2 * math.pi * i / n))
            for i in range(n)]


def _box(x, y, w, h):
    return [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]


def _star(R, r, mid):
    return [(mid + rr * math.cos(-math.pi / 2 + math.pi * k / 5), mid + rr * math.sin(-math.pi / 2 + math.pi * k / 5))
            for k, rr in enumerate([R, r] * 5)]


SQUARE = _box(0, 0, 40, 40)
DONUT = (_circle(20), [_circle(12)])
# Two squares joined by a neck 1.2 mm wide: with the lattice laid from the middle (a line at y = 10
# and every cell from there), no line runs along it, so its crossing lines are pieces apart.
NECK = [(0, 0), (20, 0), (20, 11.2), (34, 11.2), (34, 0), (54, 0), (54, 20), (34, 20), (34, 12.4), (20, 12.4),
        (20, 20), (0, 20)]
# A comb: thin teeth, each crossed by short lines that don't meet one another.
COMB = [(0, 0), (40, 0), (40, 12), (35, 12), (35, 30), (33.8, 30), (33.8, 12), (24, 12), (24, 30), (22.8, 30),
        (22.8, 12), (13, 12), (13, 30), (11.8, 30), (11.8, 12), (0, 12)]
SHAPES = {  # outline, holes
    "square": (SQUARE, []),
    "circle": (_circle(20), []),
    "donut": DONUT,
    "neck": (NECK, []),
    "comb": (COMB, []),
    "audit's star": (_star(20, 9, 20), []),
    "thin star": (_star(30, 6, 30), []),
    "square with a big hole": (SQUARE, [_box(5, 5, 30, 30)]),
    "four holes": (SQUARE, [_box(4, 4, 12, 12), _box(24, 4, 12, 12), _box(4, 24, 12, 12), _box(24, 24, 12, 12)]),
    "off-center donut": (_circle(20), [_circle(12, middle=(26.0, 20.0))]),
    "letter B": (_box(0, 0, 24, 40), [_box(6, 6, 12, 11), _box(6, 23, 12, 11)]),
}


def _fill(kind="grid", outline=SQUARE, holes=(), **params):
    return {"kind": "fill", "geometry": {"outline": _nodes(outline), "holes": [_nodes(h) for h in holes]},
            "params": {"pattern": "lace", "lace_lattice": kind, "underlay": [], **params}}


def _bare(kind="grid", outline=SQUARE, holes=(), **params):
    return generate(_fill(kind, outline, holes, tie_in=False, tie_off=False, **params))[0]


def _shape_of(obj):
    g = obj["geometry"]
    return unary_union(fill_parts(g["outline"], g.get("holes") or []))


def _lattice_lines(obj):
    """The lattice's own lines (tile_segments cut to the shape grown 0.3 mm, as clip_segments cuts
    them), one lattice over all of the fill's pieces, where the fill lays them, as segments in mm."""
    p = obj["params"]
    local, (ox, oy) = motif.own_frame(_shape_of(obj))
    tiled = lattice.tile_segments(p["lace_lattice"], p.get("lace_mm", 3), local.bounds)
    return [((a[0] + ox, a[1] + oy), (b[0] + ox, b[1] + oy))  # (clip_segments grows it a hair more)
            for a, b in lattice.clip_segments(tiled, local.buffer(0.3 - motif.GRAZE_MM))]


def _needles(recs):
    return [(x, y) for x, y, k in recs if k == STITCH]


def _threads(recs):
    return [(a[:2], b[:2]) for a, b in zip(recs, recs[1:]) if a[2] == b[2] == STITCH]


def _key(p):
    return round(p[0], 4), round(p[1], 4)


def _samples(recs, step=0.1):
    out = []
    for a, b in _threads(recs):
        n = max(1, math.ceil(math.dist(a, b) / step))
        out += [(a[0] + (b[0] - a[0]) * k / n, a[1] + (b[1] - a[1]) * k / n) for k in range(n + 1)]
    return shapely.points(out)


def _worst_off(recs, obj, allow=()):
    """How far the thread gets from every lattice line, edge of the shape and `allow` line."""
    segments = list(_lattice_lines(obj))
    for line in [*_rings(_shape_of(obj)), *allow]:
        segments += list(zip(line, line[1:]))
    tree = shapely.STRtree(shapely.linestrings(np.asarray(segments, dtype=float)))
    _, off = tree.query_nearest(_samples(recs), return_distance=True, all_matches=False)
    return float(off.max())


def _crossings(obj):
    """Where lattice lines cross or meet (three or more stretches, or two that turn), in the shape."""
    ends = {}
    for a, b in _lattice_lines(obj):
        ends.setdefault(_key(a), []).append((a, b))
        ends.setdefault(_key(b), []).append((b, a))
    shape = _shape_of(obj).buffer(0.001)
    out = []
    for here in ends.values():
        way = [math.atan2(b[1] - a[1], b[0] - a[0]) for a, b in here]
        turns = len(here) >= 3 or (len(here) == 2 and abs(math.remainder(way[0] - way[1] - math.pi, 2 * math.pi)) > 0.01)
        if turns and shape.contains(Point(here[0][0])):
            out.append(here[0][0])
    return out


def _passed_over(threads, places, slack=0.02):
    """Places a stitch runs over without a needle hole within 0.3 mm of them."""
    tree = shapely.STRtree(shapely.points(places))
    out = []
    for a, b in threads:
        line = LineString([a, b])
        for k in tree.query(line.buffer(slack)):
            p = places[int(k)]
            if line.distance(Point(p)) <= slack and math.dist(a, p) > 0.3 and math.dist(b, p) > 0.3:
                out.append((a, b, p))
    return out


def _follows(a, b, line, reach=0.15):
    """Whether the thread from a to b runs along `line`."""
    return (line.distance(Point(a)) < 0.05 and line.distance(Point(b)) < 0.05
            and line.distance(Point((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)) < reach)


def _following(recs, line):
    return [(a, b) for a, b in _threads(recs) if _follows(a, b, line)]


def _rings(area):
    """An area's edges, each as its points."""
    return [list(g.coords) for g in getattr(area.boundary, "geoms", [area.boundary])]


def _run_by(recs, ring):
    """For a spot every mm round `ring`, the first record whose stitch runs along it there (or None)."""
    out = []
    for coords in [list(g.coords) for g in getattr(ring, "geoms", [ring])]:
        line = LineString(coords)
        spots = [line.interpolate(k) for k in range(int(line.length))]
        followed = [(i, LineString([a[:2], b[:2]])) for i, (a, b) in enumerate(zip(recs, recs[1:]), 1)
                    if a[2] == b[2] == STITCH and _follows(a[:2], b[:2], line)]
        tree = shapely.STRtree([t for _, t in followed]) if followed else None
        for spot in spots:
            near = sorted(followed[int(k)][0] for k in tree.query(spot.buffer(0.2))
                          if followed[int(k)][1].distance(spot) < 0.15) if tree is not None else []
            out.append(near[0] if near else None)
    return out


def _edge_hits(obj):
    """Where the lattice's lines cross the shape's edges."""
    boundary = _shape_of(obj).boundary
    out = []
    for a, b in _lattice_lines(obj):
        hit = LineString([a, b]).intersection(boundary)
        for g in getattr(hit, "geoms", [hit]):
            if g.geom_type == "Point":
                out.append((g.x, g.y))
    return out


# ---------------------------------------------------------------- registered, and its settings


def test_lace_is_open_with_three_lattices():
    spec = fills.get("lace")
    assert spec.kind == "open" and not spec.covers
    for level in (None, "light", "normal", "heavy"):
        auto = {"underlay": "auto", **({"underlay_level": level} if level else {})}
        assert FillParams.from_dict({"pattern": "lace", **auto}).underlay == ("edge",)
    p = FillParams.from_dict({"pattern": "lace"})
    assert p.value("lace_mm") == 3 and p.lace_lattice == "grid"
    assert spec.step_mm2(p) == pytest.approx(3 * 2.5 / 4)  # a stitch no longer than 2.5 mm
    assert spec.step_mm2(FillParams.from_dict({"pattern": "lace", "stitch_mm": 2})) == pytest.approx(3 * 2 / 4)
    sewn = {kind: _bare(kind) for kind in LATTICES}
    assert len({tuple(_needles(r)) for r in sewn.values()}) == 3
    for recs in (sewn["grid"], _bare("diamonds", stitch_mm=7, lace_mm=8)):
        assert invariants.longest_stitch(recs) <= 2.5 + 1e-6
    with pytest.raises(DigitizeError, match="^Unknown lace lattice: crossed$"):
        FillParams.from_dict({"pattern": "lace", "lace_lattice": "crossed"})
    plain = {**_fill(), "params": {"pattern": "lace"}}
    assert generate(plain) == generate({**plain, "params": {"pattern": "lace", "lace_lattice": "grid"}})


@pytest.mark.parametrize("cell", [2.0, 4.5])
def test_grid_lines_are_a_cell_apart(cell):
    for kind, way in (("grid", 0.0), ("diamonds", 45.0)):
        a = math.radians(way)
        normal = (-math.sin(a), math.cos(a))
        offsets = sorted({round((p[0] + q[0]) / 2 * normal[0] + (p[1] + q[1]) / 2 * normal[1], 3)
                          for p, q in _threads(_bare(kind, lace_mm=cell))
                          if abs(math.remainder(math.atan2(q[1] - p[1], q[0] - p[0]) - a, math.pi)) < 0.001})
        gaps = [b - a for a, b in zip(offsets, offsets[1:])]
        assert len(gaps) >= 5 and gaps == pytest.approx([cell] * len(gaps), abs=0.002), (kind, offsets)
    # Honeycomb: hexagons `cell` across the flats, so their upright sides are half a cell apart.
    upright = sorted({round(p[0], 3) for p, q in _threads(_bare("honeycomb", lace_mm=cell))
                      if abs(p[0] - q[0]) < 1e-6 and math.dist(p, q) > 0.5})
    inside = [x for x in upright if 1 < x < 39]
    assert [b - a for a, b in zip(inside, inside[1:])] == pytest.approx([cell / 2] * (len(inside) - 1), abs=0.002)


@pytest.mark.parametrize("kind", LATTICES)
def test_every_line_is_sewn_twice(kind):
    obj = _fill(kind, tie_in=False, tie_off=False)
    recs = generate(obj)[0]
    seen = Counter((_key(a), _key(b)) for a, b in _threads(recs))
    both = Counter(frozenset(k) for k in seen.elements())
    assert set(both.values()) == {2}, sorted(Counter(both.values()).items())
    assert all(seen[(b, a)] == 1 for a, b in seen)  # once each way
    walked = sum(math.dist(a, b) for a, b in _threads(recs))
    assert walked == pytest.approx(2 * sum(math.dist(a, b) for a, b in _lattice_lines(obj)), rel=1e-6)


@pytest.mark.parametrize("cell", [2, 3, 5])
@pytest.mark.parametrize("kind", LATTICES)
def test_a_square_is_one_piece_with_no_jumps(kind, cell):
    assert len(lattice.double_run_paths(_lattice_lines(_fill(kind, lace_mm=cell)), 2.5, spiral.FAR)) == 1
    for underlay in ([], "auto"):
        recs, warnings = generate(_fill(kind, lace_mm=cell, underlay=underlay))
        assert invariants.count(recs, JUMP) == 0 and invariants.count(recs, TRIM) == 0
        assert not [w for w in warnings if "jumps" in w]


@pytest.mark.parametrize("kind", LATTICES)
@pytest.mark.parametrize("name", ["square", "donut", "neck", "four holes"])
def test_needle_point_at_every_crossing(kind, name):
    outline, holes = SHAPES[name]
    obj = _fill(kind, outline, holes, tie_in=False, tie_off=False)
    recs = generate(obj)[0]
    holes_at = {_key(p) for p in _needles(recs)}
    crossings = _crossings(obj)
    assert len(crossings) > 20 and all(_key(p) in holes_at for p in crossings)
    # Nor does any stitch, a join along the lines or an edge included, run over a crossing, or over
    # the place where a line meets the edge when it follows that edge.
    assert not _passed_over(_threads(recs), crossings)
    assert not _passed_over(_following(recs, _shape_of(obj).boundary), _edge_hits(obj), slack=0.1)


@pytest.mark.parametrize("kind", LATTICES)
def test_lines_reach_the_outline(kind):
    obj = _fill(kind, tie_in=False, tie_off=False)
    shape = _shape_of(obj)
    ends = Counter(_key(p) for s in _lattice_lines(obj) for p in s)
    loose = [p for p, n in ends.items() if n == 1]  # where lines stop
    needles = {_key(p) for p in _needles(generate(obj)[0])}
    outside = [shape.distance(Point(p)) for p in loose]
    assert loose and all(p in needles for p in loose)
    assert all(0.29 <= d <= 0.31 for d in outside), (min(outside), max(outside))  # just past the edge
    far = max(shape.distance(Point(p)) for p in needles)
    assert far <= 0.31, far


@pytest.mark.parametrize("kind", LATTICES)
@pytest.mark.parametrize("name", ["square", "donut"])
def test_edge_run_first_on_automatic(kind, name):
    outline, holes = SHAPES[name]
    auto = _fill(kind, outline, holes, underlay="auto", tie_in=False, tie_off=False)
    ring = _shape_of(auto).buffer(-0.5).boundary  # every edge, 0.5 mm in
    recs = generate(auto)[0]
    assert ring.distance(Point(recs[0][:2])) < 0.05
    run = _run_by(recs, ring)
    assert all(i is not None for i in run)  # every edge is run...
    assert max(run) < 0.2 * len(recs)  # ...before the lattice
    # Without underlay there is no run round the edge first (only any lattice line that happens to lie
    # along it, such as a honeycomb's upright sides).
    plain = _bare(kind, outline, holes)
    early = [i for i in _run_by(plain, ring) if i is not None and i < 0.2 * len(plain)]
    assert len(early) < 0.5 * len(run)
    # The cross-hatch would show through, so it's never sewn.
    both = generate(_fill(kind, outline, holes, underlay=["edge", "tatami"], tie_in=False, tie_off=False))[0]
    assert both == recs


def test_cell_size_is_checked():
    for cell in (1.4, 8.1):
        with pytest.raises(DigitizeError, match="^Cell size must be between 1.5 and 8 mm$"):
            FillParams.from_dict({"pattern": "lace", "lace_mm": cell})
    for cell in (1.5, 8):
        assert generate(_fill(lace_mm=cell))[0]


def _warns_small(warnings):
    return "Cells this small sew stiff, more like a fill than lace." in warnings


def test_small_cells_warn():
    assert _warns_small(generate(_fill(lace_mm=1.5))[1])
    assert _warns_small(generate(_fill(lace_mm=1.9))[1])
    assert not _warns_small(generate(_fill(lace_mm=2))[1])
    # The cells stay the size asked when the shape is resized, so the rule judges what sews.
    item = {**_fill("grid", _box(0, 0, 20, 20), lace_mm=1.5), "id": "a", "thread": THREAD,
            "transform": {"scale_x": 2, "scale_y": 2}}
    said = [w["message"] for w in layout.render({"items": [item]}).warnings]
    assert any(m.endswith("Cells this small sew stiff, more like a fill than lace.") for m in said)


def test_a_shape_too_small_is_refused():
    words = "^This shape is too small for 3 mm lace cells; make the cells smaller.$"
    with pytest.raises(DigitizeError, match=words):
        generate(_fill("grid", _box(0, 0, 5, 5)))  # no whole cell, laid from its middle
    assert generate(_fill("grid", _box(0, 0, 6.2, 6.2)))[0]  # four whole cells
    for kind in LATTICES:
        with pytest.raises(DigitizeError, match=words):
            generate(_fill(kind, _box(0, 0, 4, 4)))
    with pytest.raises(DigitizeError, match=r"^This shape is too small for 1\.5 mm lace cells; make it bigger\.$"):
        generate(_fill("grid", _box(0, 0, 2, 2), lace_mm=1.5))
    # Judged at the size that sews: a 20 mm square made a quarter as big.
    item = {**_fill("grid", _box(0, 0, 20, 20)), "id": "a", "thread": THREAD,
            "transform": {"scale_x": 0.25, "scale_y": 0.25}}
    with pytest.raises(layout.LayoutError, match="too small for 3 mm lace cells"):
        layout.render({"items": [item]})


# ---------------------------------------------------------------- joining pieces apart


@pytest.mark.parametrize("kind", LATTICES)
@pytest.mark.parametrize("name", ["donut", "neck"])
def test_a_donut_and_a_thin_neck_sew_as_one_path_with_no_jump(kind, name):
    outline, holes = SHAPES[name]
    obj = _fill(kind, outline, holes)
    if name == "neck":  # the neck's crossing lines don't meet: apart from the rest of the lattice
        assert len(lattice.double_run_paths(_lattice_lines(obj), 2.5, spiral.FAR)) > 1
    for underlay in ([], "auto"):
        obj = _fill(kind, outline, holes, underlay=underlay, tie_in=False, tie_off=False)
        recs, warnings = generate(obj)
        assert invariants.count(recs, JUMP) == 0 and invariants.count(recs, TRIM) == 0
        assert not [w for w in warnings if "jumps" in w]
        # No thread, join or not, lies more than 0.3 mm off a lattice line or an edge, apart from
        # the edge run 0.5 mm in (underlay), whose joins keep to the lines.
        edge_run = _rings(_shape_of(obj).buffer(-0.5)) if underlay == "auto" else []
        assert _worst_off(recs, obj, edge_run) <= 0.3


@pytest.mark.parametrize("cell", [1.5, 2.5, 3])
@pytest.mark.parametrize("kind", LATTICES)
@pytest.mark.parametrize("name", sorted(set(SHAPES) - {"square"}))
def test_no_joining_thread_crosses_an_open_cell(name, kind, cell):
    outline, holes = SHAPES[name]
    obj = _fill(kind, outline, holes, lace_mm=cell)
    try:
        recs, warnings = generate(obj)
    except DigitizeError as exc:  # a thin shape with big cells holds no whole ones
        assert "too small" in str(exc) and cell == 3
        return
    assert _worst_off(recs, obj) <= 0.3
    # Every part of these shapes has lines or edges leading to it: one path, no jumps.
    assert invariants.count(recs, JUMP) == 0 and invariants.count(recs, TRIM) == 0
    assert not [w for w in warnings if "jumps" in w]
    # (A line that only grazes past a corner turning in is sewn straight on, as clip_segments cuts it,
    # a little further out than the 0.3 mm the ends reach.)
    invariants.assert_sane(recs, inside=_shape_of(obj), tolerance_mm=0.45, max_jumps=0, max_trims=0)


@pytest.mark.parametrize("kind", LATTICES)
def test_a_fill_in_two_pieces_apart_jumps_and_says_how_many(kind):
    """A hole right across the square cuts it in two, with no line or edge between the halves."""
    obj = _fill(kind, SQUARE, [_box(18, -2, 4, 44)], underlay="auto")
    recs, warnings = generate(obj)
    n = invariants.count(recs, JUMP)
    assert n >= 1
    (note,) = [w for w in warnings if w.startswith("This lace jumps ")]
    times, threads = ("once", "a thread to snip") if n == 1 else (f"{n} times", f"{n} threads to snip")
    assert note == (f"This lace jumps {times}, where no line or edge leads from one part of the fill to the next. "
                    f"On a machine that cuts only at color changes, that's {threads}.")
    assert _worst_off(recs, obj, _rings(_shape_of(obj).buffer(-0.5))) <= 0.3


@pytest.mark.parametrize("underlay", [[], "auto"])
@pytest.mark.parametrize("kind", LATTICES)
@pytest.mark.parametrize("name", ["donut", "neck", "comb", "thin star", "four holes"])
def test_no_stitch_is_under_0_3_mm(name, kind, underlay):
    recs = _bare(kind, *SHAPES[name], underlay=underlay)
    shortest = min((math.dist(a, b), a, b) for a, b in _threads(recs))
    assert shortest[0] >= 0.3 - 1e-6, shortest


# Two wavy shapes (found by sewing hundreds of random ones) where the way from the edge run into the
# lattice is under 0.3 mm long: its end is left out, and the next lattice stitch starts that much
# further back.
SHORT_LEADS = {
    "diamonds": (2.5, "47.188,30 48.052,45.147 32.676,45.179 21.677,44.415 11.148,36.862 15.047,24.558 "
                      "19.37,11.588 34.143,6.505 40.273,21.38", []),
    "grid": (3, "42.414,30 36.32,34.592 33.392,40.44 26.886,39.584 23.329,34.847 23.715,30 24.416,25.943 "
                "26.468,19.13 32.285,22.968 38.699,23.68",
             ["35.648,34.355,c 34.484,35.957,c 32.601,35.345 32.601,33.365,c 34.484,32.753",
              "33.693,34.252 33.161,35.537 31.876,36.069 30.591,35.537 30.059,34.252 30.591,32.967,c "
              "31.876,32.435 33.161,32.967",
              "36.473,28.892,c 34.769,29.876 34.769,27.908,c",
              "26.802,32.555 25.819,34.928 23.446,35.911 21.072,34.928,c 20.089,32.555,c 21.072,30.182,c "
              "23.446,29.199,c 25.819,30.182",
              "28.902,27.199 28.528,28.102,c 27.626,28.476 26.723,28.102 26.349,27.199 26.723,26.297 "
              "27.626,25.923,c 28.528,26.297"]),
}


def _smooth(text):
    """Nodes from "x,y x,y,c ...": smooth unless marked as a corner."""
    return [[float(v) for v in node.split(",")[:2]] + ["c" if node.endswith(",c") else "s"] for node in text.split()]


@pytest.mark.parametrize("kind", sorted(SHORT_LEADS))
def test_no_stitch_is_over_2_5_mm_where_a_short_join_is_left_out(kind):
    cell, outline, holes = SHORT_LEADS[kind]
    obj = {"kind": "fill", "geometry": {"outline": _smooth(outline), "holes": [_smooth(h) for h in holes]},
           "params": {"pattern": "lace", "lace_lattice": kind, "lace_mm": cell, "underlay": "auto",
                      "tie_in": False, "tie_off": False}}
    recs = generate(obj)[0]
    longest = max((math.dist(a, b), a, b) for a, b in _threads(recs))
    assert longest[0] <= 2.5 + 1e-6, longest
    assert min(math.dist(a, b) for a, b in _threads(recs)) >= 0.3 - 1e-6


def test_a_line_only_grazing_past_a_corner_outside_the_shape_is_left_out():
    """With these cells one diagonal passes 0.02 mm outside the corner: sewn, it would be a loose
    end of its own that nothing leads to."""
    obj = _fill("diamonds", _box(0, 0, 40, 37), lace_mm=2.724, tie_in=False, tie_off=False)
    grazing = [s for s in _lattice_lines(obj) if all(x + y < 0 for x, y in s)]
    assert grazing  # clip_segments keeps it: 0.8 mm of it lies within the 0.3 mm round the shape
    recs, warnings = generate(obj)
    assert invariants.count(recs, JUMP) == 0 and not [w for w in warnings if "jumps" in w]
    assert not [p for p in _needles(recs) if p[0] + p[1] < 0]


def test_lines_that_stop_short_of_the_edge_still_lead_to_it():
    """Two squares joined by a thin bar. The squares' lines stop 0.2 mm inside their edges, so the
    bits running out to the edge are too short to sew: the joins can follow them all the same."""
    outline = [(-0.2, -0.2), (6.2, -0.2), (6.2, 4.2), (17.8, 4.2), (17.8, -0.2), (24.2, -0.2), (24.2, 6.2),
               (17.8, 6.2), (17.8, 4.7), (6.2, 4.7), (6.2, 6.2), (-0.2, 6.2)]
    obj = _fill("grid", outline, tie_in=False, tie_off=False)
    ends = Counter(_key(p) for s in _lattice_lines(obj) for p in s)
    assert not [p for p, n in ends.items() if n == 1 and not 6.4 < p[0] < 17.6]  # no sewn line ends past an edge
    recs, warnings = generate(obj)
    assert invariants.count(recs, JUMP) == 0 and not [w for w in warnings if "jumps" in w]
    assert _worst_off(recs, obj) <= 0.3


@pytest.mark.parametrize("kind", LATTICES)
@pytest.mark.parametrize("name", sorted(SHAPES))
def test_lines_are_cut_as_clip_segments_cuts_them(name, kind):
    """Lace cuts each line against only the sides near it (quick however detailed the shape), and gets
    the very pieces clip_segments gets, the bits under 0.8 mm kept apart for the joins."""
    for cell in (1.5, 3):
        local, _ = motif.own_frame(_shape_of(_fill(kind, *SHAPES[name])))
        reach = local.buffer(lace.REACH_MM - motif.GRAZE_MM)
        tiled = lattice.tile_segments(kind, cell, local.bounds)
        pieces = lace._cut(tiled, motif.grown(reach))
        long = [s for s in pieces if round(math.dist(*s), 6) >= lattice.SHORTEST_PIECE_MM]
        assert long == lattice.clip_segments(tiled, reach), cell
        assert all(round(math.dist(*s), 6) < lattice.SHORTEST_PIECE_MM for s in pieces if s not in long)


def test_the_route_search_gets_the_edges_in_short_pieces(monkeypatch):
    """It pairs lines by their boxes: a long slanting side whole would pair with half the lattice."""
    ways = []
    real = lace.route_search
    monkeypatch.setattr(lace, "route_search", lambda given: ways.extend(given) or real(given))
    generate(_fill("grid", [(0, 0), (60, 0), (60, 5), (5, 60), (0, 60)]))
    assert ways and max(math.dist(a, b) for a, b in ways) <= 3 + 1e-9


def test_a_piece_no_lace_line_reaches_is_not_left_out_silently():
    """A thin hole cuts a tiny corner off the square: with 8 mm cells no line reaches it."""
    cut = [(26.8, -1), (27.4, -1), (31, 2.6), (31, 3.2)]  # a 0.4 mm slot across the corner
    obj = _fill("grid", _box(0, 0, 30, 30), [cut], lace_mm=8)
    parts = fill_parts(obj["geometry"]["outline"], obj["geometry"]["holes"])
    assert len(parts) == 2 and parts[1].area < 3
    recs, warnings = generate(obj)
    assert not any(parts[1].buffer(0.3).intersects(Point(p)) for p in _needles(recs))
    start = "A piece of this shape is too small for any lace line to reach, so it isn't sewn."
    assert f"{start} Use smaller cells, or make that part bigger." in warnings
    assert not [w for w in generate(_fill("grid", _box(0, 0, 30, 30), [cut], lace_mm=2))[1] if w.startswith(start)]
    # With the smallest cells there are none smaller to try. A 0.8 mm island hung off the side by a
    # spike (out and back along one line) fits between the lines.
    island = [(0, 0), (30, 0), (30, 11.25), (31.5, 11.25), (31.5, 10.85), (32.3, 10.85), (32.3, 11.65),
              (31.5, 11.65), (31.5, 11.25), (30, 11.25), (30, 30), (0, 30)]
    warnings = generate(_fill("grid", island, lace_mm=1.5))[1]
    assert f"{start} Make that part bigger." in warnings
    assert not [w for w in warnings if "smaller cells" in w]




@pytest.mark.parametrize("kind", LATTICES)
def test_pieces_that_touch_sew_as_one_path(kind):
    """An outline that crosses itself makes two triangles meeting at a point: one lattice over both."""
    obj = _fill(kind, [(0, 0), (30, 30), (30, 0), (0, 30)], underlay="auto")
    recs, warnings = generate(obj)
    assert invariants.count(recs, JUMP) == 0 and not [w for w in warnings if "jumps" in w]
    assert _worst_off(recs, obj, _rings(_shape_of(obj).buffer(-0.5))) <= 0.3


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_joins_do_not_hang_on_the_last_digit(seed, monkeypatch):
    """Round a symmetric hole both ways can be as long: the choice must be the same everywhere."""
    cases = [(kind, name) for kind in LATTICES for name in ("neck", "comb", "four holes", "square with a big hole")]
    objects = {c: _fill(c[0], *SHAPES[c[1]], lace_mm=2.5, underlay="auto") for c in cases}
    want = {c: generate(o)[0] for c, o in objects.items()}
    forget_stitches()
    try:
        nudge_trig(monkeypatch, seed, dz, paths, lattice, motif, lace, rotations=True, names=("sin", "cos", "hypot"))
        for c, recs in want.items():
            got = generate(objects[c])[0]
            assert [r[2] for r in got] == [r[2] for r in recs], c
            assert max(math.dist(a[:2], b[:2]) for a, b in zip(got, recs)) < 0.001, c
    finally:
        monkeypatch.undo()
        forget_stitches()


# ---------------------------------------------------------------- the route search


def _square_ring():
    a, b, c, d = (0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)
    return [(a, b), (b, c), (c, d), (d, a)]


def test_of_two_equal_routes_the_one_through_the_upper_place_is_taken():
    groups = [[(0.0, 0.0)], [(10.0, 10.0)]]
    search = lattice.route_search(_square_ring())
    (route,) = search(groups)
    assert route == (0, 0, 1, 0, [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0)])  # by (10, 0), the upper corner
    # However the ways are given, and whichever way round the groups come.
    turned = [(q, p) for p, q in reversed(_square_ring())]
    assert lattice.route_search(turned)(groups) == [route]
    (back,) = lattice.route_search(_square_ring())(groups[::-1])
    assert back[4] == route[4][::-1]


def test_the_routes_are_the_shortest_and_cross_where_ways_cross():
    # A cross of two long ways, three groups at three of its ends, and one far group no way reaches.
    ways = [((0.0, 5.0), (10.0, 5.0)), ((5.0, 0.0), (5.0, 12.0)), ((20.0, 0.0), (30.0, 0.0))]
    groups = [[(0.0, 5.0)], [(10.0, 5.0)], [(5.0, 12.0)], [(30.0, 0.0)]]
    routes = lattice.route_search(ways)(groups)
    joined = {frozenset((a, b)) for a, _, b, _, _ in routes}
    assert len(routes) == 2 and all(3 not in pair for pair in joined)  # a spanning forest, the far one apart
    total = sum(math.dist(p, q) for *_, pts in routes for p, q in zip(pts, pts[1:]))
    assert total == pytest.approx(10 + 5 + 7)  # the shortest way to join the three
    assert all((5.0, 5.0) in pts for *_, pts in routes)  # through where the ways cross
    # Groups that share a place are joined there, by a route of no length.
    (shared,) = lattice.route_search(ways)([[(0.0, 5.0), (5.0, 0.0)], [(5.0, 0.0)]])
    assert shared[4] == [(5.0, 0.0)]


# ---------------------------------------------------------------- limits


def test_a_lattice_far_bigger_than_any_design_is_refused_before_it_is_laid_out(monkeypatch):
    """A long sliver has a small area but a lattice over its whole box: too many lines."""
    laid = []
    monkeypatch.setattr(lace, "tile_segments", lambda *a: laid.append(a) or [])
    sliver = [(0, 0), (700, 700), (700, 701), (0, 1)]
    p = FillParams.from_dict({"pattern": "lace", "lace_mm": 1.5})
    assert fill_parts(_nodes(sliver))[0].area / fills.get("lace").step_mm2(p) < dz.MAX_STITCHES
    with pytest.raises(DigitizeError, match=r"^This lace would need a lattice of about [\d,]+ lines, far more than "
                                            r"any design\. Make it smaller, or use bigger cells\.$"):
        generate(_fill("diamonds", sliver, lace_mm=1.5))
    assert not laid
    # The count never falls short of the lines laid (tile_segments builds this many, then keeps those
    # over the box).
    for kind in LATTICES:
        for cell, size in [(1.5, (40.0, 7.3)), (3, (101.2, 55.0))]:
            tiled = lattice.tile_segments(kind, cell, (0.0, 0.0, *size))
            assert lace.line_count(kind, cell, *size) >= len(tiled), (kind, cell, size)


def test_too_many_stitches_are_refused_before_it_is_laid_out(monkeypatch):
    """The common guard (by area per stitch) would let this through: about 440,000 stitches."""
    big = _box(0, 0, 700, 700)
    p = FillParams.from_dict({"pattern": "lace", "lace_mm": 3, "stitch_mm": 2.5})
    assert 700 * 700 / fills.get("lace").step_mm2(p) < dz.MAX_STITCHES
    laid = []
    monkeypatch.setattr(lace, "tile_segments", lambda *a: laid.append(a) or [])
    with pytest.raises(DigitizeError, match=r"^This lace would need about [\d,]+ stitches, far more than any design\. "
                                            r"Make it smaller, or use bigger cells\.$"):
        generate(_fill("grid", big))
    assert not laid


def test_a_very_wiggly_outline_is_refused_before_it_is_laid_out(monkeypatch):
    laid = []
    monkeypatch.setattr(lace, "tile_segments", lambda *a: laid.append(a) or [])
    wiggly = _circle(40, n=lace.MAX_OUTLINE_POINTS + 10, middle=(40.0, 40.0))
    with pytest.raises(DigitizeError, match=r"^This shape's edges are too detailed for lace \([\d,]+ points along "
                                            r"them\)\. Make the shape simpler or smaller\.$"):
        generate(_fill("grid", wiggly))
    assert not laid


def test_too_many_separate_bits_are_refused_before_any_route_is_searched(monkeypatch):
    searched = []
    monkeypatch.setattr(lace, "route_search", lambda *a: searched.append(a))
    monkeypatch.setattr(lace, "MAX_SEPARATE_PARTS", 3)
    start = (r"^This shape breaks the lace into [\d,]+ separate bits, far more than any design\. "
             r"Make it simpler \(fewer thin parts and holes\)")
    with pytest.raises(DigitizeError, match=start + r", or use bigger cells\.$"):
        generate(_fill("grid", *SHAPES["comb"]))
    monkeypatch.setattr(lace, "MAX_SEPARATE_PARTS", 1)
    with pytest.raises(DigitizeError, match=start + r"\.$"):  # the biggest cells: none bigger to try
        generate(_fill("grid", SQUARE, [_box(18, -2, 4, 44)], lace_mm=8))
    assert not searched


def test_a_very_big_lace_warns():
    recs, warnings = generate(_fill("grid", _box(0, 0, 270, 270)))
    sewn = sum(1 for r in recs if r[2] == STITCH)
    assert sewn > lace.WARN_STITCHES == 60_000
    (said,) = [w for w in warnings if "very long sew-out" in w]
    about = int(said.split("about ")[1].split(" stitches")[0].replace(",", ""))
    assert abs(about - sewn) <= 0.02 * sewn and "Bigger cells or a smaller shape sew faster." in said
    assert not [w for w in generate(_fill("grid"))[1] if "very long" in w]


@pytest.mark.parametrize("kind", LATTICES)
def test_the_estimate_is_near_what_is_sewn(kind):
    for cell, stitch in [(1.5, 1.5), (3, 2.0), (3, 3.5), (8, 7)]:
        p = FillParams.from_dict(_fill(kind, lace_mm=cell, stitch_mm=stitch)["params"])
        about = lace.estimate(fill_parts(_nodes(SQUARE))[0], p)
        sewn = len(_needles(_bare(kind, lace_mm=cell, stitch_mm=stitch)))
        assert 0.7 < about / sewn < 1.6, (cell, stitch, about, sewn)


# ---------------------------------------------------------------- moving, the dots, underlay and flags


@pytest.mark.parametrize("kind", LATTICES)
@pytest.mark.parametrize("name", ["square", "donut", "neck", "audit's star"])
def test_lace_moves_with_its_shape(kind, name):
    obj = _fill(kind, *SHAPES[name], underlay="auto")
    for dx, dy in [(10, -7.5), (0.1234, 33.333), (-250.7, 1000.9)]:
        invariants.assert_moves_with_shape(obj, dx, dy)
    invariants.assert_deterministic(lambda: generate(obj)[0])


@pytest.mark.parametrize("dot", [(40, 40), (0, 21), (23, 0)])
@pytest.mark.parametrize("underlay", [[], "auto"])
def test_lace_starts_by_the_green_dot(dot, underlay):
    first = _needles(_bare("grid", start_mm=list(dot), underlay=underlay))[0]
    assert math.dist(first, dot) <= 3.1  # within a cell


@pytest.mark.parametrize("kind", LATTICES)
def test_the_whole_shape_is_covered(kind):
    obj = _fill(kind, *DONUT, lace_mm=3)
    assert invariants.coverage(generate(obj)[0], _shape_of(obj), 2.5) > 0.99


def test_projects_name_the_features(tmp_path):
    cases = {
        "fill_lace": _fill("honeycomb"),
        "satin_puff": {"kind": "satin", "geometry": {"nodes": _nodes([(0, 0), (30, 0)]), "width_mm": 4},
                       "params": {"puff": True}},
    }
    for i, (feature, obj) in enumerate(cases.items()):
        lay = {"items": [{"id": "a", "thread": THREAD, **obj}]}
        layout.render(lay)  # it sews
        saved = project.save(str(tmp_path / f"p{i}"), {"title": "t", "layout": lay, "images": []})
        with zipfile.ZipFile(saved["path"]) as z:
            features = json.loads(z.read("project.json"))["features"]
        assert feature in features, features
        assert project.open_project(saved["path"])["layout"]["items"][0]["params"] == obj["params"]
    tatami = {"kind": "fill", "geometry": {"outline": _nodes(SQUARE)}, "params": {"lace_lattice": "grid"}}
    satin = {"kind": "satin", "geometry": {"nodes": _nodes([(0, 0), (30, 0)]), "width_mm": 4}, "params": {}}
    assert not project._features({"items": [tatami, satin]}) & {"fill_lace", "satin_puff"}


# ---------------------------------------------------------------- snapshots and invariants


def _at(outline, dx=7.0, dy=11.0):
    return [(x + dx, y + dy) for x, y in outline]


SNAPSHOT_CASES = {
    "grid_40": _fill("grid", _at(SQUARE), underlay="auto"),
    "diamonds_40": _fill("diamonds", _at(SQUARE), underlay="auto"),
    "honeycomb_40": _fill("honeycomb", _at(SQUARE), underlay="auto"),
    "grid_donut": _fill("grid", _at(DONUT[0]), [_at(DONUT[1][0])], underlay="auto"),
}


@pytest.mark.parametrize("name", sorted(SNAPSHOT_CASES))
def test_snapshots(name):
    check("fills_lace", name, digest_recs_steady(generate(SNAPSHOT_CASES[name])[0]))


@pytest.mark.parametrize("seed", [1, 2, 3, 4])
def test_snapshots_do_not_hang_on_the_last_digit_of_a_sine(seed, monkeypatch):
    recorded = json.loads((SNAPSHOT_DIR / "fills_lace.json").read_text(encoding="utf-8"))
    forget_stitches()
    try:
        nudge_trig(monkeypatch, seed, dz, lace, lattice, motif, spiral, paths, rotations=True,
                   names=("sin", "cos", "hypot"))
        for name in sorted(SNAPSHOT_CASES):
            assert digest_recs_steady(generate(SNAPSHOT_CASES[name])[0]) == recorded[name], name
    finally:
        monkeypatch.undo()
        forget_stitches()


@pytest.mark.parametrize("name", sorted(SNAPSHOT_CASES))
def test_snapshot_cases_pass_the_invariants(name):
    obj = SNAPSHOT_CASES[name]
    recs = generate(obj)[0]
    invariants.assert_sane(recs, inside=_shape_of(obj), tolerance_mm=0.31, max_jumps=0, max_trims=0)
    invariants.assert_deterministic(lambda: generate(obj)[0])
    invariants.assert_moves_with_shape(obj, 3.3, -8.1)
