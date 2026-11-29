"""The faux-merrow patch edge (P8-B4)."""

from __future__ import annotations

import json
import math

import pytest
from shapely.geometry import LineString, Point

import invariants
from applique_util import circle, satin
from snapshot_util import SNAPSHOT_DIR, check, digest_recs_steady
from steady_util import forget_stitches, nudge_trig

from threadline_engine import layout as L
from threadline_engine.digitize import merrow, paths
from threadline_engine.digitize import stitches as dz
from threadline_engine.digitize.paths import flatten
from threadline_engine.digitize.stitches import STITCH, DigitizeError, SatinParams, generate

#: A circle of radius 30 whose 72 curve points are as good as round.
RING = circle(0, 0, 30, count=72)
LINE = [[0, 0, "c"], [40, 0, "c"]]


def edge(nodes: list, width: float = 3.5, closed: bool = True, **params) -> list:
    recs, _ = dz.satin_ribbon(nodes, width, SatinParams(merrow=True, underlay=(), **params), closed)
    return recs


def radius(rec) -> float:
    return math.hypot(rec[0], rec[1])


def angle(rec) -> float:
    return math.atan2(rec[1], rec[0])


def all_round(records: list, gap_deg: float = 6.0) -> bool:
    found = sorted(angle(r) for r in records)
    if not found:
        return False
    gaps = [b - a for a, b in zip(found, [*found[1:], found[0] + 2 * math.pi])]
    return max(gaps) < math.radians(gap_deg)


def ring_parts(recs: list, width: float = 3.5) -> tuple[int, int]:
    """Where the top stitching starts and ends: its points lie on the padded edges."""
    outer, inner = 30 + width / 2 + 0.15, 30 - width / 2 - 0.15
    on_edge = [k for k, r in enumerate(recs) if radius(r) > outer - 0.1 or radius(r) < inner + 0.1]
    return on_edge[0], on_edge[-1] + 1


def test_underlay_comes_first():
    # The satin's own underlay setting is off: the patch edge has its underlay anyway.
    recs = edge(RING)
    top, _ = ring_parts(recs)
    under = recs[:top]
    # A run 0.4 mm inside each edge, all the way round...
    for r in (31.35, 28.65):
        assert all_round([p for p in under if abs(radius(p) - r) < 0.03]), r
    assert abs(radius(recs[0]) - 31.35) < 0.03
    run_end = max(k for k, p in enumerate(under) if min(abs(radius(p) - 31.35), abs(radius(p) - 28.65)) < 0.03)
    # ...then a zigzag, all the way round.
    zigzag = [k for k, p in enumerate(under) if min(abs(radius(p) - 31.25), abs(radius(p) - 28.75)) < 0.03]
    assert len(zigzag) > 100 and all_round([under[k] for k in zigzag]) and zigzag[0] > run_end


def slants(recs: list, width: float) -> list[float]:
    """For each stitch across the top, how far round (radians) its inner end is from its outer end."""
    top, end = ring_parts(recs, width)
    out = []
    for a, b in zip(recs[top:end], recs[top + 1:end]):
        if math.dist(a[:2], b[:2]) > width - 0.5:
            o, i = (a, b) if radius(a) > radius(b) else (b, a)
            out.append((angle(i) - angle(o) + math.pi) % (2 * math.pi) - math.pi)
    return out


@pytest.mark.parametrize(("width", "spacing", "k"), [(3.5, 0.4, 3), (6.0, 0.25, 6)])
def test_top_stitches_slant(width, spacing, k):
    pitch = min(spacing, 0.32)
    rungs = len(dz.ribbon_pairs(RING, width, pitch, closed=True)) - 1
    found = slants(edge(RING, width, spacing_mm=spacing), width)
    assert rungs - 2 <= len(found) <= rungs  # one slant at each rung
    step = 2 * math.pi / rungs
    assert all(abs(abs(a) - k * step) < 0.4 * step for a in found), (min(found), max(found), k * step)
    assert len({a > 0 for a in found}) == 1  # all the same way
    # A plain satin's stitches go straight across.
    plain, _ = dz.satin_ribbon(RING, width, SatinParams(underlay=(), pull_comp_mm=0.3), True)
    assert all(abs(a) < 0.05 * step for a in slants(plain, width))


def threes(bead: list) -> bool:
    """Whether each stitch of the bead is sewn three times: forward, back, forward."""
    return all(math.dist(bead[j][:2], bead[j + 2][:2]) < 1e-6 and math.dist(bead[j + 1][:2], bead[j + 3][:2]) < 1e-6
               and math.dist(bead[j][:2], bead[j + 1][:2]) <= 2.0 + 1e-6
               for j in range(0, len(bead) - 3, 3))


def test_the_bead_runs_last_along_the_outer_edge():
    # Drawn either way round, the outer edge is the longer one.
    for line in (RING, RING[::-1]):
        recs = edge(line)
        _, top_end = ring_parts(recs)
        bead = recs[top_end:]
        assert all(abs(radius(p) - 31.6) < 0.05 for p in bead)  # 0.3 mm inside the outer edge
        assert all_round(bead) and len(bead) >= 3 * math.floor(2 * math.pi * 31.6 / 2.0)
        assert threes(bead)
    # On an open ribbon the outer edge is side A: for a line drawn left to right, the lower one.
    recs = edge(LINE, 4.0, closed=False)
    start = next(k for k in range(len(recs)) if all(abs(p[1] - 1.85) < 0.01 for p in recs[k:]))
    bead = recs[start:]
    assert len(bead) >= 3 * 20 and threes(bead)
    assert bead[0][0] > 39 and bead[-1][0] < 1  # from the far end, where the top stitching stops


def test_a_ring_closes_without_a_gap():
    ring = Point(0, 0).buffer(31.5, quad_segs=90).difference(Point(0, 0).buffer(28.5, quad_segs=90))
    for start in (None, (-5.2, 29.5)):  # from its first point, or from a green dot
        recs, _ = dz.satin_ribbon(RING, 3.5, SatinParams(merrow=True), True, start)
        top, end = ring_parts(recs)
        assert invariants.largest_bare_spot(recs[top:end], ring, reach_mm=0.22) < 0.05, start


def width_notes(width: float, scale: float = 1.0) -> list[str]:
    item = satin("e", circle(0, 0, 20), width, params={"merrow": True}, closed=True, name="Edge")
    item["transform"] = {**item["transform"], "scale_x": scale, "scale_y": scale}
    return [w["message"] for w in L.render({"items": [item]}).warnings if "2.5 to 6 mm" in w["message"]]


def test_width_is_checked():
    for width in (2.5, 3.5, 6.0):
        assert width_notes(width) == [], width
    (note,) = width_notes(2.4)
    assert note.startswith("Edge: ") and "2.4 mm" in note and "wider" in note
    (note,) = width_notes(6.2)
    assert "6.2 mm" in note and "narrower" in note
    # The width that counts is the one that sews: a resized shape's.
    assert "2.1 mm" in width_notes(3.0, 0.7)[0]
    assert "6.5 mm" in width_notes(5.0, 1.3)[0]
    assert width_notes(2.0, 1.5) == []


def test_a_far_too_long_edge_is_refused_before_it_is_laid_out(monkeypatch):
    # 60 lines of 900 mm: about 170,000 rungs, far over what a design can hold.
    zigzag = [[0 if k % 2 == 0 else 900, k * 1.0, "c"] for k in range(61)]

    def laid_out(*_a, **_k):
        raise AssertionError("the edge was laid out before it was counted")

    def corners_sought(*_a, **_k):
        raise AssertionError("an edge far over the limit was searched for corners")

    monkeypatch.setattr(merrow, "_run", laid_out)
    monkeypatch.setattr(merrow, "sharp_points", corners_sought)  # slow on long, crossing edges
    with pytest.raises(DigitizeError, match="far more than any patch"):
        dz.satin_ribbon(zigzag, 3.5, SatinParams(merrow=True), False)


def test_the_patch_edge_ignores_the_satin_underlay_and_widens_by_at_least_0_3_mm():
    base = edge(RING)
    assert edge(RING, underlay_level="heavy") == base
    widest = max(radius(r) for r in edge(RING, pull_comp_mm=0.0))
    assert widest == pytest.approx(30 + 1.75 + 0.15, abs=0.01)
    assert max(radius(r) for r in edge(RING, pull_comp_mm=0.8)) == pytest.approx(30 + 1.75 + 0.4, abs=0.01)


# ---------------------------------------------------------------- invariants and snapshots


#: Well away from (0, 0): a stitch on the zero line would hash as 0.0 or -0.0, by its last digit.
CASES = {
    "ring_60": {"kind": "satin", "geometry": {"nodes": circle(41, 37, 30), "width_mm": 3.5, "closed": True},
                "params": {"merrow": True}},
    "open_ribbon": {"kind": "satin", "geometry": {"nodes": [[10, 25, "s"], [25, 15, "s"], [45, 33, "s"],
                                                            [65, 25, "s"]], "width_mm": 4.0},
                    "params": {"merrow": True}},
}


def band(case: dict):
    g = case["geometry"]
    line, _ = flatten(g["nodes"], bool(g.get("closed")))
    if g.get("closed"):
        line = [*line, line[0]]
    return LineString(line).buffer(g["width_mm"] / 2 + 0.15)


@pytest.mark.parametrize("name", sorted(CASES))
def test_merrow_passes_the_invariants(name):
    case = CASES[name]
    recs = generate(case)[0]
    invariants.assert_sane(recs, inside=band(case), tolerance_mm=0.6, max_stitch_mm=7.15, max_jumps=0, max_trims=0)
    invariants.assert_deterministic(lambda: generate(case)[0])
    invariants.assert_moves_with_shape(case, 7.3, -4.1)
    assert invariants.coverage(recs, band(case).buffer(-0.5), 0.3) > 0.97


@pytest.mark.parametrize("name", sorted(CASES))
def test_merrow_snapshots(name):
    check("satin_merrow", name, digest_recs_steady(generate(CASES[name])[0]))


@pytest.mark.parametrize("seed", [1, 2, 3, 4, 5])
def test_snapshots_do_not_hang_on_the_last_digit_of_a_sine(seed, monkeypatch):
    path = SNAPSHOT_DIR / "satin_merrow.json"
    if not path.exists():
        pytest.skip("snapshots not recorded yet")
    recorded = json.loads(path.read_text(encoding="utf-8"))
    forget_stitches()
    try:
        nudge_trig(monkeypatch, seed, dz, merrow, paths, names=("sin", "cos", "hypot"))
        for name, case in CASES.items():
            assert digest_recs_steady(generate(case)[0]) == recorded[name], name
    finally:
        monkeypatch.undo()
        forget_stitches()


def test_the_stitch_count_of_a_normal_edge_is_the_estimate_or_less():
    """The refusal counts before it lays anything out, and it never counts fewer than it makes."""
    for case in CASES.values():
        g = case["geometry"]
        for params in (SatinParams(merrow=True), SatinParams(merrow=True, split_mm=2.0, spacing_mm=0.2)):
            recs, _ = dz.satin_ribbon(g["nodes"], g["width_mm"], params, bool(g.get("closed")))
            laid = dz.ribbon_pairs(g["nodes"], g["width_mm"], merrow.spacing(params), bool(g.get("closed")))
            assert sum(1 for r in recs if r[2] == STITCH) <= merrow.most_stitches(laid, params)
