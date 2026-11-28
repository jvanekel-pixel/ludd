"""The contracts the Phase 8 tracks build on: which appliques sew as a set, patch edges staying last
through Sort colors, the satin hand-off, the feature flags and presets."""

from __future__ import annotations

import pytest

from threadline_engine import layout as L
from threadline_engine import presets, project
from threadline_engine.digitize import merrow, puff
from threadline_engine.digitize import stitches as dz
from threadline_engine.layout import appliques

T = {"x": 0, "y": 0, "rotate": 0, "scale_x": 1, "scale_y": 1, "flip_x": False, "flip_y": False}


def thread(color: str) -> dict:
    return {"color": color, "name": color, "catalog": "", "brand": ""}


def applique(i: str, set_id: str | None = None, color: str = "#aa0000", **item) -> dict:
    out = {"id": i, "kind": "applique", "geometry": {"outline": [[0, 0, "c"], [9, 0, "c"], [9, 9, "c"]]},
           "params": {}, "thread": thread(color), "transform": T, "threads": [], "ops": [], **item}
    return {**out, "applique_set": set_id} if set_id else out


def square(i: str, x: float, color: str, **item) -> dict:
    ring = [[x, 0, "c"], [x + 10, 0, "c"], [x + 10, 10, "c"], [x, 10, "c"]]
    return {"id": i, "kind": "fill", "geometry": {"outline": ring}, "params": {}, "thread": thread(color),
            "transform": T, "threads": [], "ops": [], **item}


def test_a_set_is_members_side_by_side_in_one_thread():
    items = [applique("a", "s"), applique("b", "s"), applique("c", "s"), applique("d", "t")]
    assert appliques.set_runs(items) == [[0, 1, 2]]  # d is a set of one


def test_members_apart_or_in_another_thread_sew_on_their_own():
    items = [applique("a", "s"), square("x", 0, "#aa0000"), applique("b", "s"), applique("c", "s")]
    assert appliques.set_runs(items) == [[2, 3]]
    recolored = [applique("a", "s"), applique("b", "s", color="#00aa00"), applique("c", "s"), applique("d", "s")]
    assert appliques.set_runs(recolored) == [[2, 3]]
    # A color changed in Order & colors counts: it is the thread the shape sews in.
    changed = [applique("a", "s"), applique("b", "s", threads=[thread("#00aa00")])]
    assert appliques.set_runs(changed) == []


def test_only_appliques_are_in_sets():
    fill = {**square("f", 0, "#aa0000"), "applique_set": "s"}
    assert appliques.set_id(fill) is None
    assert appliques.set_runs([applique("a", "s"), fill, applique("b", "s")]) == []
    assert appliques.set_id(applique("a")) is None and appliques.set_id("junk") is None


def test_sort_colors_never_moves_a_shape_that_sews_last_earlier():
    items = [square("a", 0, "#0000aa"), square("b", 20, "#aa0000"), square("edge", 40, "#0000aa", sew_last=True)]
    lay = {"items": items, "color_sort": True}
    colors = [t.hex_color() for t in L.render(lay).pattern.threadlist]
    assert colors == ["#0000aa", "#aa0000", "#0000aa"]
    plain = {"items": [{**it, "sew_last": False} for it in items], "color_sort": True}
    assert [t.hex_color() for t in L.render(plain).pattern.threadlist] == ["#0000aa", "#aa0000"]


def test_puff_and_the_patch_edge_hand_over_to_their_own_files(monkeypatch):
    seen = []
    monkeypatch.setattr(puff, "satin", lambda pairs, params: (seen.append("puff"), ([], []))[1])
    monkeypatch.setattr(merrow, "satin", lambda pairs, params: (seen.append("merrow"), ([], []))[1])
    pairs = [((0.0, 0.0), (0.0, 4.0)), ((1.0, 0.0), (1.0, 4.0))]
    for params in (dz.SatinParams(puff=True), dz.SatinParams(merrow=True), dz.SatinParams(puff=True, merrow=True)):
        dz.satin_from_pairs(pairs, params)
    assert seen == ["puff", "merrow", "puff"]  # puff wins over merrow
    assert dz.SatinParams.from_dict({"puff": True}).puff and dz.SatinParams.from_dict({"merrow": 1}).merrow
    assert not dz.SatinParams.from_dict({}).puff and not dz.SatinParams.from_dict({}).merrow


def test_steady_rung_counts_do_not_hang_on_a_last_digit():
    rail_a, rail_b = [[0, 0, "c"], [20.000000000000004, 0, "c"]], [[0, 4, "c"], [20.000000000000004, 4, "c"]]
    assert len(dz.satin_pairs(rail_a, rail_b, 0.2, steady=True)) == 101
    assert len(dz.satin_pairs(rail_a, rail_b, 0.2)) == 102  # older satins keep their count


def used(*items, **layout) -> set[str]:
    return project._features({"items": list(items), **layout})


def test_each_new_feature_is_flagged_only_when_it_is_in_use():
    assert "fill_lace" in used(square("a", 0, "#000000", params={"pattern": "lace"}))
    satin = {"kind": "satin", "params": {}, "geometry": {}}
    assert used({**satin, "params": {"puff": True}}) == {"satin_puff"}
    assert used({**satin, "params": {"merrow": True}}) == {"satin_merrow"}
    assert used({**satin, "params": {"merrow": True, "puff": True}}) == {"satin_puff"}
    assert used({**satin, "params": {"puff": False, "merrow": False}}) == set()
    assert used(applique("a", "s"), applique("b", "s")) == {"applique_sets"}
    assert used(applique("a", "s"), applique("b", "t")) == set()  # two sets of one
    assert used({**applique("a"), "params": {"cover_under": "skip"}}) == {"applique_cover_skip"}
    assert used({**applique("a"), "params": {"cover_under": "keep"}}) == set()
    assert used({**applique("a"), "params": {"no_cover": True}}) == {"applique_no_cover"}
    assert used({**applique("a"), "params": {"no_cover": True, "cover_under": "skip"}}) == {"applique_no_cover"}
    assert used({**applique("a"), "params": {"open_edges": [1]}}) == {"applique_open_edges"}
    assert used({**applique("a"), "params": {"open_edges": []}}) == set()
    assert used({"kind": "text", "sew_order": "center_out"}) == {"text_center_out"}
    assert used({"kind": "text", "sew_order": "normal"}) == set()
    assert used({**square("p", 0, "#000000"), "sew_last": True}) == set()
    new = {"fill_lace", "satin_puff", "satin_merrow", "applique_sets", "applique_cover_skip", "applique_no_cover",
           "applique_open_edges", "text_center_out"}
    assert new <= project.KNOWN_FEATURES


def test_presets_keep_puff_but_not_what_belongs_to_one_applique():
    clean = presets.check({"name": "Foam", "kind": "satin", "params": {"puff": True}}, "Foam")
    assert clean["params"] == {"puff": True}
    with pytest.raises(presets.PresetError, match="on or off"):
        presets.check({"name": "Foam", "kind": "satin", "params": {"puff": "yes"}}, "Foam")
    assert not presets.settings_of("applique") & {"cover_under", "no_cover", "open_edges", "cover_gaps"}
