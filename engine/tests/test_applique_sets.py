"""Applique sets (P8-B1): several pieces cut from one fabric stop the machine twice, not twice each."""

from __future__ import annotations

import json
import zipfile

import pyembroidery as pe
import pytest
from shapely.geometry import Polygon
from shapely.ops import unary_union

import invariants
from applique_util import (BLUE, RED, applique, at_stops, count, exported, fill, heart, machine_pauses, nodes,
                           order_of, own, placed, points, rect, rows)
from snapshot_util import SNAPSHOT_DIR, check, digest_pattern_steady, digest_recs_steady
from steady_util import forget_stitches, nudge_trig

from threadline_engine import layout as L
from threadline_engine import project
from threadline_engine.digitize import applique as ap
from threadline_engine.digitize import paths
from threadline_engine.digitize import stitches as dz
from threadline_engine.digitize.patch import build
from threadline_engine.layout import appliques


def three_hearts(set_id: str | None = "s", **changes) -> list:
    """Three hearts side by side in one thread, in a set."""
    return [applique("a", heart(-30, 0, 24), set_id, name="Left", **changes),
            applique("b", heart(0, 0, 24), set_id, name="Middle", **changes),
            applique("c", heart(30, 0, 24), set_id, name="Right", **changes)]


def alone(item: dict) -> dict:
    return {k: v for k, v in item.items() if k != "applique_set"}


def render(items: list, **layout):
    return L.render({"items": items, **layout})


def set_notes(r) -> list[str]:
    return [w["message"] for w in r.warnings if w["code"].startswith("applique_set")]


# ---------------------------------------------------------------- sections() and join_parts()


def _moved(points, kind: str = "c") -> list:
    """Points moved well away from (0, 0), where a stitch would hash as 0.0 or -0.0 by its last
    digit."""
    return nodes([(x + 51.3, y + 42.7) for x, y in points], kind)


_RIGHT = [(3.29, -11.7), (8.07, -13.5), (13.0, -11.7), (14.94, -6.3), (11.06, 2.85)]
_HEART = [[51.3, 34.9, "c"], *_moved(_RIGHT, "s"), [51.3, 56.2, "c"],
          *[[51.3 - x, y + 42.7, "s"] for x, y in _RIGHT[::-1]]]
_SQUARE_40 = _moved([(0, 0), (40, 0), (40, 40), (0, 40)])
_HOLE = _moved([(15, 15), (25, 15), (25, 25), (15, 25)])

#: What applique() sewed before it was split into sections() and join_parts(), as steady digests
#: taken from that code: (outline, holes, params) and the digest.
PINNED = {
    "square": ((_moved([(0, 0), (40, 0), (40, 30), (0, 30)]), [], {}),
               {"records": 1013, "stitches": 1009, "jumps": 2, "trims": 0,
                "sha1": "a17952ffe398181cf9ed26bec955f0e924e4bd2f"}),
    "holed_run_tack": ((_SQUARE_40, [_HOLE], {"tack": "run"}),
                       {"records": 1222, "stitches": 1212, "jumps": 5, "trims": 3,
                        "sha1": "89b6e89f25eb3296de2ad22a615d0099867d38a1"}),
    "heart_start_no_placement": ((_HEART, [], {"start_mm": [61.3, 45.7], "placement": False, "cover_width_mm": 4}),
                                 {"records": 617, "stitches": 615, "jumps": 1, "trims": 0,
                                  "sha1": "3832b725c44e6b500c1894511fe093bbfbf385f9"}),
    "bowtie_zigzag": ((_moved([(0, 0), (20, 20), (20, 0), (0, 20)]), [], {"start_mm": [71.3, 62.7],
                                                                          "spacing_mm": 0.5}),
                      {"records": 635, "stitches": 625, "jumps": 5, "trims": 3,
                       "sha1": "996c7a2c303396dc85991ae1094fcf11fc9debf1"}),
}


@pytest.mark.parametrize("name", sorted(PINNED))
def test_one_applique_is_unchanged(name):
    (outline, holes, params), old = PINNED[name]
    p = ap.AppliqueParams.from_dict(params)
    placement, tack, cover, warnings = ap.sections(outline, p, holes)
    out: list = []
    if p.placement:
        ap.join_parts(out, placement, True)
    ap.join_parts(out, tack, True)
    ap.join_parts(out, cover, False)
    assert (out, warnings) == ap.applique(outline, p, holes)
    assert digest_recs_steady(out) == old
    # A set of one is an ordinary applique.
    one = applique("a", outline, params=params, holes=holes)
    assert render([{**one, "applique_set": "s"}]).pattern.stitches == render([one]).pattern.stitches


# ---------------------------------------------------------------- the set


def test_three_in_a_set_stop_twice(tmp_path):
    items = three_hearts()
    r = render(items)
    assert count(r.pattern, pe.STOP) == 2 and count(r.pattern, pe.COLOR_CHANGE) == 0
    assert count(render([alone(it) for it in items]).pattern, pe.STOP) == 6
    # All the placements, a stop, all the tack-downs, a stop, all the covers, each in the sewing order.
    parts = at_stops(rows(r))
    assert [order_of(p) for p in parts] == [[0, 1, 2]] * 3
    assert [b.sources for b in r.blocks] == [[(0, 0), (1, 0), (2, 0)]]
    # Each member's own stitches are the ones it sews on its own, none made again.
    for i, it in enumerate(items):
        assert points(own(r, i)) == points(rows(render([alone(it)])))
    # The moves between pieces are never sewn: after a stop it jumps there, and long moves are trimmed.
    all_rows = rows(r)
    for a, b in zip(all_rows, all_rows[1:]):
        if a[2] == pe.STOP:
            assert b[2] == pe.JUMP
        if a[2] == b[2] == pe.STITCH and a[3] != b[3]:
            assert ((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** 0.5 < 0.31
    sewn = [k for k, row in enumerate(all_rows) if row[2] == pe.STITCH]
    moves = [(i, j) for i, j in zip(sewn, sewn[1:]) if all_rows[i][3] != all_rows[j][3]
             and not any(row[2] == pe.STOP for row in all_rows[i:j])]  # the machine cuts at a stop
    assert len(moves) >= 6  # between the three, in each of the three parts
    for i, j in moves:
        a, b = all_rows[i], all_rows[j]
        if ((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** 0.5 > 3.0:
            assert any(row[2] == pe.TRIM for row in all_rows[i:j])
    # Through the files: twice in all, not six times.
    for ext in ("pes", "jef"):
        assert machine_pauses(exported({"items": items}, tmp_path, ext, "set"), ext) == 2
        assert machine_pauses(exported({"items": [alone(it) for it in items]}, tmp_path, ext, "each"), ext) == 6


def test_a_member_without_placement_adds_none():
    items = three_hearts()
    items[1] = {**items[1], "params": {"placement": False}}
    r = render(items)
    assert count(r.pattern, pe.STOP) == 2
    assert [order_of(p) for p in at_stops(rows(r))] == [[0, 2], [0, 1, 2], [0, 1, 2]]
    # With no placement line at all, there is only the stop after the tack-downs.
    r = render(three_hearts(params={"placement": False}))
    assert count(r.pattern, pe.STOP) == 1
    assert [order_of(p) for p in at_stops(rows(r))] == [[0, 1, 2], [0, 1, 2]]


def test_members_apart_or_in_other_threads_sew_alone_with_a_note():
    left, middle, right = three_hearts()
    square = fill("x", rect(-10, 20, 10, 40), name="Square")
    # Apart: Left stops twice on its own; Middle and Right, side by side, share two stops.
    r = render([left, square, middle, right])
    assert count(r.pattern, pe.STOP) == 4
    (note,) = set_notes(r)
    assert note.startswith("Middle ") and "Square is sewn between" in note and "Left" in note
    assert "Order & colors" in note
    # In another thread (its own, or changed in Order & colors): it is named, and it splits the others.
    for recolored in ({**middle, "thread": BLUE}, {**middle, "threads": [BLUE]}):
        r = render([left, recolored, right])
        assert count(r.pattern, pe.STOP) == 6
        (note,) = set_notes(r)
        assert note.startswith("Middle ") and "different thread" in note and "same thread as Left" in note
        assert "before it and after it" in note
    # At the end of the set it stops on its own, and the others still share their two.
    r = render([left, middle, {**right, "thread": BLUE}])
    assert count(r.pattern, pe.STOP) == 4
    (note,) = set_notes(r)
    assert note.startswith("Right ") and "different thread" in note and "before it and after it" not in note
    # Two members in two threads: the second is named.
    r = render([left, {**middle, "thread": BLUE}])
    (note,) = set_notes(r)
    assert count(r.pattern, pe.STOP) == 4 and note.startswith("Middle ") and "different thread" in note
    # Apart as well as in another thread: recoloring it isn't enough, so the note says to move it too.
    (note,) = set_notes(render([left, middle, square, {**right, "thread": BLUE}]))
    assert note.startswith("Right ") and "different thread" in note and "move it next to" in note
    # Two recolored side by side share two stops of their own, and one note says so for both.
    fourth = applique("d", heart(60, 0, 24), "s", name="Far")
    r = render([left, middle, {**right, "thread": BLUE}, {**fourth, "thread": BLUE}])
    (note,) = set_notes(r)
    assert count(r.pattern, pe.STOP) == 4
    assert note.startswith("Right and Far are ") and "stops for them on their own" in note
    assert "same thread as Left" in note
    # Together in one thread, there is nothing to say; the notes are worked out on every render.
    assert set_notes(render([left, middle, right])) == []
    lay = {"items": [left, square, middle, right]}
    assert set_notes(L.render(lay)) == set_notes(L.render(lay)) != []


def test_an_inserted_stop_stays_on_its_stitch():
    for member, no_cover in ((1, False), (0, True), (1, True)):
        items = three_hearts()
        if no_cover:
            items[member] = {**items[member], "params": {"no_cover": True}}
        r = render(items)

        def counted(rendered, i: int) -> int:
            """The records the app counts for an item (design/layout.ts insertAt)."""
            return 1 + max(row[4] for row in rows(rendered) if row[3] == i)

        # In a set a member keeps its own record numbers, so the app's count matches the engine's.
        assert counted(r, member) == counted(render([alone(items[member])]), 0), (member, no_cover)
        tack = [row for row in at_stops(rows(r))[1] if row[3] == member and row[2] == pe.STITCH and row[4] >= 0]
        src = tack[len(tack) // 2][4]
        stop = {"op": "insert", "after": src, "command": "stop", "n": counted(r, member)}
        r2 = render([{**it, "ops": [stop]} if k == member else it for k, it in enumerate(items)])
        assert count(r2.pattern, pe.STOP) == 3
        after = rows(r2)
        k = next(k for k, row in enumerate(after) if row[3] == member and row[4] == src and row[2] == pe.STITCH)
        assert after[k + 1][2] == pe.STOP and after[k + 1][4] == -1 and after[k + 1][:2] == after[k][:2]
        assert not [w for w in r2.warnings if "left out" in w["message"]]


def test_the_cut_file_has_every_member():
    items = three_hearts()
    svg, pieces = L.applique_svg({"items": items})
    assert pieces == 3 and svg.count("<path ") == 3
    for name in ("Left", "Middle", "Right"):
        assert f"<title>{name}</title>" in svg
    assert svg == L.applique_svg({"items": [alone(it) for it in items]})[0]


def test_sort_colors_keeps_a_set_whole():
    """Sort colors would move Left up to the red before it, but not Right, which lies on the blue
    square: as one block, the set moves whole or not at all."""
    red = fill("r", rect(-70, -5, -60, 5), name="Far")
    blue = fill("u", rect(22, -4, 38, 8), BLUE, name="Under Right")
    left = applique("a", heart(-30, 0, 20), "s")
    right = applique("b", heart(30, 0, 20), "s")
    r = render([red, blue, left, right], color_sort=True)
    assert count(r.pattern, pe.STOP) == 2
    assert [t.hex_color() for t in r.pattern.threadlist] == [RED["color"], BLUE["color"], RED["color"]]
    assert r.blocks[-1].sources == [(2, 0), (3, 0)]


def test_a_set_passes_the_invariants():
    items = three_hearts()
    area = unary_union([Polygon(paths.flatten(it["geometry"]["outline"], True)[0]) for it in items])
    sewn = [row[:3] for row in rows(render(items))]
    # The cover is 3 mm wide on the edge: half of it, and its edge pad, reach outside the shape.
    invariants.assert_sane(sewn, inside=area.buffer(1.6, join_style="mitre"), tolerance_mm=0.6)
    invariants.assert_deterministic(lambda: render(items).pattern.stitches)


# ---------------------------------------------------------------- what a project needs


def test_projects_name_the_features(tmp_path):
    def features(items: list) -> set[str]:
        out = project.save(str(tmp_path / "f"), {"title": "f", "layout": {"items": items}, "images": []})
        with zipfile.ZipFile(out["path"]) as z:
            return set(json.loads(z.read("project.json"))["features"])

    a = applique("a", rect(0, 0, 20, 20), "s")
    b = applique("b", rect(30, 0, 50, 20), "s")
    assert "applique_sets" in features([a, b])
    assert "applique_sets" not in features([a])  # a set of one is an ordinary applique
    assert "applique_sets" not in features([a, {**b, "applique_set": "t"}])
    skip = applique("a", rect(0, 0, 20, 20), params={"cover_under": "skip"})
    assert "applique_cover_skip" in features([skip])
    assert "applique_cover_skip" not in features([applique("a", rect(0, 0, 20, 20), params={"cover_under": "keep"})])
    assert "applique_open_edges" in features([applique("a", rect(0, 0, 20, 20), params={"open_edges": [1]})])
    assert "applique_open_edges" not in features([applique("a", rect(0, 0, 20, 20), params={"open_edges": []})])
    assert {"applique_no_cover", "satin_merrow", "satin_ribbons"} <= features(placed(build()["objects"]))
    # Drawing the design never writes the worked-out gaps into it.
    lay = {"items": [skip, fill("f", rect(10, -5, 30, 25))]}
    before = json.dumps(lay)
    L.render(lay)
    assert json.dumps(lay) == before


# ---------------------------------------------------------------- snapshots


def _hearts_turned() -> list:
    """Moved off the middle (a stitch on the zero line would hash as 0.0 or -0.0, by its last
    digit), and the middle one turned."""
    items = [{**it, "transform": {**it["transform"], "x": 61.7, "y": 47.3}} for it in three_hearts()]
    items[1] = {**items[1], "transform": {**items[1]["transform"], "rotate": 15}}
    return items


SNAPSHOT_CASES = {"three_hearts": {"items": _hearts_turned()}}


@pytest.mark.parametrize("name", sorted(SNAPSHOT_CASES))
def test_applique_set_snapshots(name):
    check("applique_sets", name, digest_pattern_steady(L.render(SNAPSHOT_CASES[name]).pattern))


@pytest.mark.parametrize("seed", [1, 2, 3, 4, 5])
def test_snapshots_do_not_hang_on_the_last_digit_of_a_sine(seed, monkeypatch):
    path = SNAPSHOT_DIR / "applique_sets.json"
    if not path.exists():
        pytest.skip("snapshots not recorded yet")
    recorded = json.loads(path.read_text(encoding="utf-8"))
    forget_stitches()
    try:
        nudge_trig(monkeypatch, seed, dz, ap, appliques, paths, rotations=True, names=("sin", "cos", "hypot"))
        for name, lay in SNAPSHOT_CASES.items():
            assert digest_pattern_steady(L.render(lay).pattern) == recorded[name], name
        for name, ((outline, holes, params), old) in PINNED.items():
            got = ap.applique(outline, ap.AppliqueParams.from_dict(params), holes)[0]
            assert digest_recs_steady(got) == old, name
    finally:
        monkeypatch.undo()
        forget_stitches()
