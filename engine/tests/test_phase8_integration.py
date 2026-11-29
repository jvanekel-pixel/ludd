"""Fixes found while merging the Phase 8 tracks."""

from __future__ import annotations

import math
from pathlib import Path

import pyembroidery as pe
import pytest

from test_split_positions import HOOP, read_back
from threadline_engine import design, layout, project, quality
from threadline_engine.digitize.patch import build
from threadline_engine.layout import center_out_order, joins, optimize_order
from threadline_engine.layout.extras import _basting
from threadline_engine.layout.model import Block

SAMPLES = Path(__file__).resolve().parents[2] / "samples"


def _patch_with_things_on_it() -> list:
    """A fabric patch with two small shapes drawn on it before its edge, all in one thread."""
    red = {"color": "#aa0000", "name": "Red", "catalog": "", "brand": ""}
    made = build("circle", 60, 60, 3.5, "fabric")["objects"]
    base, edge = [{**o, "id": i, "thread": red, "transform": {}, "threads": [], "ops": []}
                  for i, o in zip(("base", "edge"), made)]
    on_it = [{"id": i, "kind": "fill", "geometry": {"outline": [[x, y, "c"], [x + 8, y, "c"], [x + 8, y + 8, "c"],
                                                                [x, y + 8, "c"]]},
              "params": {}, "thread": red, "transform": {}, "threads": [], "ops": []}
             for i, x, y in (("star", -20, -4), ("dot", 12, -4))]
    return [base, *on_it, edge]


@pytest.mark.parametrize("reorder", [optimize_order, center_out_order])
def test_a_patch_edge_stays_last_in_both_ordering_commands(reorder):
    """Track B found the shortest order moving a patch's edge early; neither command may."""
    d = {"items": _patch_with_things_on_it()}
    order = reorder(d)["order"]
    assert order[0] == "base" and order[-1] == "edge", order


def _satin(i: str, y: float, **params) -> dict:
    return {"id": i, "kind": "satin", "geometry": {"nodes": [[0, y, "c"], [40, y, "c"]], "width_mm": 4},
            "params": params, "thread": {"color": "#aa0000"}, "transform": {}, "threads": [], "ops": []}


def _short_card(*items) -> str | None:
    """What the 'very short stitches' card says about a design, or None."""
    return next((c["message"] for c in layout.check({"items": list(items)})["checks"] if c["code"] == "short"), None)


def _patch_edge() -> dict:
    """A 60 mm round patch's faux-merrow edge on its own."""
    edge = build("circle", 60, 60, 3.5, "fabric")["objects"][1]
    return {**edge, "id": "edge", "thread": {"color": "#aa0000"}, "transform": {}, "threads": [], "ops": []}


def test_puff_and_patch_edge_steps_are_not_called_very_short_stitches():
    """A puff satin's rungs sit 0.2 mm apart and a patch edge's slants 0.32 mm on purpose: the card
    (with its advice to take tiny stitches out) says nothing about their steps, and still counts
    everything else."""
    assert _short_card(_satin("p", 0, puff=True)) is None
    assert _short_card(_patch_edge()) is None
    dense = _satin("d", 20, spacing_mm=0.15, underlay=[])
    alone = _short_card(dense)
    assert alone is not None and _short_card(_satin("p", 0, puff=True), dense) == alone


def _codes(*items) -> list[str]:
    return [c["code"] for c in layout.check({"items": list(items)})["checks"]]


def _column(i: str, a: tuple, b: tuple, **params) -> dict:
    return {"id": i, "kind": "satin", "geometry": {"nodes": [[*a, "c"], [*b, "c"]], "width_mm": 8},
            "params": params, "thread": {"color": "#aa0000"}, "transform": {}, "threads": [], "ops": []}


def test_a_puff_joints_own_layers_are_not_too_much_thread():
    """Where two puff columns meet (the sample's L), one's cutting cap lies under its satin right
    beside the other's edge. That is how puff is built; other stitching there still counts."""
    letter = [_column("up", (-12, -22), (-12, 14), puff=True), _column("foot", (-16, 18), (14, 18), puff=True)]
    assert "dense" not in _codes(*letter)
    patch_under = {"id": "u", "kind": "fill", "geometry": {"outline": [[-18, 8, "c"], [-4, 8, "c"], [-4, 18, "c"],
                                                                       [-18, 18, "c"]]},
                   "params": {}, "thread": {"color": "#00aa00"}, "transform": {}, "threads": [], "ops": []}
    assert "dense" in _codes(patch_under, *letter)


@pytest.mark.parametrize("pile", [
    [((0, 0), (40, 0)), ((0, 0), (40, 0))],
    [((0, 0), (40, 0))] * 3,
    [((0, 0), (40, 0)), ((20, -20), (20, 20))],
], ids=["two on top of each other", "three on top of each other", "two crossing"])
def test_puff_columns_on_each_other_or_crossing_are_too_much_thread(pile):
    """Only one puff satin's own layers are exempt: two of them where they cross or lie on each other
    are a real pile-up over the foam."""
    columns = [_column(f"c{k}", a, b, puff=True) for k, (a, b) in enumerate(pile)]
    assert "dense" in _codes(*columns)


def test_only_a_puffs_edge_steps_are_left_out_of_the_short_stitch_count():
    """A short step between two long stitches is how a puff satin or patch edge is sewn; a run of
    tiny stitches in one still counts."""
    p = pe.EmbPattern()
    p.add_thread(pe.EmbThread("#aa0000"))
    for k in range(40):  # a zigzag 4 mm across, stepping 0.2 mm along each edge
        for y in (0, 40) if k % 2 == 0 else (40, 0):
            p.add_stitch_absolute(pe.STITCH, 2 * k, y)
    p.add_stitch_absolute(pe.JUMP, 200, 0)
    for k in range(41):  # then forty stitches 0.1 mm long
        p.add_stitch_absolute(pe.STITCH, 200 + k, 0)
    checks = quality.check(p, [0] * len(p.stitches), {0: "puff"}, meant_short={0})["checks"]
    assert [c["message"] for c in checks if c["code"] == "short"] == ["40 very short stitches (under 0.3 mm)"]


def test_the_export_preview_runs_the_checks_the_design_calls_for():
    """The last look before saving checks what the checks panel checks: a puff's long stitches lie
    on the foam, and lace for wash-away stabilizer must hold together."""
    puff = _satin("p", 0, puff=True)
    puff["geometry"]["width_mm"] = 8  # stitches a little over 7 mm, fine over foam
    assert "long" not in [w["code"] for w in layout.preview_export({"items": [puff]}, {}, "pes")["warnings"]]
    square = [[0, 0, "c"], [30, 0, "c"], [30, 30, "c"], [0, 30, "c"]]
    lace = {"id": "l", "kind": "fill", "geometry": {"outline": square}, "params": {"pattern": "lace"},
            "thread": {"color": "#aa0000"}, "transform": {}, "threads": [], "ops": []}
    said = layout.preview_export({"items": [lace], "fabric": "fsl"}, {}, "pes")["warnings"]
    assert "fsl_border" in [w["code"] for w in said]


def _box_stitches(width_units: float) -> int:
    """How many records the basting box has round a design this wide (0.1 mm units), 5 mm out."""
    recs = [[0.0, 0.0, pe.STITCH, 0, 0], [width_units, 200.0, pe.STITCH, 0, 1]]
    return len(_basting([Block({}, recs)], 5.0).recs)


def test_a_basting_box_counts_its_stitches_the_same_on_every_computer():
    """A side a last digit over a whole number of stitches (30 mm + 5 mm each side = 40 mm, ten 4 mm
    stitches) must not gain an eleventh."""
    assert _box_stitches(math.nextafter(300.0, math.inf)) == _box_stitches(300.0)


def _sample(name: str) -> dict:
    return project.open_project(str(SAMPLES / f"{name}.ludd"))["layout"]


def test_the_lace_ornament_sample_passes_the_lace_checks_until_its_border_goes():
    """Done-when 2, on the shipped sample: on wash-away stabilizer it holds together; with the
    border taken off, the bare edge is reported."""
    lace = _sample("Lace ornament")
    assert lace["fabric"] == "fsl"
    assert not [c for c in layout.check(lace)["checks"] if c["level"] == "warning" or c["code"].startswith("fsl")]
    bare = {**lace, "items": [it for it in lace["items"] if it["name"] != "Border"]}
    assert "fsl_border" in [c["code"] for c in layout.check(bare)["checks"]]


@pytest.mark.parametrize("ludd", sorted(SAMPLES.glob("*.ludd")), ids=lambda p: p.stem)
def test_sample_underlays_are_ones_the_apps_panel_can_show(ludd):
    """The app shows Auto underlay as no setting at all: a shape saved with "auto" breaks its panel."""
    for it in project.open_project(str(ludd))["layout"]["items"]:
        assert isinstance((it.get("params") or {}).get("underlay", []), list), it.get("name")


@pytest.mark.parametrize("name", ["Puff letter", "Patch"])
def test_the_puff_and_patch_samples_open_without_check_cards(name):
    assert layout.check(_sample(name))["checks"] == []


def _stitch_colors(path: str) -> list[str]:
    d = design.open_design(path)
    out, thread = [], 0
    for k in d["records"]["kind"]:
        if k == design.COLOR_CHANGE:
            thread += 1
        elif k == design.STITCH:
            out.append(d["threads"][thread]["color"])
    return out


def test_a_patch_with_another_color_on_it_keeps_every_color_saved_twice(tmp_path):
    """A patch's base ends on its stop to trim the fabric, right before the star's color. PES keeps
    a stop as a change to the same color, so with nothing sewn between them the two read back
    mislabelled, and saving that file again sewed the star in the edge's navy."""
    patch = _sample("Patch")
    r = layout.render(patch)
    thread, want = 0, []
    for _, _, c in r.pattern.stitches:
        thread += c == pe.COLOR_CHANGE
        if c == pe.STITCH:
            want.append(r.pattern.threadlist[thread].hex_color())
    assert len(set(want)) == 2  # navy and the gold star
    first, again = str(tmp_path / "patch.pes"), str(tmp_path / "again.pes")
    layout.export(patch, first)
    design.export(first, again)
    for path in (first, again):
        got = _stitch_colors(path)
        # One stitch more than drawn: it keeps the trim stop and the color change apart.
        assert len(got) == len(want) + 1 and [c for c in got if c == "#c9a227"] == [c for c in want if c == "#c9a227"]
        d = design.open_design(path)
        assert d["info"]["stops"] == 2 and d["info"]["color_changes"] == 2


def _steps(path: str) -> str:
    """A file's color steps, with its runs of stitches as 's'."""
    out = []
    for k in design.open_design(path)["records"]["kind"]:
        mark = {design.STITCH: "s", design.STOP: "P", design.COLOR_CHANGE: "C"}.get(k, "")
        if mark and not (mark == "s" and out[-1:] == ["s"]):
            out.append(mark)
    return "".join(out)


@pytest.mark.parametrize("between", [[], [pe.TRIM]])
@pytest.mark.parametrize("steps", ["P C", "P P"])
def test_a_stop_with_nothing_sewn_after_it_stays_a_stop(tmp_path, steps, between):
    """A stop right before another color step (a trim may come between; a jump alone already gets a
    stitch from the PES writer) reads back as written, and so does the color after it."""
    commands = {"P": pe.STOP, "C": pe.COLOR_CHANGE}
    p = pe.EmbPattern()
    colors = ["#aa0000", "#00aa00"]
    for c in colors:
        p.add_thread(pe.EmbThread(c))
    for x in range(0, 100, 20):
        p.add_stitch_absolute(pe.STITCH, x, 0)
    for step in steps.split():
        p.add_stitch_absolute(commands[step], 80, 0)
        for move in between:
            p.add_stitch_absolute(move, 80, 0)
    for x in range(80, 180, 20):
        p.add_stitch_absolute(pe.STITCH, x, 50)
    if steps == "P P":
        p.add_stitch_absolute(pe.COLOR_CHANGE, 160, 50)
        for x in range(160, 240, 20):
            p.add_stitch_absolute(pe.STITCH, x, 90)
    p.add_stitch_absolute(pe.END, 0, 0)
    out = str(tmp_path / "pair.pes")
    design.write(p, out)
    assert _steps(out) == ("sPsCs" if steps == "P C" else "sPsPsCs")
    got = _stitch_colors(out)
    assert got[-4:] == ["#00aa00"] * 4 and got[0] == "#aa0000"


def _lace_square(i: str, **params) -> dict:
    square = [[0, 0, "c"], [30, 0, "c"], [30, 30, "c"], [0, 30, "c"]]
    return {"id": i, "kind": "fill", "geometry": {"outline": square}, "params": {"pattern": "lace", **params},
            "thread": {"color": "#aa0000"}, "transform": {}, "threads": [], "ops": []}


def test_the_checks_never_close_up_a_laces_stitches_to_find_its_edge(monkeypatch):
    """Closing up a lattice makes a hole of every cell (seconds at hoop size, most of a minute on a
    big lace), so the almost-touch check takes the lace's outline, and still finds a near miss."""
    made = []
    shape = quality._gap_shape
    monkeypatch.setattr(quality, "_gap_shape", lambda runs: made.append(sum(map(len, runs))) or shape(runs))
    # A satin ribbon down the lace's right side, its edge 0.4 mm past where the lace's lines reach.
    beside = {**_column("side", (32.2, 0), (32.2, 30)), "thread": {"color": "#00aa00"}}
    beside["geometry"]["width_mm"] = 3
    cards = layout.check({"items": [_lace_square("l"), beside]})["checks"]
    assert [c["message"] for c in cards if c["code"] == "gap_0_1"] and len(made) == 1  # only the satin's


def test_hidden_travel_and_the_ordering_commands_take_a_lace_as_its_outline(monkeypatch):
    """Hidden travel and Sort colors would close up its stitches the same way. A lace is open, so no
    move hides under it; for what overlaps what, it counts as its whole outline."""
    green = {**_satin("s", 15), "thread": {"color": "#00aa00"}}
    r = layout.render({"items": [_lace_square("l"), green]})
    lace, satin = r.blocks
    assert lace.area is not None and satin.area is None
    assert joins._cover(lace) is None and joins._cover(satin) is not None
    assert joins._footprint(lace) is lace.area
    seen = []
    overlap = joins._blocks_overlap
    monkeypatch.setattr(joins, "_blocks_overlap", lambda a, b: seen.extend([a.area, b.area]) or overlap(a, b))
    # (It compares one thread's shapes, three or more of them side by side; the two satins don't touch.)
    optimize_order({"items": [_lace_square("l"), _satin("s", 15), _satin("t", 25)]})
    assert [a is None for a in seen] == [False, True] * 2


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
