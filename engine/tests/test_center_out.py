"""Sewing from the center out, for caps (P8-C3): shapes in each color, from the middle of the
design outward, and lettering from its middle letter."""

from __future__ import annotations

import json
import math
import random
import zipfile

import pyembroidery as pe
import pytest

from snapshot_util import SNAPSHOT_DIR, check, digest_pattern_steady
from steady_util import forget_stitches, nudge_trig
from threadline_engine import layout, lettering, project
from threadline_engine.digitize import paths as dpaths
from threadline_engine.digitize import stitches as dz
from threadline_engine.digitize.lines import builtin as line_builtin
from threadline_engine.layout import appliques
from threadline_engine.layout import joins as layout_joins
from threadline_engine.layout import order as layout_order
from threadline_engine.layout import text as text_pipeline

from test_fontbuild import _build, _font_ref, _letter_file, _rows
from test_lettering import font_path  # noqa: F401  (a tiny font built in the test: I, O, X and space)

RED = {"color": "#cc2222", "name": "Red", "catalog": "", "brand": ""}
BLUE = {"color": "#2222cc", "name": "Blue", "catalog": "", "brand": ""}
M = pe.COMMAND_MASK


def ring(i, cx, cy, r=4, thread=RED, **item) -> dict:
    """A small square running line round (cx, cy): it sews exactly its corners."""
    nodes = [[cx - r, cy - r, "c"], [cx + r, cy - r, "c"], [cx + r, cy + r, "c"], [cx - r, cy + r, "c"]]
    return {"id": i, "kind": "run", "geometry": {"nodes": nodes, "closed": True}, "params": {}, "thread": thread,
            "transform": {}, "threads": [], "ops": [], **item}


def line(i, a, b, thread=RED, **item) -> dict:
    return {"id": i, "kind": "run", "geometry": {"nodes": [[*a, "c"], [*b, "c"]]}, "params": {}, "thread": thread,
            "transform": {}, "threads": [], "ops": [], **item}


def patch_piece(i, cx, thread=RED, **item) -> dict:
    nodes = [[cx - 4, -4, "c"], [cx + 4, -4, "c"], [cx + 4, 4, "c"], [cx - 4, 4, "c"]]
    return {"id": i, "kind": "applique", "geometry": {"outline": nodes}, "params": {}, "thread": thread,
            "transform": {}, "threads": [], "ops": [], **item}


def lay(*items, **extra) -> dict:
    return {"items": list(items), "merge_colors": False, "color_sort": False, "basting": {"enabled": False}, **extra}


def center_out(*items, ids=None, **extra) -> dict:
    return layout.center_out_order(lay(*items, **extra), ids)


def order_of(*items) -> list:
    return center_out(*items)["order"]


# ---------------------------------------------------------------- shapes


def test_items_in_one_thread_go_nearest_the_middle_first():
    row = [ring(i, x, 0) for i, x in zip("abcde", (-40, -20, 0, 20, 40))]
    got = center_out(*row)
    # Equally near on both sides and level: the order they already had.
    assert got["order"] == ["c", "b", "d", "a", "e"]
    assert got["moved"] == ["c", "d", "a"]  # the ones whose place changed (b and e keep theirs)
    # The middle is the design's, not the hoop's: here it's at x = 40.
    shifted = [ring(i, x, 0) for i, x in zip("abcd", (10, 30, 50, 70))]
    assert order_of(*shifted) == ["b", "c", "a", "d"]
    # Equally near: the lower one first (bottom up, for a cap), whatever their order.
    assert order_of(ring("high", -20, -10), ring("low", 20, 10)) == ["low", "high"]
    # Measured by what sews: a shape moved with its transform sews where it moved to.
    moved = [ring("a", 0, 0, transform={"x": 50}), ring("b", -20, 0), ring("c", 20, 0), ring("e", -60, 0)]
    assert order_of(*moved) == ["b", "c", "a", "e"]  # a sews at x = 50: the middle of it all is -5


def test_overlapping_items_keep_their_order():
    a, b, c = ring("a", 40, 0), line("b", (0, 0), (40, 0)), ring("c", -40, 0)
    # b is nearer the middle than a, but it crosses a and sews after it: it stays after it.
    assert order_of(a, b, c) == ["a", "b", "c"]
    apart = line("b", (0, 6), (40, 6))
    assert order_of(a, apart, c) == ["b", "a", "c"]


def test_thread_runs_are_not_mixed():
    items = [ring("a", -30, 0), ring("b", 0, 0), ring("blue", -30, 20, thread=BLUE), ring("c", 30, 0), ring("d", 10, 20)]
    got = order_of(*items)
    assert got == ["b", "a", "blue", "d", "c"]
    threads = {it["id"]: it["thread"]["color"] for it in items}
    assert [threads[i] for i in got] == [it["thread"]["color"] for it in items]  # color order unchanged
    # A color changed in Order & colors counts: it's the thread the shape sews in.
    recolored = [ring("a", -30, 0, threads=[BLUE]), ring("b", 0, 0), ring("c", 30, 0)]
    assert order_of(*recolored) == ["a", "b", "c"]


def test_every_kind_of_item_in_one_thread_moves(font_path):  # noqa: F811
    text = {"id": "t", "kind": "text", "text": "I", "font": {"path": font_path, "index": 0}, "size_mm": 10,
            "spacing_mm": 0, "style": "satin", "shape": {"type": "line"}, "monogram": False, "thread": RED,
            "transform": {}, "threads": [], "ops": []}
    assert order_of(ring("a", -30, 0), ring("b", 30, 0), text) == ["t", "a", "b"]
    two_colors = {**text, "letter_edits": {"0": {"thread": BLUE}}, "shadow": {"dx_mm": 1, "dy_mm": 1, "thread": RED}}
    # In two threads it doesn't move, and nothing moves across it.
    assert order_of(ring("a", -30, 0), ring("b", 30, 0), two_colors, ring("c", 60, 0), ring("d", -1, 0)) == \
        ["b", "a", "t", "d", "c"]


def test_a_branch_moves_as_one_block():
    """The branch's shapes stay side by side, in their order, and nothing lands between them,
    though one is nearer the middle than the single shape and one farther."""
    marker = ring("blue", -60, 30, thread=BLUE)  # the middle of it all is at about x = -1
    m1 = line("m1", (-4, 0), (4, 0), branch="B")
    m2 = line("m2", (4, 0), (60, 0), branch="B")
    single = ring("s", -20, 20, r=2)
    assert order_of(marker, m1, m2, single) == ["blue", "s", "m1", "m2"]
    # "Sew in the shortest order" keeps it whole too.
    first = ring("first", -100, 0, r=1)
    n1, n2 = line("n1", (-90, 0), (-85, 0), branch="N"), line("n2", (0, 0), (5, 0), branch="N")
    near = ring("near", -83, 0, r=1)
    got = layout.optimize_order(lay(first, n1, n2, near))["order"]
    assert got.index("n2") == got.index("n1") + 1


@pytest.mark.parametrize("command", ["center_out", "shortest"])
def test_an_applique_set_stays_together(command):
    """The appliques of a set move as one block, in their order, with nothing between them
    (the set pass sews them interleaved)."""
    if command == "center_out":
        items = [ring("marker", -20, 30, thread=BLUE), patch_piece("a1", 20, applique_set="s"),
                 patch_piece("a2", 60, applique_set="s"), patch_piece("other", 34)]
        assert appliques.set_runs(items) == [[1, 2]]
        assert order_of(*items) == ["marker", "other", "a1", "a2"]
    else:
        items = [patch_piece("first", -100), patch_piece("a1", -60, applique_set="s"),
                 patch_piece("a2", 60, applique_set="s"), patch_piece("other", -40)]
        assert layout.optimize_order(lay(*items))["order"] == ["first", "a1", "a2", "other"]
        moved = [patch_piece("first", -100), patch_piece("other", 60), patch_piece("a1", -60, applique_set="s"),
                 patch_piece("a2", -40, applique_set="s")]
        assert layout.optimize_order(lay(*moved))["order"] == ["first", "a1", "a2", "other"]


def test_a_shape_that_sews_last_never_moves_ahead():
    items = [ring("a", 40, 0), ring("edge", 0, 0, sew_last=True), ring("b", -40, 0)]
    assert order_of(*items) == ["a", "edge", "b"]
    assert order_of(*[{**it, "sew_last": False} for it in items]) == ["edge", "a", "b"]
    shortest = [ring("first", 0, 0, r=1), ring("far", 60, 0, r=1), ring("edge", 5, 0, r=1, sew_last=True),
                ring("after", 62, 0, r=1)]
    assert layout.optimize_order(lay(*shortest))["order"] == ["first", "far", "after", "edge"]
    free = [{**it, "sew_last": False} for it in shortest]
    assert layout.optimize_order(lay(*free))["order"] == ["first", "edge", "far", "after"]


def test_ties_are_settled_the_same_on_every_computer(monkeypatch):
    """Equally good choices go in the order the shapes had, even when the last digit of each
    needle point is off (what another computer's maths can give), in both commands."""
    real = layout_order._pieces

    def nudged(seed):
        rng = random.Random(seed)

        def off(v):
            return math.nextafter(v, rng.choice((-math.inf, v, math.inf)))

        def pieces(r, items):
            out = real(r, items)
            for piece in out:
                piece.recs = [(off(x), off(y), c) for x, y, c in piece.recs]
                if piece.ends:
                    piece.ends = tuple((off(x), off(y)) for x, y in piece.ends)
            return out

        return pieces

    mirrored = [ring("a", -20.3, 0.1), ring("b", 20.3, 0.1), ring("c", -41.7, 0.1), ring("d", 41.7, 0.1)]
    # From the end of "first" (0, 0), "a" and "b" both start 10.3 mm away.
    shortest = [line("first", (-1, 0), (0, 0)), line("c", (50, 50), (51, 50)), line("a", (10.3, 0), (11.3, 0)),
                line("b", (0, 10.3), (0, 11.3))]
    for seed in range(1, 21):
        monkeypatch.setattr(layout_order, "_pieces", nudged(seed))
        assert order_of(*mirrored) == ["a", "b", "c", "d"], seed
        assert layout.optimize_order(lay(*shortest))["order"] == ["first", "a", "b", "c"], seed


def test_center_out_names_the_texts_to_change(font_path):  # noqa: F811
    t1 = _text(font_path, "IO")
    t2 = {**_text(font_path, "XO"), "id": "t2", "transform": {"y": 30}}
    items = [ring("a", -30, -30, thread=BLUE), t1, t2]
    assert center_out(*items)["texts"] == ["t", "t2"]
    assert center_out(*items, ids=["a"])["texts"] == ["t", "t2"]  # no text selected: every text
    assert center_out(*items, ids=["t2", "a"])["texts"] == ["t2"]
    assert center_out(ring("a", 0, 0))["texts"] == []
    with pytest.raises(layout.LayoutError):
        layout.center_out_order({"items": []})


def test_the_engine_answers_layout_center_out():
    from threadline_engine.methods.layouts import dispatcher

    row = [ring(i, x, 0) for i, x in zip("abc", (-20, 0, 20))]
    got = dispatcher._methods["layout.center_out"](layout=lay(*row), ids=["a"])
    assert got == {"order": ["b", "a", "c"], "moved": ["b", "a"], "texts": []}


# ---------------------------------------------------------------- lettering


def _text(font, text="IOXIO", **kw) -> dict:
    font = font if isinstance(font, dict) else {"path": str(font), "index": 0}
    return {"id": "t", "kind": "text", "text": text, "font": font, "size_mm": 12, "spacing_mm": 0, "style": "satin",
            "shape": {"type": "line"}, "monogram": False, "thread": RED, "transform": {}, "threads": [], "ops": [], **kw}


def _out(font, text="IOXIO", **kw) -> dict:
    return _text(font, text, sew_order="center_out", **kw)


def _parts(item) -> list:
    """The letter parts as the design shows them, in sewing order."""
    return layout.render_summary(lay(item))["items"][0]["letters"]


def _letters_sewn(item) -> list:
    got = []
    for p in _parts(item):
        if not got or got[-1] != p["letter"]:
            got.append(p["letter"])
    return got


def _records(item) -> list:
    return [(x / 10, y / 10, c & M) for x, y, c in layout.render(lay(item)).pattern.stitches]


def _transitions(item) -> list:
    """Between each letter part and the next, as sewn: (from letter, to letter, the records between)."""
    recs, parts = _records(item), _parts(item)

    def at(p, after):
        for k in range(after, len(recs)):
            if recs[k][2] == pe.STITCH and math.dist(recs[k][:2], p) < 0.0072:  # (shown to 0.01 mm)
                return k
        raise AssertionError(f"no stitch at {p} after {after}")

    starts, k = [], 0
    for p in parts:
        k = at(p["start"], k)
        starts.append(k)
    out = []
    for n in range(1, len(parts)):
        last = max(j for j in range(starts[n]) if recs[j][2] == pe.STITCH)
        assert math.dist(recs[last][:2], parts[n - 1]["end"]) < 0.0072  # the part before ends there
        out.append((parts[n - 1]["letter"], parts[n]["letter"], [c for *_, c in recs[last + 1:starts[n]]]))
    return out


def test_lettering_sews_its_middle_letter_first(font_path):  # noqa: F811
    assert _letters_sewn(_out(font_path)) == [2, 3, 4, 1, 0]
    assert _letters_sewn(_out(font_path, "IOXI")) == [2, 3, 1, 0]
    assert _letters_sewn(_out(font_path, "I")) == [0]
    # Each line on its own, the top line first.
    assert _letters_sewn(_out(font_path, "IO\nXOI")) == [1, 0, 3, 4, 2]
    # A monogram's middle (big) letter first; stacked letters from the middle of the column down,
    # then up; round an arch, from the top of the curve.
    assert _letters_sewn(_out(font_path, "IOI", monogram=True)) == [1, 2, 0]
    assert _letters_sewn(_out(font_path, vertical=True)) == [2, 3, 4, 1, 0]
    assert _letters_sewn(_out(font_path, shape={"type": "arc_up", "radius_mm": 40})) == [2, 3, 4, 1, 0]


@pytest.mark.parametrize("text, size", [("IOXIO", 12), ("II", 8)])
def test_the_way_back_to_the_middle_is_one_trimmed_jump(font_path, text, size):  # noqa: F811
    """From the last letter back to the one before the middle: one trim and one jump, even when
    the letters are so close that a normal move that short isn't trimmed ("II" at 8 mm)."""
    n = len(text)
    back = (n - 1, n // 2 - 1)
    item = _out(font_path, text, size_mm=size)
    found = [between for a, b, between in _transitions(item) if (a, b) == back]
    assert found == [[pe.TRIM, pe.JUMP]]
    if text == "II":  # the same move going on to the right is short enough to be left untrimmed
        gap = next(math.dist(a["end"], b["start"]) for a, b in zip(_parts(item), _parts(item)[1:]))
        assert gap < dz.TRIM_TRAVEL_MM, gap


def test_each_letter_starts_where_the_one_sewn_before_ended(font_path):  # noqa: F811
    parts = _parts(_out(font_path))
    ends_and_starts = [math.dist(a["end"], b["start"]) for a, b in zip(parts, parts[1:])]
    # Every move but the one back to the middle is short: each ends toward the next sewn.
    back = [k for k, (a, b) in enumerate(zip(parts, parts[1:])) if (a["letter"], b["letter"]) == (4, 1)]
    assert len(back) == 1 and all(d < 5 for k, d in enumerate(ends_and_starts) if k not in back), ends_and_starts


def test_center_out_keeps_your_color_order(font_path):  # noqa: F811
    blue = {"0": {"thread": BLUE}, "1": {"thread": BLUE}}
    item = _out(font_path, letter_edits=blue)
    assert _letters_sewn(item) == [1, 0, 2, 3, 4]  # blue from the middle, then red from the middle
    normal = layout.render_summary(lay(_text(font_path, letter_edits=blue)))
    out = layout.render_summary(lay(item))
    colors = lambda s: [s["threads"][b["thread"]]["color"] for b in s["blocks"]]  # noqa: E731
    assert colors(out) == colors(normal) == ["#2222cc", "#cc2222"]


def test_a_stitch_font_keeps_its_color_order(tmp_path):
    files = [(_letter_file(tmp_path / c, [("#000000", _rows(6, 8)), ("#cc2222", _rows(2, 2, 2, 3))]), c)
             for c in "ABC"]
    r, _ = _build(files, "TwoColors")
    font = _font_ref(r["path"], "TwoColors")
    assert [(p["letter"], p["index"]) for p in _parts(_text(font, "ABC"))] == [(0, 0), (1, 2), (2, 4), (0, 1), (1, 3), (2, 5)]
    assert [(p["letter"], p["index"]) for p in _parts(_out(font, "ABC"))] == [(1, 2), (2, 4), (0, 0), (1, 3), (2, 5), (0, 1)]
    colors = lambda item: [layout.render_summary(lay(item))["threads"][b["thread"]]["color"]  # noqa: E731
                           for b in layout.render_summary(lay(item))["blocks"]]
    assert colors(_out(font, "ABC")) == colors(_text(font, "ABC"))
    # Even with both its colors changed to one thread, the font's first color sews first.
    one = {"threads": [BLUE, BLUE]}
    assert [p["index"] for p in _parts(_out(font, "ABC", **one))] == [2, 4, 0, 3, 5, 1]


def test_letter_numbers_are_unchanged(font_path):  # noqa: F811
    numbered = lambda item: sorted((p["index"], p["letter"], p["line"]) for p in _parts(item))  # noqa: E731
    assert numbered(_out(font_path, "IO\nXOI")) == numbered(_text(font_path, "IO\nXOI"))
    # A chosen start dot stays on its letter, wherever that letter sews.
    plain = {p["index"]: p for p in _parts(_text(font_path))}
    ring0 = plain[0]["ring"]
    spot = max(ring0, key=lambda q: (q[1], -q[0]))  # the bottom left of the first I
    spot4 = max(plain[4]["ring"], key=lambda q: (-q[1], q[0]))  # the top right of the last O
    chosen = {"0": {"start_mm": spot}, "4": {"end_mm": spot4}}
    for item in (_text(font_path, letters=chosen), _out(font_path, letters=chosen)):
        got = {p["index"]: p for p in _parts(item)}
        assert math.dist(got[0]["start"], spot) < 1.0
        assert math.dist(got[4]["end"], spot4) < 1.5
    # Break into shapes makes them in the same sewing order, each keeping its number.
    shapes = layout.text_to_shapes(_out(font_path))["objects"]
    assert [o["name"] for o in shapes] == [f"IOXIO {n}" for n in (3, 4, 5, 2, 1)]
    assert [o["name"] for o in layout.text_to_shapes(_text(font_path))["objects"]] == [f"IOXIO {n}" for n in range(1, 6)]


def test_normal_order_is_untouched(font_path):  # noqa: F811
    for kw in ({}, {"letter_edits": {"1": {"thread": BLUE}}}, {"monogram": True, "text": "IOI"}):
        plain = _records(_text(font_path, **kw))
        assert _records(_text(font_path, sew_order="normal", **kw)) == plain
        assert _records(_text(font_path, sew_order="sideways", **kw)) == plain
        assert [p["letter"] for p in _parts(_text(font_path, **kw))] == sorted(p["letter"] for p in _parts(_text(font_path, **kw)))
    assert _records(_out(font_path, "I")) == _records(_text(font_path, "I"))  # one letter: the same


def test_projects_name_the_features(font_path, tmp_path):  # noqa: F811
    assert "text_center_out" in project._features({"items": [_out(font_path)]})
    assert "text_center_out" not in project._features({"items": [_text(font_path, sew_order="normal")]})
    saved = project.save(str(tmp_path / "caps"), {"layout": lay(_out(font_path))})
    with zipfile.ZipFile(saved["path"]) as z:
        assert "text_center_out" in json.loads(z.read("project.json"))["features"]
    assert project.open_project(saved["path"])["layout"]["items"][0]["sew_order"] == "center_out"


# ---------------------------------------------------------------- snapshots


def _motif(i, x, name, y=0) -> dict:
    return {"id": i, "kind": "run", "thread": RED, "transform": {}, "threads": [], "ops": [],
            "geometry": {"nodes": [[x - 9, y + 8, "s"], [x, y - 8, "s"], [x + 9, y + 8, "s"]]},
            "params": {"style": "motif", "motif": name, "motif_mm": 6, "motif_width_mm": 4}}


def _three_motifs() -> dict:
    # The outer two are equally far from the middle: the lower one (left) goes first.
    items = [_motif("right", 30, "wave"), _motif("left", -30, "wave", 4), _motif("middle", 0, "scallop")]
    order = layout.center_out_order(lay(*items))["order"]
    assert order == ["middle", "left", "right"]
    by_id = {it["id"]: it for it in items}
    return lay(*[by_id[i] for i in order])


CASES = {
    "five_letters": lambda font: lay(_out(font)),
    "three_motifs": lambda font: _three_motifs(),
}


@pytest.mark.parametrize("name", sorted(CASES))
def test_snapshots(name, font_path):  # noqa: F811
    check("center_out", name, digest_pattern_steady(layout.render(CASES[name](font_path)).pattern))


@pytest.mark.parametrize("seed", [1, 2, 3, 4, 5])
def test_snapshots_do_not_hang_on_the_last_digit_of_a_sine(seed, font_path, monkeypatch):  # noqa: F811
    recorded = json.loads((SNAPSHOT_DIR / "center_out.json").read_text(encoding="utf-8"))
    forget_stitches()
    try:
        nudge_trig(monkeypatch, seed, dz, dpaths, line_builtin, layout_order, layout_joins,
                   text_pipeline, lettering.place, lettering.glyphs, rotations=True,
                   names=("sin", "cos", "hypot", "dist"))
        for name in sorted(CASES):
            got = digest_pattern_steady(layout.render(CASES[name](font_path)).pattern)
            assert got == recorded[name], name
    finally:
        monkeypatch.undo()
        forget_stitches()
