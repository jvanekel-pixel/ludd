"""Make a patch (P8-B5): a base and its faux-merrow edge, as ordinary shapes."""

from __future__ import annotations

import json
import math

import pyembroidery as pe
import pytest
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import unary_union

import invariants
from applique_util import (applique, at_stops, count, exported, heart, machine_pauses, nodes, order_of, own, placed,
                           rect, rows)
from snapshot_util import SNAPSHOT_DIR, check, digest_pattern_steady
from steady_util import forget_stitches, nudge_trig

from threadline_engine import layout as L
from threadline_engine import shapeops
from threadline_engine.digitize import applique as ap
from threadline_engine.digitize import merrow, patch, paths
from threadline_engine.digitize import stitches as dz
from threadline_engine.digitize.patch import build
from threadline_engine.digitize.paths import flatten
from threadline_engine.digitize.stitches import DigitizeError, generate
from threadline_engine.layout import appliques
from threadline_engine.methods import dispatcher

SHAPES = ("circle", "ellipse", "rectangle", "roundedRect", "shield", "outline")


def made(shape: str = "circle", width: float = 60, height: float = 60, border: float = 3.5, base: str = "fabric",
         outline: list | None = None) -> list:
    if shape == "outline" and outline is None:
        outline = heart(5, 5, 40)
    return build(shape, width, height, border, base, outline)["objects"]


def area(line: list) -> Polygon:
    return Polygon(flatten(line, True)[0])


def size(line: list) -> tuple[float, float, float, float]:
    """A closed line's width, height and middle."""
    x0, y0, x1, y1 = area(line).bounds
    return x1 - x0, y1 - y0, (x0 + x1) / 2, (y0 + y1) / 2


def test_a_fabric_patch_is_a_base_and_an_edge():
    result = build()
    base, edge = result["objects"]
    assert result["warnings"] == []
    assert (base["kind"], base["name"], base["params"]) == ("applique", "Patch base", {"no_cover": True})
    assert (edge["kind"], edge["name"], edge["sew_last"]) == ("satin", "Patch edge", True)
    assert edge["geometry"] == {"nodes": base["geometry"]["outline"], "width_mm": 3.5, "closed": True}
    assert edge["params"]["merrow"] is True and "sew_last" not in base
    assert size(base["geometry"]["outline"]) == pytest.approx((60, 60, 0, 0), abs=0.01)
    # Over the engine's connection, the same shapes.
    out = dispatcher.handle_line(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "patch.build", "params": {}}))
    assert out["result"] == result
    # Sewn: the base, then the edge, last; the cut file has the patch's outline.
    items = placed(result["objects"])
    assert order_of(rows(L.render({"items": items}))) == [0, 1]
    svg, pieces = L.applique_svg({"items": items})
    assert pieces == 1 and "<title>Patch base</title>" in svg
    assert 'width="70.00mm" height="70.00mm"' in svg  # 60 mm across, with the file's 5 mm margins


def test_the_base_stops_twice_and_has_no_cover(tmp_path):
    base = made()[0]
    recs = generate(base)[0]
    assert sum(1 for r in recs if r[2] == pe.STOP) == 2 and recs[-1][2] == pe.STOP
    with_border = generate({**base, "params": {}})[0]
    assert len(with_border) > len(recs) + 500
    assert with_border[: len(recs)] == recs  # the placement and tack-down are an applique's
    # In a design, in the edge's thread: the move after the base's second stop is never sewn, even
    # where the edge starts a little way round, so a hidden travel under it could be.
    first, second = placed(made())
    start = [30 * math.cos(math.radians(12)), 30 * math.sin(math.radians(12))]
    second = {**second, "params": {**second["params"], "start_mm": start}}
    for travel_under in (False, True):
        lay = {"items": [first, second], "travel_under": travel_under}
        r = L.render(lay)
        sewn = rows(r)
        stops = [k for k, row in enumerate(sewn) if row[2] == pe.STOP]
        assert len(stops) == 2, travel_under
        move = next(row for row in sewn[stops[1] + 1:] if row[2] != pe.TRIM)
        assert move[2] == pe.JUMP, travel_under
        for ext in ("pes", "jef"):
            assert machine_pauses(exported(lay, tmp_path, ext, f"base{travel_under}"), ext) == 2


def test_a_thread_patch_is_a_fill_and_an_edge_with_no_stops(tmp_path):
    background, edge = made("rectangle", 60, 40, base="thread")
    assert (background["kind"], background["name"]) == ("fill", "Patch background")
    assert (edge["kind"], edge["sew_last"], edge["params"]["merrow"]) == ("satin", True, True)
    assert size(edge["geometry"]["nodes"]) == pytest.approx((60, 40, 0, 0), abs=0.01)
    assert size(background["geometry"]["outline"]) == pytest.approx((59, 39, 0, 0), abs=0.05)
    lay = {"items": placed([background, edge])}
    r = L.render(lay)
    assert count(r.pattern, pe.STOP) == 0 and order_of(rows(r)) == [0, 1]
    for ext in ("pes", "jef"):
        back = exported(lay, tmp_path, ext, "thread")
        assert count(back, pe.STOP) == 0 and count(back, pe.COLOR_CHANGE) == 0
    # The satin covers the background's edge all round.
    covering = unary_union([LineString(flatten(edge["geometry"]["nodes"], True)[0]).buffer(1.7)])
    assert covering.covers(LineString(flatten(background["geometry"]["outline"], True)[0]))


@pytest.mark.parametrize("shape", SHAPES)
def test_the_edge_covers_the_tack_down(shape):
    # The narrowest edge there is.
    items = placed(made(shape, 60, 50, 2.5))
    r = L.render({"items": items})
    tack = [row for row in at_stops(own(r, 0))[1] if row[2] == pe.STITCH]
    edge_rows = own(r, 1)
    lines = [LineString([a[:2], b[:2]]) for a, b in zip(edge_rows, edge_rows[1:])
             if a[2] == b[2] == pe.STITCH and a[:2] != b[:2]]
    covered = unary_union([ln.buffer(0.35) for ln in lines])  # the thread's width
    bare = [row[:2] for row in tack if not covered.covers(Point(row[:2]))]
    assert tack and not bare, bare[:5]


def test_shapes_and_sizes_are_checked(monkeypatch):
    for kwargs, said in (
        ({"shape": "hexagon"}, "Unknown patch shape"),
        ({"shape": 3}, "Unknown patch shape"),
        ({"base": "paper"}, "Unknown patch base"),
        *(({"width_mm": v}, "Width must be between 20 and 120 mm")
          for v in (19.9, 120.1, "60", True, float("nan"), float("inf"), None)),
        *(({"height_mm": v}, "Height must be between 20 and 120 mm") for v in (19.9, 121, "x")),
        *(({"border_mm": v}, "Border width must be between 2.5 and 6 mm") for v in (2.4, 6.1, "3", False)),
        *(({"shape": "outline", "outline": v}, "outline") for v in (
            None, [], "abc", {"a": 1}, [[0, 0], [10, 0]], [[0, 0], [1, "a"], [2, 2]], [[0, 0, "x"], [9, 0], [9, 9]],
            [[0, 0], [float("nan"), 1], [1, 2]], [[0, 0], [1e9, 0], [0, 1]], [[0, 0], "9 9", [0, 9]],
            [[0, 0, "c", 1], [9, 0], [9, 9]])),
        ({"shape": "outline", "outline": rect(0, 0, 40, 0.01)}, "too thin"),
        ({"shape": "outline", "outline": nodes([(0, 0), (40, 40), (40, 0), (0, 40)])}, "crosses itself"),
        # A comb of 100 long teeth: 10 m of outline, far longer than a patch's edge.
        ({"shape": "outline", "outline": nodes([(k, 0 if k % 2 == 0 else 100) for k in range(100)]
                                               + [(99, -5), (0, -5)])}, "too long"),
    ):
        with pytest.raises(DigitizeError, match=said):
            build(**kwargs)
    # Too many points are refused by their count, before any work on them.
    many = nodes([(math.cos(k / 200 * math.tau) * 30, math.sin(k / 200 * math.tau) * 30) for k in range(1001)])

    def worked_on(*_a, **_k):
        raise AssertionError("the outline was worked on before its points were counted")

    with monkeypatch.context() as m:
        m.setattr(patch, "flatten", worked_on)
        with pytest.raises(DigitizeError, match="at most 1000 points"):
            build("outline", outline=many)
    # A thread patch needs an outline with no neck under 1 mm (a fabric one doesn't shrink it).
    neck = nodes([(0, 0), (30, 0), (30, 14.8), (40, 14.8), (40, 0), (70, 0), (70, 30), (40, 30), (40, 15.2),
                  (30, 15.2), (30, 30), (0, 30)])
    assert build("outline", 70, 30, 3.5, "fabric", neck)["objects"]
    with pytest.raises(DigitizeError, match="pinches"):
        build("outline", 70, 30, 3.5, "thread", neck)
    # Every shape at the smallest and biggest sizes, as wide and as tall as asked (a circle is as
    # wide as it is asked), in the middle of the hoop.
    for shape in SHAPES:
        for w, h in ((20, 20), (120, 120), (120, 20)):
            outline = made(shape, w, h)[0]["geometry"]["outline"]
            tall = w if shape == "circle" else h
            assert size(outline)[:2] == pytest.approx((w, tall), abs=0.02), (shape, w, h)
            if shape != "outline":
                assert size(outline)[2:] == pytest.approx((0, 0), abs=0.02), shape
    # A chosen shape's outline stays where it is, resized to the size asked.
    drawn = rect(10, 20, 70, 60)
    assert size(made("outline", 30, 40, outline=drawn)[0]["geometry"]["outline"]) == pytest.approx((30, 40, 40, 40))
    # The same shapes every time.
    assert build("shield", 60, 70, 3.5, "thread") == build("shield", 60, 70, 3.5, "thread")


@pytest.mark.parametrize("shape", SHAPES)
def test_patches_pass_the_invariants(shape):
    for o in made(shape, 50, 60, base="thread") + made(shape, 50, 60):
        recs = generate(o)[0]
        line = o["geometry"].get("outline") or o["geometry"]["nodes"]
        grow = 1.75 + 0.2 if o["kind"] == "satin" else 0.8
        invariants.assert_sane(recs, inside=area(line).buffer(grow, join_style="mitre"), tolerance_mm=0.6)


# ---------------------------------------------------------------- snapshots


def snapshot_cases() -> dict:
    """The patches moved off the middle: a stitch on the zero line would hash as 0.0 or -0.0, by its
    last digit."""
    def moved(objects: list) -> dict:
        return {"items": [{**it, "transform": {**it["transform"], "x": 47.3, "y": 41.9}} for it in placed(objects)]}

    return {
        "round_60_fabric": moved(build()["objects"]),
        "shield_thread": moved(build("shield", 60, 70, 4.0, "thread")["objects"]),
    }


@pytest.mark.parametrize("name", ["round_60_fabric", "shield_thread"])
def test_patch_snapshots(name):
    check("patch", name, digest_pattern_steady(L.render(snapshot_cases()[name]).pattern))


@pytest.mark.parametrize("seed", [1, 2, 3, 4, 5])
def test_snapshots_do_not_hang_on_the_last_digit_of_a_sine(seed, monkeypatch):
    path = SNAPSHOT_DIR / "patch.json"
    if not path.exists():
        pytest.skip("snapshots not recorded yet")
    recorded = json.loads(path.read_text(encoding="utf-8"))
    exact = snapshot_cases()
    forget_stitches()
    try:
        nudge_trig(monkeypatch, seed, dz, ap, merrow, patch, paths, appliques, shapeops, rotations=True,
                   names=("sin", "cos", "hypot"))
        cases = snapshot_cases()
        assert cases == exact  # the same shapes
        for name, lay in cases.items():
            assert digest_pattern_steady(L.render(lay).pattern) == recorded[name], name
    finally:
        monkeypatch.undo()
        forget_stitches()
