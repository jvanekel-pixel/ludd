"""3D puff satin (digitize/puff.py): a satin sewn over craft foam. No underlay, twice as dense, a run
along both edges that holds the foam, and caps at open ends whose needle holes cut it."""

import json
import math

import pyembroidery as pe
import pytest
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import unary_union

import invariants
from snapshot_util import SNAPSHOT_DIR, check, digest_recs_steady
from steady_util import forget_stitches, nudge_trig
from threadline_engine import design, layout, quality
from threadline_engine.digitize import paths, puff
from threadline_engine.digitize import stitches as dz
from threadline_engine.digitize.stitches import STITCH, DigitizeError, SatinParams, generate

NARROW = "Where this puff is under 2.5 mm the foam shows at the sides: widen it or turn Puff off."
WIDE = "Where this puff is over 10 mm the stitches lie loose over the foam: make it narrower."
THREAD = {"color": "#1f3a93", "name": "Navy", "catalog": "", "brand": ""}


def _c(x, y):
    return [x, y, "c"]


def _ribbon(width=4.0, length=20.0, nodes=None, closed=False, on=True, **params):
    """A puff satin ribbon (a straight one along x unless `nodes` are given)."""
    geometry = {"nodes": nodes or [_c(0, 0), _c(length, 0)], "width_mm": width, **({"closed": True} if closed else {})}
    return {"kind": "satin", "geometry": geometry,
            "params": {"puff": on, "tie_in": False, "tie_off": False, **params}}


def _circle(r=12.0, n=16, middle=(20.0, 20.0)):
    return [[middle[0] + r * math.cos(2 * math.pi * i / n), middle[1] + r * math.sin(2 * math.pi * i / n), "s"]
            for i in range(n)]


def _column(rail_a, rail_b, on=True, **params):
    return {"kind": "satin", "geometry": {"rail_a": [_c(*p) for p in rail_a], "rail_b": [_c(*p) for p in rail_b]},
            "params": {"puff": on, "tie_in": False, "tie_off": False, **params}}


def _recs(obj):
    return generate(obj)[0]


def _needles(recs):
    return [(x, y) for x, y, k in recs if k == STITCH]


def _threads(recs):
    return [(a[:2], b[:2]) for a, b in zip(recs, recs[1:]) if a[2] == b[2] == STITCH]


def _across(recs, least=3.5):
    """The stitches across a ribbon along x, with the record each ends at."""
    return [(i, a, b) for i, (a, b) in enumerate(zip(recs, recs[1:]), 1)
            if a[2] == b[2] == STITCH and abs(b[1] - a[1]) >= least and abs(b[0] - a[0]) <= 0.6]


def _top(recs):
    return _across(recs, 4.0)  # only the top stitching is this wide on a 4 mm puff


def _caps(recs, length=20.0, depth=1.5):
    """The stitches along a ribbon along x that run from an end edge to `depth` in (or back)."""
    found = []
    for i, (a, b) in enumerate(zip(recs, recs[1:]), 1):
        if a[2] != b[2] or a[2] != STITCH or abs(b[1] - a[1]) > 0.3:
            continue
        lo, hi = sorted((a[0], b[0]))
        for edge, inner in ((0.0, depth), (length, length - depth)):
            if abs(lo - min(edge, inner)) < 0.01 and abs(hi - max(edge, inner)) < 0.01:
                found.append((i, edge, (a[1] + b[1]) / 2))
    return found


# ---------------------------------------------------------------- the five parts


def test_puff_has_no_underlay():
    bare = _recs(_ribbon(underlay=[]))
    for underlay in (["center", "edge", "zigzag"], "auto", None):
        params = {} if underlay is None else {"underlay": underlay, "underlay_level": "heavy"}
        assert _recs(_ribbon(**params)) == bare, underlay
    # Whatever the fabric asks for, as sewn in a design.
    item = {**_ribbon(), "id": "a", "thread": THREAD}
    sewn = {fabric: layout.render({"items": [item], "fabric": fabric}).pattern.stitches
            for fabric in ("woven", "knit", "towel")}
    for fabric, st in sewn.items():
        mids = [(x / 10, y / 10) for x, y, c in st
                if c & pe.COMMAND_MASK == pe.STITCH and abs(y / 10) < 1.0 and 2 < x / 10 < 18]  # between the caps
        # No center run or zigzag: nothing sews along the middle (the run keeps 0.4 mm from the edges).
        assert not [1 for a, b in zip(mids, mids[1:]) if abs(a[1] - b[1]) < 0.05 and abs(a[0] - b[0]) > 0.5], fabric


def test_the_run_holds_the_foam_first():
    recs = _recs(_ribbon(4, 20))
    needles = _needles(recs)
    first = needles[0]
    assert first[0] == pytest.approx(0, abs=1e-6) and abs(first[1]) == pytest.approx(1.6, abs=1e-6)
    side = first[1]
    # Down one side, 0.4 mm inside the edge...
    out = needles[: next(i for i, p in enumerate(needles) if abs(p[1] - side) > 1e-6)]
    assert [p[0] for p in out] == pytest.approx(sorted(p[0] for p in out)) and out[-1][0] == pytest.approx(20)
    # ...and back up the other, in stitches no longer than a running stitch.
    back = [p for p in needles[len(out):] if abs(p[1] + side) < 1e-6]
    assert back[0][0] == pytest.approx(20) and any(p[0] == pytest.approx(0, abs=1e-6) for p in back)
    stop = next(i for i in range(1, len(needles)) if needles[i][0] < 1e-6 and abs(needles[i][1] + side) < 1e-6)
    assert max(math.dist(a, b) for a, b in zip(needles[:stop], needles[1:stop + 1])) <= 2.5 + 1e-6
    assert stop < _caps(recs)[0][0]  # all of it before the first cap


def test_puff_is_twice_as_dense():
    plain, puffed = _recs(_ribbon(4, 20, on=False, underlay=[])), _recs(_ribbon(4, 20))
    assert len(_top(puffed)) == pytest.approx(2 * len(_across(plain, 4.0)), abs=3)
    top_a = sorted({round(p[0], 6) for _, a, b in _top(puffed) for p in (a, b) if p[1] > 0})
    assert [q - p for p, q in zip(top_a, top_a[1:])] == pytest.approx([0.2] * (len(top_a) - 1), abs=1e-6)
    # The top is pushed out half again as far as a satin's edge pad (0.2 mm: 4.2 plain, 4.3 puff).
    assert max(abs(b[1] - a[1]) for _, a, b in _top(puffed)) == pytest.approx(4.3, abs=1e-6)
    assert max(abs(b[1] - a[1]) for _, a, b in _across(plain, 4.0)) == pytest.approx(4.2, abs=1e-6)
    # Half the satin's spacing, kept between 0.15 and 0.25 mm.
    for asked, sewn in [(0.4, 0.2), (0.3, 0.15), (0.16, 0.15), (0.6, 0.25), (3, 0.25)]:
        assert puff.spacing(SatinParams.from_dict({"puff": True, "spacing_mm": asked})) == pytest.approx(sewn)
    # With the fabric's edge pad by width (comp_by_width), half again of that.
    wide = _recs(_ribbon(8, 20, comp_by_width=True, pull_comp_mm=0.3))
    assert max(abs(b[1] - a[1]) for _, a, b in _across(wide, 8.0)) == pytest.approx(
        8 + 1.5 * dz.width_comp(0.3, 8), abs=1e-6)


def test_open_ends_are_capped_before_the_top_stitching():
    recs = _recs(_ribbon(4, 20))
    caps = _caps(recs)
    first_top = _top(recs)[0][0]
    for end in (0.0, 20.0):
        mine = [(i, y) for i, edge, y in caps if edge == end]
        assert len(mine) >= 14, end  # one every 0.25 mm across, 0.2 mm in from each side
        assert min(y for _, y in mine) <= -1.7 and max(y for _, y in mine) >= 1.7
        assert max(abs(y) for _, y in mine) <= 1.8 + 1e-6
        assert all(i < first_top for i, _ in mine)
        # Their needle holes along the end edge cut the foam: no more than 0.25 mm apart there.
        holes = sorted({round(y, 6) for x, y in _needles(recs[: first_top]) if abs(x - end) < 1e-6 and abs(y) <= 1.8 + 1e-6})
        assert max(b - a for a, b in zip(holes, holes[1:])) <= 0.25 + 1e-6
        assert holes[0] == pytest.approx(-1.8) and holes[-1] == pytest.approx(1.8)
    # A satin without puff has none.
    assert not _caps(_recs(_ribbon(4, 20, on=False)))


def test_a_short_column_keeps_its_caps_inside():
    """A column shorter than the caps' 1.5 mm: they stop at its other end."""
    recs = _recs(_ribbon(4, 1.0))
    assert all(-1e-6 <= x <= 1 + 1e-6 for x, _ in _needles(recs))
    assert _caps(recs, length=1.0, depth=1.0)


def test_a_closed_ring_has_no_caps(monkeypatch):
    capped = []
    real = puff._cap
    monkeypatch.setattr(puff, "_cap", lambda pairs, **how: capped.append(pairs[0]) or real(pairs, **how))
    ring = _ribbon(5, nodes=_circle(12), closed=True)
    assert _recs(ring)
    inner, outer = _circle(10), _circle(14)
    column_ring = _column([(x, y) for x, y, _ in outer + outer[:1]], [(x, y) for x, y, _ in inner + inner[:1]])
    assert _recs(column_ring)
    assert not capped
    assert _recs(_ribbon(4, 20))
    assert len(capped) == 2
    assert _recs(_column([(0, 0), (20, 0)], [(0, 4), (20, 4)]))
    assert len(capped) == 4


def test_split_and_chosen_ends_are_ignored():
    for obj in (_ribbon(6, 20), _column([(0, 0), (20, 0)], [(0, 6), (20, 6)])):
        plain = _recs(obj)
        params = {**obj["params"], "split_mm": 3, "start_mm": [10, 0], "end_mm": [5, 3]}
        assert _recs({**obj, "params": params}) == plain
        assert max(math.dist(a, b) for a, b in _threads(plain)) > 6  # not split
    # A closed ring still starts at its green dot.
    ring = _ribbon(5, nodes=_circle(12), closed=True)
    for dot in ((32, 20), (20, 32)):
        first = _needles(_recs({**ring, "params": {**ring["params"], "start_mm": list(dot)}}))[0]
        assert math.dist(first, dot) <= 3.0, dot


def test_narrow_and_wide_puff_warn():
    for width, said in [(2.0, [NARROW]), (2.4, [NARROW]), (2.5, []), (4.0, []), (9.0, []), (10.0, []),
                        (10.2, [WIDE]), (11.0, [WIDE])]:
        warnings = generate(_ribbon(width, 20))[1]
        assert warnings == said, (width, warnings)
    # A tapered column narrows below 2.5 mm at one end and spreads past 10 mm at the other.
    both = generate(_column([(0, 0), (30, 0)], [(0, 1.5), (30, 11)]))[1]
    assert NARROW in both and WIDE in both
    # The satin's own "over 7 mm" advice (Split long stitches, which puff ignores) is never said.
    assert not [w for w in both + generate(_ribbon(9, 20))[1] if "Split long stitches" in w]
    assert [w for w in generate(_ribbon(9, 20, on=False))[1] if "Split long stitches" in w]


def test_a_puff_exactly_1_mm_wide_does_not_say_it_widened():
    """On a slant its pair widths come out a hair under 1 mm (0.99999999999999): nothing is widened."""
    warnings = generate(_ribbon(1.0, nodes=[_c(0, 0), _c(10, 7)], auto_widen=True))[1]
    assert warnings == [NARROW]
    warnings = generate(_ribbon(0.9, nodes=[_c(0, 0), _c(10, 7)], auto_widen=True))[1]
    assert any(w.startswith("Widened ") for w in warnings), warnings  # truly thinner: still widened


def test_width_rules_use_the_size_that_sews():
    item = {**_ribbon(4, 20), "id": "a", "thread": THREAD, "transform": {"scale_x": 0.5, "scale_y": 0.5}}
    said = [w["message"] for w in layout.render({"items": [item]}).warnings]
    assert any(m.endswith(NARROW) for m in said)
    item = {**item, "transform": {"scale_x": 3, "scale_y": 3}}  # 12 mm: ribbons stop at 12
    said = [w["message"] for w in layout.render({"items": [item]}).warnings]
    assert any(m.endswith(WIDE) for m in said)
    assert not any(m.endswith(NARROW) for m in said)


def test_the_hand_sewn_look_moves_only_the_top_stitching():
    plain, handed = _recs(_ribbon(5, 20)), _recs(_ribbon(5, 20, hand_pct=80))
    first_top = _across(plain, 5.0)[0][0] - 1
    assert handed[: first_top] == plain[: first_top]  # the run and the caps stay put
    assert handed[first_top:] != plain[first_top:]


# ---------------------------------------------------------------- limits and checks


def test_a_huge_puff_is_refused_before_it_is_laid_out(monkeypatch):
    zigzag = [_c(900 * (i % 2), i * 0.4) for i in range(16)]  # 13.5 m of satin
    laid = []
    monkeypatch.setattr(dz, "_ribbon", lambda *a: laid.append(1))
    with pytest.raises(DigitizeError, match=r"^This puff satin would need about [\d,]+ stitches, far more than any "
                                            r"design\. Make it shorter, or turn Puff off\.$"):
        generate(_ribbon(4, nodes=zigzag))
    monkeypatch.setattr(dz, "satin_pairs", lambda *a, **k: laid.append(1))
    with pytest.raises(DigitizeError, match="far more than any design"):
        generate(_column([(x, y) for x, y, _ in zigzag], [(x, y + 3) for x, y, _ in zigzag]))
    assert not laid


def _long_checks(items, **extra):
    out = layout.check({"items": items, **extra})
    return [c for c in out["checks"] if c["code"] == "long"]


def test_puff_does_not_trip_the_long_stitch_check():
    nine = {**_ribbon(9, 20), "id": "a", "thread": THREAD}
    assert not _long_checks([nine])
    assert not [w for w in layout.render({"items": [nine]}).warnings if "7 mm" in w["message"]]
    plain = {**_ribbon(9, 20, on=False), "id": "a", "thread": THREAD}
    assert _long_checks([plain])
    # Over 10.5 mm it speaks, and about puff: Split long stitches wouldn't change a puff.
    (check_,) = _long_checks([{**_ribbon(11.5, 20), "id": "a", "thread": THREAD}])
    assert "Split long stitches" not in check_["fix"] and "puff" in check_["fix"].lower()
    # Next to a satin that is too long itself, only that one is counted and measured.
    other = {**_ribbon(8, 20, on=False, underlay=[]), "id": "b", "thread": THREAD, "transform": {"y": 40}}
    (mixed,) = _long_checks([{**nine, "params": {**nine["params"]}}, other])
    longest = float(mixed["message"].split("up to ")[1].split(" mm")[0])
    assert 8.0 < longest < 8.5 and mixed["at"][1] == pytest.approx(40, abs=5)
    # The quality check on its own takes the shapes allowed up to 10.5 mm.
    r = layout.render({"items": [nine]})
    assert [c for c in quality.check(r.pattern, r.item_of, {0: "a"})["checks"] if c["code"] == "long"]
    assert not [c for c in quality.check(r.pattern, r.item_of, {0: "a"}, relaxed_long={0})["checks"] if c["code"] == "long"]


def test_puff_keeps_its_stitches_in_pes_and_jef(tmp_path):
    """Export keeps puff's 0.2 mm steps: read back, both files sew the same stitching."""
    item = {**_ribbon(6, 30, tie_in=True, tie_off=True), "id": "a", "thread": THREAD}
    lay = {"items": [item]}
    want = [(round(x), round(y)) for x, y, c in layout.render(lay).pattern.stitches if c & pe.COMMAND_MASK == pe.STITCH]
    for ext in ("pes", "jef"):
        out = tmp_path / f"puff.{ext}"
        layout.export(lay, str(out))
        read = design.load(str(out))
        got = [(x, y) for x, y, c in read.stitches if c & pe.COMMAND_MASK == pe.STITCH]
        assert len(got) == len(want), ext
        shift = (want[0][0] - got[0][0], want[0][1] - got[0][1])
        assert all(abs(g[0] + shift[0] - w[0]) <= 1 and abs(g[1] + shift[1] - w[1]) <= 1 for g, w in zip(got, want)), ext


# ---------------------------------------------------------------- snapshots and invariants


SNAPSHOT_CASES = {
    "ribbon_4mm": _ribbon(4, nodes=[_c(7, 11), [20, 19, "s"], [33, 11, "s"], _c(47, 13)], tie_in=True, tie_off=True),
    "ring_5mm": _ribbon(5, nodes=_circle(12, middle=(27.0, 31.0)), closed=True, tie_in=True, tie_off=True),
    "column_tapered": _column([(7, 11), (22, 10), (37, 12)], [(7, 17), (22, 15), (37, 14.6)], tie_in=True, tie_off=True),
}


def _area(obj):
    g = obj["geometry"]
    if g.get("nodes") is not None:
        pts, _ = paths.flatten(g["nodes"], bool(g.get("closed")))
        if g.get("closed"):
            pts = [*pts, pts[0]]
        return LineString(pts).buffer(g["width_mm"] / 2, cap_style="flat")  # a satin's ends are square
    a, _ = paths.flatten(g["rail_a"])
    b, _ = paths.flatten(g["rail_b"])
    return Polygon([*a, *b[::-1]]).buffer(0.2)


@pytest.mark.parametrize("name", sorted(SNAPSHOT_CASES))
def test_snapshots(name):
    check("satin_puff", name, digest_recs_steady(_recs(SNAPSHOT_CASES[name])))


@pytest.mark.parametrize("seed", [1, 2, 3, 4])
def test_snapshots_do_not_hang_on_the_last_digit_of_a_sine(seed, monkeypatch):
    recorded = json.loads((SNAPSHOT_DIR / "satin_puff.json").read_text(encoding="utf-8"))
    forget_stitches()
    try:
        nudge_trig(monkeypatch, seed, dz, puff, paths, names=("sin", "cos", "hypot"))
        for name in sorted(SNAPSHOT_CASES):
            assert digest_recs_steady(_recs(SNAPSHOT_CASES[name])) == recorded[name], name
    finally:
        monkeypatch.undo()
        forget_stitches()


@pytest.mark.parametrize("name", sorted(SNAPSHOT_CASES))
def test_snapshot_cases_pass_the_invariants(name):
    obj = SNAPSHOT_CASES[name]
    recs = _recs(obj)
    invariants.assert_sane(recs, inside=_area(obj), tolerance_mm=0.35, max_stitch_mm=10.5, max_jumps=0, max_trims=0)
    invariants.assert_deterministic(lambda: _recs(obj))
    invariants.assert_moves_with_shape(obj, 3.3, -8.1)
    assert invariants.coverage(recs, _area(obj).buffer(-0.3), 0.25) > 0.99  # the foam is covered (outside curves too)
