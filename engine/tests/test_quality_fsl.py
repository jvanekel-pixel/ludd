"""The wash-away fabric choice and the lace checks (quality_fsl.py): once the stabilizer washes
away, only thread holds a freestanding design together."""

import json
import math

import pytest
from shapely.geometry import LineString, Point

from threadline_engine import design, fabrics, layout, quality_fsl
from threadline_engine.digitize import stitches as dz
from threadline_engine.digitize.stitches import STITCH, generate
from threadline_engine.methods import dispatcher

THREAD = {"color": "#1f3a93", "name": "Navy", "catalog": "", "brand": ""}
WHITE = {"color": "#f4f4f4", "name": "White", "catalog": "", "brand": ""}
SQUARE = [(0, 0), (40, 0), (40, 40), (0, 40)]
WHY_PIECES = "Once the stabilizer washes away, only thread holds the design together."
FIX_PIECES = "Overlap the loose part with the rest, or add a line or border that touches both."


def _nodes(points, kind="c"):
    return [[x, y, kind] for x, y in points]


def _circle(r, middle=(0.0, 0.0), n=8):
    """A smooth circle, as the Shapes menu (and make_samples) draws one: eight curve points."""
    return [[middle[0] + r * math.cos(2 * math.pi * i / n), middle[1] + r * math.sin(2 * math.pi * i / n), "s"]
            for i in range(n)]


def _item(i, kind, geometry, params=None, thread=THREAD, **extra):
    return {"id": i, "kind": kind, "geometry": geometry, "params": params or {}, "thread": thread, "transform": {},
            "threads": [], "ops": [], **extra}


def _lace(i, outline, lattice="grid", holes=(), **extra):
    outline = outline if outline and len(outline[0]) == 3 else _nodes(outline)
    geometry = {"outline": outline, **({"holes": list(holes)} if holes else {})}
    return _item(i, "fill", geometry, {"pattern": "lace", "lace_lattice": lattice}, **extra)


def _ribbon(i, nodes, width, closed=True, **extra):
    nodes = nodes if len(nodes[0]) == 3 else _nodes(nodes)
    return _item(i, "satin", {"nodes": nodes, "width_mm": width, **({"closed": True} if closed else {})}, **extra)


def _run(i, points, style="triple", closed=False, params=None, **extra):
    geometry = {"nodes": points if len(points[0]) == 3 else _nodes(points), **({"closed": True} if closed else {})}
    return _item(i, "run", geometry, {"style": style, **(params or {})}, **extra)


def _on_wash_away(*items, **more):
    return {"fabric": "fsl", "items": list(items), **more}


def _call(method, params):
    answer = dispatcher.handle_line(json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}))
    assert "error" not in answer, answer
    return answer["result"]


def _lace_checks(lay):
    """The lace checks as the app gets them (layout.check)."""
    return [c for c in _call("layout.check", {"layout": lay})["checks"] if c["code"].startswith("fsl_")]


def _by_code(checks, code):
    found = [c for c in checks if c["code"] == code]
    assert len(found) == 1, (code, checks)
    return found[0]


TWO_MOTIFS = (_ribbon("big", _circle(8, (0, 0)), 2.5), _ribbon("small", _circle(4, (30, 0)), 2.0))


def _ornament(border=True):
    """The "Lace ornament" sample: a 60 mm circle in honeycomb lace, a 3 mm satin border and a small
    hanging ring, on the wash-away fabric."""
    circle = _circle(30)
    items = [_lace("lace", circle, "honeycomb", thread=WHITE)]
    if border:
        items.append(_ribbon("border", circle, 3.0, thread=WHITE))
    items.append(_ribbon("ring", _circle(3, (0.0, -33.0)), 2.0, thread=WHITE))
    return _on_wash_away(*items, title="Lace ornament")


# ---------------------------------------------------------------- the fabric


def test_the_fabric_is_listed_with_its_stabilizer():
    listed = _call("fabrics.list", {})
    (fsl,) = [f for f in listed if f["id"] == "fsl"]
    assert {k: fsl[k] for k in ("id", "name", "examples", "density", "pull_comp_mm", "underlay", "stabilizer",
                                "topping", "freestanding")} == {
        "id": "fsl", "name": "Wash-away stabilizer only (freestanding lace)",
        "examples": "Ornaments, bookmarks, lace edging", "density": 1.0, "pull_comp_mm": 0.1, "underlay": "heavy",
        "stabilizer": "Two layers of fibrous wash-away stabilizer, hooped drum-tight (not the clear film kind)",
        "topping": None, "freestanding": True}
    assert [f["id"] for f in listed if f.get("freestanding")] == ["fsl"]
    advice = _call("layout.check", {"layout": _ornament()})["fabric"]["advice"]
    assert advice == ("Stabilizer: Two layers of fibrous wash-away stabilizer, hooped drum-tight (not the clear film "
                      "kind).")


def test_checks_run_only_on_the_freestanding_fabric():
    items = [*TWO_MOTIFS, _run("line", [(50, 0), (70, 0)], "single"), _lace("lace", [(0, 20), (30, 20), (30, 50),
                                                                                    (0, 50)])]
    for fabric in ({}, {"fabric": "woven"}, {"fabric": "felt"}, {"fabric": "towel"}):
        assert not _lace_checks({"items": items, **fabric}), fabric
        assert quality_fsl.lace_checks({"items": items, **fabric}, layout.render({"items": items, **fabric})) == []
    codes = {c["code"] for c in _lace_checks(_on_wash_away(*items))}
    assert codes == {"fsl_pieces", "fsl_border", "fsl_single_run"}


# ---------------------------------------------------------------- done-when 2


def test_the_lace_ornament_passes_and_without_its_border_reports_the_bare_edge(tmp_path):
    assert _lace_checks(_ornament()) == []
    said = _lace_checks(_ornament(border=False))
    border = _by_code(said, "fsl_border")
    assert [c["code"] for c in said] == ["fsl_border"]  # the ring and the lace still hang together
    mm = int(border["message"].split("about ")[1].split(" mm")[0])
    assert border["message"] == f"The lace's edge has no border for about {mm} mm."
    assert 165 <= mm <= 185  # 188 mm round, less what the hanging ring holds
    assert border["level"] == "warning" and border["why"] == "Without a border the lattice frays at the edge."
    assert border["fix"] == "Select the lace (Fill 1) and press Shift+B, 2.5 mm or wider."
    assert border["item_id"] == "lace"
    assert math.dist(border["at"], (0, 30)) < 6  # the middle of the bare stretch, away from the ring at the top
    # The sample's PES and JEF, read back and placed as a design on the same fabric, still hang together.
    for ext in ("pes", "jef"):
        out = tmp_path / f"ornament.{ext}"
        layout.export(_ornament(), str(out))
        read = design.load(str(out))
        assert sum(1 for *_, c in read.stitches if c & 0xff == STITCH) > 2000
        placed = _on_wash_away({"id": "file", "path": str(out), "transform": {}})
        assert _lace_checks(placed) == [], ext


# ---------------------------------------------------------------- pieces


def test_two_separate_motifs_are_two_pieces():
    r = layout.render(_on_wash_away(*TWO_MOTIFS))
    assert [c for *_, c in r.pattern.stitches if c & 0xff in (dz.JUMP, dz.TRIM)]  # a jump holds nothing
    said = _lace_checks(_on_wash_away(*TWO_MOTIFS))
    c = _by_code(said, "fsl_pieces")
    assert c["message"] == "This lace would come apart into 2 pieces." and c["level"] == "warning"
    assert c["why"] == WHY_PIECES and c["fix"].startswith(FIX_PIECES)
    assert "Satin 2" in c["fix"]  # the smallest piece's shape, so you know which one is loose
    assert math.dist(c["at"], (30, 0)) < 0.5 and c["item_id"] == "small"  # the middle of the smallest piece
    three = _by_code(_lace_checks(_on_wash_away(*TWO_MOTIFS, _ribbon("c", _circle(3, (60, 0)), 2))), "fsl_pieces")
    assert three["message"] == "This lace would come apart into 3 pieces."


def test_a_joining_line_makes_one_piece():
    line = _run("link", [(6, 0), (27, 0)], "triple")
    assert not [c for c in _lace_checks(_on_wash_away(*TWO_MOTIFS, line)) if c["code"] == "fsl_pieces"]
    short = _run("link", [(10, 0), (20, 0)], "triple")  # touches neither
    assert _by_code(_lace_checks(_on_wash_away(*TWO_MOTIFS, short)), "fsl_pieces")["message"].endswith("3 pieces.")


def test_pieces_smaller_than_4_mm2_are_ignored():
    speck = _run("speck", [(50, 20), (51.5, 20)], "triple")  # about 0.8 mm² of thread
    assert not [c for c in _lace_checks(_on_wash_away(TWO_MOTIFS[0], speck)) if c["code"] == "fsl_pieces"]
    line = _run("line", [(50, 20), (65, 20)], "triple")  # about 6 mm²
    assert _by_code(_lace_checks(_on_wash_away(TWO_MOTIFS[0], line)), "fsl_pieces")["message"].endswith("2 pieces.")


def test_the_basting_box_is_not_part_of_the_lace():
    basting = {"enabled": True, "margin_mm": 5}
    c = _by_code(_lace_checks(_on_wash_away(*TWO_MOTIFS, basting=basting)), "fsl_pieces")
    assert c["message"] == "This lace would come apart into 2 pieces."
    assert _lace_checks({**_ornament(), "basting": basting}) == []


@pytest.mark.parametrize("gap", [0.45, 0.55, 0.65])
def test_moving_the_design_does_not_change_what_the_checks_say(gap):
    """The grid they draw on moves with the design."""
    def lay(dx, dy):
        a = _run("a", [(0, 0), (20, 0)], "triple", transform={"x": dx, "y": dy})
        b = _run("b", [(0, gap), (20, gap + 0.13)], "triple", transform={"x": dx, "y": dy})
        return _on_wash_away(a, b)

    def verdict(dx, dy):
        return [c["message"] for c in _lace_checks(lay(dx, dy))]

    first = verdict(0, 0)
    for dx, dy in [(0.07, 0.0), (0.13, 0.21), (100.001, -37.3), (-0.125, 0.0625)]:
        assert verdict(dx, dy) == first, (dx, dy)


def test_a_design_too_big_to_check_says_so(monkeypatch):
    far = _ribbon("far", _circle(8, (3000, 3000)), 2.5)
    drawn = []
    monkeypatch.setattr(quality_fsl, "_drawn", lambda *a: drawn.append(a) or iter(()))
    c = _by_code(_lace_checks(_on_wash_away(TWO_MOTIFS[0], far)), "fsl_pieces")
    assert not drawn  # counted first, and nothing drawn
    assert c["level"] == "info" and c["message"] == "This design is too big to check whether the lace holds together."
    assert "3,0" in c["why"]  # how big it is
    # Too much thread to draw is refused by its count too.
    monkeypatch.setattr(quality_fsl, "MAX_GRID_STEPS", 100)
    c = _by_code(_lace_checks(_on_wash_away(*TWO_MOTIFS)), "fsl_pieces")
    assert c["level"] == "info" and not drawn


# ---------------------------------------------------------------- the border


def _bare(outline_or_item, *held):
    item = outline_or_item if isinstance(outline_or_item, dict) else _lace("lace", outline_or_item)
    return [c for c in _lace_checks(_on_wash_away(item, *held)) if c["code"].startswith("fsl_border")]


@pytest.mark.parametrize("lattice", ["grid", "diamonds", "honeycomb"])
def test_lace_with_a_border_passes(lattice):
    border = _ribbon("border", SQUARE, 2.5)
    assert _lace_checks(_on_wash_away(_lace("lace", SQUARE, lattice), border)) == []


def test_a_missing_border_is_reported_with_its_length():
    (c,) = _bare(SQUARE)
    assert c["code"] == "fsl_border" and c["level"] == "warning"
    assert c["message"] == "The lace's edge has no border for about 160 mm." and c["item_id"] == "lace"
    assert c["fix"] == "Select the lace (Fill 1) and press Shift+B, 2.5 mm or wider."
    # A border on three sides: the fourth is bare, but for the ends the border reaches.
    three = _ribbon("border", [(0, 0), (40, 0), (40, 40), (0, 40)], 3, closed=False)
    (c,) = _bare(SQUARE, three)
    assert c["message"] == "The lace's edge has no border for about 35 mm."  # y = 3 to 37 of the left side
    assert c["at"] == pytest.approx([0, 20], abs=0.6)
    # 95% held passes; 87% doesn't.
    gap12 = _ribbon("border", [(0, 14), (0, 0), (40, 0), (40, 40), (0, 40), (0, 26)], 2.5, closed=False)
    assert not _bare(SQUARE, gap12)
    gap24 = _ribbon("border", [(0, 8), (0, 0), (40, 0), (40, 40), (0, 40), (0, 32)], 2.5, closed=False)
    (c,) = _bare(SQUARE, gap24)
    assert c["message"] == "The lace's edge has no border for about 21 mm."
    assert c["at"] == pytest.approx([0, 20], abs=0.6)


def test_each_bare_lace_gets_its_own_check_with_its_own_code():
    two = [_lace("a", SQUARE), _lace("b", [(60, 0), (100, 0), (100, 40), (60, 40)], name="Right wing")]
    found = [c for c in _lace_checks(_on_wash_away(*two)) if c["code"].startswith("fsl_border")]
    assert [c["code"] for c in found] == ["fsl_border", "fsl_border_2"]  # the app lists checks by code
    assert "(Right wing)" in found[1]["fix"] and found[1]["item_id"] == "b"
    many = [_lace(f"s{k}", [(15 * k, 0), (15 * k + 10, 0), (15 * k + 10, 10), (15 * k, 10)]) for k in range(8)]
    found = [c for c in _lace_checks(_on_wash_away(*many)) if c["code"].startswith("fsl_border")]
    assert len(found) == quality_fsl.MAX_BORDER_CHECKS == 5
    assert found[-1]["fix"].endswith("3 more lace shapes have bare edges too.")


@pytest.mark.parametrize("style", ["triple", "bean", "backstitch", "redwork"])
def test_a_line_sewn_more_than_once_holds_the_edge(style):
    assert not _bare(SQUARE, _run("edge", SQUARE, style, closed=True))
    # And each of those styles does sew over itself, all along.
    recs = generate({"kind": "run", "geometry": {"nodes": _nodes([(0, 0), (30, 0)])},
                     "params": {"style": style, "tie_in": False, "tie_off": False}})[0]
    threads = [(a, b) for a, b in zip(recs, recs[1:]) if a[2] == b[2] == STITCH]
    for k in range(54):
        x = 1.5 + 0.5 * k + 0.13
        over = sum(1 for a, b in threads if min(a[0], b[0]) < x < max(a[0], b[0]) and abs(a[1]) < 0.1)
        assert over >= 2, (style, x, over)


@pytest.mark.parametrize("style", ["single", "stem", "motif", "candlewick"])
def test_other_lines_do_not_hold_the_edge(style):
    (c,) = _bare(SQUARE, _run("edge", SQUARE, style, closed=True))
    assert c["message"] == "The lace's edge has no border for about 160 mm."


def test_a_line_holds_what_lies_within_0_6_mm_of_it():
    assert not _bare(SQUARE, _run("edge", [(0.55, 0.55), (39.45, 0.55), (39.45, 39.45), (0.55, 39.45)], closed=True))
    assert _bare(SQUARE, _run("edge", [(0.65, 0.65), (39.35, 0.65), (39.35, 39.35), (0.65, 39.35)], closed=True))


def test_a_satin_holds_within_half_its_width_and_half_a_millimeter():
    for width, inset, held in [(2.0, 1.45, True), (2.0, 1.55, False), (4.0, 2.45, True), (4.0, 2.55, False)]:
        ring = [(inset, inset), (40 - inset, inset), (40 - inset, 40 - inset), (inset, 40 - inset)]
        assert (not _bare(SQUARE, _ribbon("b", ring, width))) == held, (width, inset)


def test_hole_edges_need_a_border_too():
    donut = _lace("lace", _circle(20), holes=[_circle(12)])
    (c,) = _bare(donut, _ribbon("outer", _circle(20), 2.5))
    mm = int(c["message"].split("about ")[1].split(" mm")[0])
    assert 73 <= mm <= 77  # round the hole
    assert c["fix"] == ("Draw a satin along the bare edge of the hole in Fill 1, 2.5 mm or wider (Shift+B borders "
                        "only the outer edge).")
    assert Point(c["at"]).distance(LineString([p[:2] for p in _circle(12, n=200)])) < 0.5
    (c,) = _bare(donut)  # both bare
    assert c["fix"] == ("Select the lace (Fill 1) and press Shift+B, 2.5 mm or wider. Shift+B borders only the outer "
                        "edge: draw a satin along the hole's edge too.")
    assert not _bare(donut, _ribbon("outer", _circle(20), 2.5), _ribbon("inner", _circle(12), 2.5))


def test_the_satins_and_the_lace_are_measured_as_they_sew():
    """Resized and moved with their transforms; two-sided satins hold along their middle."""
    twice = {"scale_x": 2, "scale_y": 2, "x": 5, "y": 7}
    small = [(0, 0), (20, 0), (20, 20), (0, 20)]
    lace = _lace("lace", small, transform=twice)
    assert not _bare(lace, _ribbon("b", small, 1.5, transform=twice))
    assert _bare(lace, _ribbon("b", small, 1.5))  # a border left behind, 20 mm square inside a 40 mm one
    rect = [(0, 0), (30, 0), (30, 12), (0, 12)]
    sides = _ribbon("sides", [(30, 0), (30, 12), (0, 12), (0, 0)], 2.5, closed=False)
    column = _item("column", "satin", {"rail_a": _nodes([(-1, -1.5), (31, -1.5)]),
                                       "rail_b": _nodes([(-1, 1.5), (31, 1.5)])})
    assert not _bare(_lace("lace", rect), sides, column)
    assert _bare(_lace("lace", rect), sides)


def test_a_deleted_satin_holds_nothing():
    border = _ribbon("border", SQUARE, 2.5, ops=[{"op": "delete_block", "block": 0}])
    r = layout.render(_on_wash_away(_lace("lace", SQUARE), border))
    assert 1 not in {i for (*_, c), i in zip(r.pattern.stitches, r.item_of) if c & 0xff == STITCH}
    assert _bare(SQUARE, border)


# ---------------------------------------------------------------- single runs


def test_a_single_run_gets_a_note():
    lines = [_run("a", [(0, 50), (20, 50)], "single"), _run("b", [(0, 55), (20, 55)], "single", params={"hand_pct": 40}),
             _run("c", [(0, 60), (20, 60)], "triple"), _run("d", [(0, 65), (20, 65)], "motif")]
    said = _lace_checks(_on_wash_away(*lines[:1]))
    c = _by_code(said, "fsl_single_run")
    assert c["level"] == "info" and c["message"] == "A single line of stitching won't hold on its own in lace."
    assert c["fix"] == "Use Triple: select Running stitch 1 and choose Triple under Style."
    assert c["item_id"] == "a" and c["at"] == pytest.approx([10, 50], abs=0.5)
    c = _by_code(_lace_checks(_on_wash_away(*lines)), "fsl_single_run")
    assert c["fix"] == ("Use Triple: select Running stitch 1 and Running stitch 2, and choose Triple under Style.")
    several = [_run(f"r{k}", [(0, 50 + 3 * k), (20, 50 + 3 * k)], "single") for k in range(5)]
    c = _by_code(_lace_checks(_on_wash_away(*several)), "fsl_single_run")
    assert c["fix"] == "Use Triple: select Running stitch 1 and 4 more single lines, and choose Triple under Style."
    assert not [c for c in _lace_checks(_on_wash_away(*lines[2:])) if c["code"] == "fsl_single_run"]
    # A line with no style chosen is a single run.
    plain = _item("p", "run", {"nodes": _nodes([(0, 50), (20, 50)])})
    assert _by_code(_lace_checks(_on_wash_away(plain)), "fsl_single_run")
