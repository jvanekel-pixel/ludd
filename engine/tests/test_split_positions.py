"""Hoops with fixed positions (P8-C1): a design too long for one field is split where the machine
moves the hoop, with no alignment crosses, and each file is written so that the machine, which
centers a design by the size its file declares, sews it exactly in its place."""

from __future__ import annotations

import re
import struct
from pathlib import Path

import pyembroidery as pe
import pytest
import shapely

from snapshot_util import digest_pattern_steady
from threadline_engine import design, layout, profiles, split

HOOP = profiles.get_hoop(profiles.get_machine("brother-pe550d"), "4x6.75-multi")
POSITIONS = HOOP["positions"]
OUTSIDE = "Part of the design is outside the hoop's positions. Move it or make it smaller."
UNITS_TOL = 1.001  # 0.1 mm, in file units


def thread(color: str, name: str = "") -> dict:
    return {"color": color, "name": name or color, "catalog": "", "brand": ""}


def square(x0, y0, x1, y1) -> list:
    return [[x0, y0, "c"], [x1, y0, "c"], [x1, y1, "c"], [x0, y1, "c"]]


def fill(i, x0, y0, x1, y1, color="#cc0000") -> dict:
    return {"id": i, "kind": "fill", "geometry": {"outline": square(x0, y0, x1, y1)}, "params": {}, "thread": thread(color)}


def line(i, points, color="#000000", closed=False, **params) -> dict:
    return {"id": i, "kind": "run", "geometry": {"nodes": [[x, y, "c"] for x, y in points], "closed": closed},
            "params": {"stitch_mm": 2.5, **params}, "thread": thread(color)}


def lay(*items) -> dict:
    return {"items": list(items), "merge_colors": False, "color_sort": False, "basting": {"enabled": False}}


def full_design(dx: float = 0.0, dy: float = 0.0) -> dict:
    """Sews exactly 100 x 170 mm, centered (moved by dx, dy): a frame along the edges, which every
    position sews part of, a long fill down the middle and a band across one seam."""
    frame = [(-50 + dx, -85 + dy), (50 + dx, -85 + dy), (50 + dx, 85 + dy), (-50 + dx, 85 + dy)]
    return lay(line("frame", frame, "#000000", closed=True),
               fill("body", -30 + dx, -70 + dy, 30 + dx, 70 + dy, "#cc0000"),
               fill("band", -45 + dx, -25 + dy, 45 + dx, -11 + dy, "#0000cc"))


def sewn_mm(pattern) -> list:
    return [(x / 10, y / 10) for x, y, c in pattern.stitches if c & pe.COMMAND_MASK == pe.STITCH]


def sewn_segments(pattern) -> list:
    """The thread from needle point to needle point (not across jumps), in mm."""
    out, prev = [], None
    for x, y, c in pattern.stitches:
        if c & pe.COMMAND_MASK != pe.STITCH:
            prev = None
            continue
        p = (x / 10, y / 10)
        out.append((prev, p) if prev is not None else (p, p))
        prev = p
    return out


def bounds_of(points):
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    return min(xs), min(ys), max(xs), max(ys)


# ---------------------------------------------------------------- reading the written files back


def read_back(path) -> list:
    """Every record as the file holds it: (x, y, command) in 0.1 mm. (JEF and DST readers can drop
    jumps that add up to nothing; "clipping" off keeps them.)"""
    ext = Path(path).suffix.lower().lstrip(".")
    settings = {"trims": True, "clipping": False} if ext == "jef" else {"clipping": False} if ext == "dst" else None
    pattern = pe.read(str(path), settings)
    return [(x, y, c & pe.COMMAND_MASK) for x, y, c in pattern.stitches]


def stitches_of(records) -> list:
    return [(x, y) for x, y, c in records if c == pe.STITCH]


def outline_center(records) -> tuple:
    x0, y0, x1, y1 = bounds_of(records)
    return (x0 + x1) / 2, (y0 + y1) / 2


def placed(records, position, turned=False) -> list:
    """Where the machine sews a file's stitches: the middle of its outline on the position's center
    (and, for a turned position, turned back half a turn), in the design's mm."""
    cx, cy = outline_center(records)
    sign = -1 if turned else 1
    return [(sign * (x - cx) / 10 + position["x_mm"], sign * (y - cy) / 10 + position["y_mm"])
            for x, y in stitches_of(records)]


def assert_sews_the_design(files_and_positions, rendered, turned=()):
    """(b): placing every file's outline center on its position's center gives the original stitches,
    each within 0.1 mm, and nothing the design doesn't sew."""
    placed_all = []
    for path, position in files_and_positions:
        placed_all += placed(read_back(path), position, position["id"] in turned)
    original = sewn_mm(rendered.pattern)
    tree = shapely.STRtree(shapely.points(placed_all))
    _, d = tree.query_nearest(shapely.points(original), return_distance=True, all_matches=False)
    assert float(d.max()) <= 0.1 + 1e-6, f"an original stitch is {d.max():.3f} mm from any sewn one"
    segments = shapely.STRtree(shapely.linestrings([[a, b] for a, b in sewn_segments(rendered.pattern)]))
    _, d = segments.query_nearest(shapely.points(placed_all), return_distance=True, all_matches=False)
    assert float(d.max()) <= 0.1 + 1e-6, f"a sewn stitch is {d.max():.3f} mm off the design"


def assert_centered(records, field_center_in_file):
    """(a): the file's outline is centered on its field center, within 0.1 mm on both axes."""
    cx, cy = outline_center(records)
    assert abs(cx - field_center_in_file[0]) <= UNITS_TOL and abs(cy - field_center_in_file[1]) <= UNITS_TOL, (
        f"the outline's middle is at {(cx, cy)}, the field center at {field_center_in_file}")


def frame_center(records, position, left_side) -> tuple:
    """Where the position's field center is in a file of the full design, found from the frame's
    left side, which every file sews part of: (x = -50 mm, y from left_side[0] to left_side[1])."""
    sewn = stitches_of(records)
    x_left = min(x for x, _ in sewn)
    ys = [y for x, y in sewn if x - x_left <= 1]
    return x_left + (position["x_mm"] + 50) * 10, min(ys) + (position["y_mm"] - left_side[0]) * 10


def assert_jef_counts_from_the_field_center(path, records, field_center):
    """(a) for a JEF: it counts from its origin, which the machine puts on the field center, and
    its header gives the design half its size each way from there. So the field center is the
    origin, and the outline is centered on it."""
    assert field_center == pytest.approx((0, 0), abs=UNITS_TOL)
    assert_centered(records, (0, 0))
    header = struct.unpack("<4i", Path(path).read_bytes()[36:52])
    x0, y0, x1, y1 = bounds_of(records)
    assert header == (round((x1 - x0) / 2), round((y1 - y0) / 2)) * 2


def exported(layout_, hoop, folder, name="design.pes", options=None):
    folder.mkdir(parents=True, exist_ok=True)
    r = layout.export_split(layout_, str(folder / name), hoop, 10.0, options)
    return r


def plan_for(layout_, hoop):
    return split.plan(layout.render(layout_).pattern, hoop["width_mm"], hoop["height_mm"], 10.0, hoop["positions"])


def leading_moves(records) -> list:
    """The records before the first stitch."""
    first = next(i for i, r in enumerate(records) if r[2] == pe.STITCH)
    return records[:first]


def assert_corner_moves(records, outline=None):
    """(c): before anything is sewn, the needle moves (up) to two opposite corners of the outline."""
    x0, y0, x1, y1 = outline or bounds_of(records)
    moved_to = {(x, y) for x, y, c in leading_moves(records) if c == pe.JUMP}
    assert {(x0, y0), (x1, y1)} <= moved_to or {(x0, y1), (x1, y0)} <= moved_to, (
        f"no corner moves: outline {(x0, y0, x1, y1)}, moves {sorted(moved_to)}")


# ---------------------------------------------------------------- done-when 6


@pytest.mark.parametrize("ext", ["pes", "jef"])
def test_three_positions_make_three_files_named_by_position(tmp_path, ext):
    """Done-when 6: a 100 x 170 mm design in the 4" x 6.75" hoop saves as three files named by
    position, with no alignment crosses, and each file keeps its place in the hoop (the planner's
    tests (a) and (b), reading the files back)."""
    d = full_design()
    r = layout.render(d)
    assert bounds_of(sewn_mm(r.pattern)) == pytest.approx((-50, -85, 50, 85), abs=0.04)  # it SEWS 100 x 170
    out = exported(d, HOOP, tmp_path, f"design.{ext}")
    assert [Path(p).name for p in out["paths"]] == [f"design ({n}).{ext}" for n in ("Top", "Middle", "Bottom")]
    assert out["positions"] is True and [s["name"] for s in out["sections"]] == ["Top", "Middle", "Bottom"]
    assert all(not s["marks"] for s in out["sections"])
    for path in out["paths"]:
        assert split.MARK_THREAD["color"] not in [t.hex_color() for t in pe.read(path).threadlist]
        names = [t.description for t in pe.read(path).threadlist]
        assert split.MARK_THREAD["name"] not in names
    sides = [(-85, -18), (-18, 18), (18, 85)]  # the frame's left side in each position, cut at the seams
    for path, position, side in zip(out["paths"], POSITIONS, sides):
        records = read_back(path)
        assert_centered(records, frame_center(records, position, side))  # (a)
        if ext == "jef":
            assert_jef_counts_from_the_field_center(path, records, frame_center(records, position, side))
        x0, y0, x1, y1 = bounds_of(records)
        assert x1 - x0 <= position["width_mm"] * 10 and y1 - y0 <= position["height_mm"] * 10
    assert_sews_the_design(zip(out["paths"], POSITIONS), r)  # (b)


def test_the_same_design_moved_half_a_millimeter_is_refused(tmp_path):
    for moved in (full_design(dx=0.5), full_design(dx=-0.5), full_design(dy=1.2)):
        with pytest.raises(split.SplitError) as refused:
            exported(moved, HOOP, tmp_path / "out")
        assert str(refused.value) == OUTSIDE
        assert not list((tmp_path / "out").glob("*"))
    # A stitch on a field's edge, to the file's 0.1 mm, is inside: 0.04 mm over rounds onto it.
    assert exported(full_design(dx=0.04), HOOP, tmp_path / "edge")["paths"]
    with pytest.raises(split.SplitError, match=re.escape(OUTSIDE)):
        exported(full_design(dx=0.06), HOOP, tmp_path / "past")


def test_a_design_outside_every_field_is_refused(tmp_path):
    cases = [
        lay(fill("wide", -55, -20, 55, 20)),                 # wider than every field
        lay(fill("tall", -20, -95, 20, 95)),                  # taller than all three together
        lay(fill("ok", -20, -20, 20, 20), fill("far", 60, 0, 70, 10)),  # one shape off to the side
    ]
    for d in cases:
        with pytest.raises(split.SplitError) as refused:
            layout.split_plan(d, HOOP)
        assert str(refused.value) == OUTSIDE
        with pytest.raises(split.SplitError, match=re.escape(OUTSIDE)):
            exported(d, HOOP, tmp_path)
    assert not list(tmp_path.glob("*"))


# ---------------------------------------------------------------- how the design is divided


def test_windows_are_the_profile_positions():
    p = layout.split_plan(full_design(), HOOP)
    assert p["positions"] is True
    assert [s["name"] for s in p["sections"]] == ["Top", "Middle", "Bottom"]
    assert [s["window_mm"] for s in p["sections"]] == [[-50, -86, 50, 14], [-50, -50, 50, 50], [-50, -14, 50, 86]]
    assert [s["center_mm"] for s in p["sections"]] == [[0, -36], [0, 0], [0, 36]]


def test_every_stitch_falls_in_its_window():
    d = full_design()
    blocks, sections, _, _ = plan_for(d, HOOP)
    assert [s.name for s in sections] == ["Top", "Middle", "Bottom"]
    for sec, position in zip(sections, POSITIONS):
        x0, y0 = position["x_mm"] - 50, position["y_mm"] - 50
        for _, run, _ in sec.runs:
            for x, y in run:
                assert x0 - 0.05 <= x <= x0 + 100.05 and y0 - 0.05 <= y <= y0 + 100.05
        part = split.section_pattern(blocks, sec)
        assert all(abs(x) <= 500 and abs(y) <= 500 and x == int(x) and y == int(y) for x, y, _ in part.stitches)
        # Cut where the nearest position changes: halfway between the centers, y = -18 and 18
        # (a stitch already within 0.05 mm of the seam is the cut).
        for _, run, cut in sec.runs:
            if cut & split.CUT_START:
                assert abs(abs(run[0][1]) - 18) < 1e-6
            if cut & split.CUT_END:
                assert abs(abs(run[-1][1]) - 18) < 0.05


def test_an_empty_position_is_left_out(tmp_path):
    d = lay(fill("up", -20, -80, 20, -60), fill("down", -20, 60, 20, 80, "#0000cc"))
    p = layout.split_plan(d, HOOP)
    assert [s["name"] for s in p["sections"]] == ["Top", "Bottom"]
    out = exported(d, HOOP, tmp_path)
    assert [Path(x).name for x in out["paths"]] == ["design (Top).pes", "design (Bottom).pes"]


def test_no_alignment_crosses():
    blocks, sections, _, _ = plan_for(full_design(), HOOP)
    assert len(sections) == 3
    for sec in sections:
        assert not sec.marks_start and not sec.marks_end
        part = split.section_pattern(blocks, sec)
        assert split.MARK_THREAD["color"] not in [t.hex_color() for t in part.threadlist]
        assert [t.hex_color() for t in part.threadlist] == [blocks[bi][0]["color"] for bi in sorted({r[0] for r in sec.runs})]


def two_positions(rotate_bottom=0) -> dict:
    return {"id": "two", "name": "Two", "width_mm": 100, "height_mm": 172, "positions": [
        {"id": "a", "name": "Top", "x_mm": 0, "y_mm": -36, "width_mm": 100, "height_mm": 100},
        {"id": "b", "name": "Bottom", "x_mm": 0, "y_mm": 36, "width_mm": 100, "height_mm": 100, "rotate": rotate_bottom},
    ]}


@pytest.mark.parametrize("ext", ["pes", "jef"])
def test_a_turned_position_is_turned_half_a_turn(tmp_path, ext):
    d = full_design()
    straight_blocks, straight, _, _ = plan_for(d, two_positions(0))
    turned_blocks, turned, _, _ = plan_for(d, two_positions(180))
    assert [s.name for s in turned] == ["Top", "Bottom"] and [s.rotate for s in turned] == [0, 180]
    a, b = split.section_pattern(straight_blocks, straight[1]), split.section_pattern(turned_blocks, turned[1])
    assert [(x, y, c) for x, y, c in b.stitches] == [(-x, -y, c) for x, y, c in a.stitches]
    # Read back: each outline centered, and with the second file turned back, the design.
    hoop = two_positions(180)
    out = exported(d, hoop, tmp_path, f"design.{ext}")
    assert [Path(p).name for p in out["paths"]] == [f"design (Top).{ext}", f"design (Bottom).{ext}"]
    for path in out["paths"]:
        assert_corner_moves(read_back(path))
    # (a) for the turned file: its field center is where the straight file has it, turned over.
    records = read_back(out["paths"][1])
    sewn = stitches_of(records)
    x_right = max(x for x, _ in sewn)  # the frame's left side, turned, is now on the right...
    ys = [y for x, y in sewn if x_right - x <= 1]
    assert_centered(records, (x_right - 500, max(ys) - 360))  # ...and its y = 0 end (design) is its lowest
    if ext == "jef":
        assert_jef_counts_from_the_field_center(out["paths"][1], records, (x_right - 500, max(ys) - 360))
    assert_sews_the_design(zip(out["paths"], hoop["positions"]), layout.render(d), turned={"b"})
    with pytest.raises(AssertionError):  # not turned back, it would sew the wrong way round
        assert_sews_the_design(zip(out["paths"], hoop["positions"]), layout.render(d))


@pytest.mark.parametrize("ext", ["pes", "jef"])
def test_a_part_reaching_one_edge_declares_no_more_than_it_needs(tmp_path, ext):
    """(e): sewing from x = 10 to the field's right edge only: the file is as wide as the field, so
    that its middle is the field center, and no taller than its stitching needs."""
    d = lay(line("right", [(10, -85), (50, -85), (50, 85), (10, 85)], closed=True))
    out = exported(d, HOOP, tmp_path, f"design.{ext}")
    assert len(out["paths"]) == 3
    heights = []
    for path, position, top in zip(out["paths"], POSITIONS, (-85, -18, 18)):  # where each part starts, y
        records = read_back(path)
        x0, y0, x1, y1 = bounds_of(records)
        assert x1 - x0 == pytest.approx(1000, abs=1)
        heights.append(y1 - y0)
        sewn = stitches_of(records)
        assert max(x for x, _ in sewn) == x1 and min(x for x, _ in sewn) > x0 + 590
        center = (max(x for x, _ in sewn) - 500, min(y for _, y in sewn) + (position["y_mm"] - top) * 10)
        assert_centered(records, center)
        if ext == "jef":
            assert_jef_counts_from_the_field_center(path, records, center)
        assert_corner_moves(records)
    # Top sews from y = -85 to the seam at -18: 49 mm above its center, 18 below.
    assert heights == pytest.approx([980, 360, 980], abs=1)
    assert_sews_the_design(zip(out["paths"], POSITIONS), layout.render(d))


@pytest.mark.parametrize("ext", ["pes", "jef", "dst"])  # pyembroidery moves to a first stitch by itself except in DST-likes
def test_the_corner_moves_add_no_stitches(tmp_path, ext):
    """(c): the two moves are jumps, nothing is sewn at the corners, and each file sews exactly its
    part's stitches. (A diamond never sews at a corner of its parts' boxes.)"""
    d = lay(line("diamond", [(0, -85), (50, 0), (0, 85), (-50, 0)], closed=True))
    out = exported(d, HOOP, tmp_path, f"design.{ext}")
    blocks, sections, _, _ = plan_for(d, HOOP)
    for path, sec in zip(out["paths"], sections):
        records = read_back(path)
        part = split.section_pattern(blocks, sec)
        assert len(stitches_of(records)) == sum(1 for *_, c in part.stitches if c & pe.COMMAND_MASK == pe.STITCH)
        # (A DST trim wiggles 0.2 mm past the outline its header declares.)
        outline = _dst_extents(path) if ext == "dst" else bounds_of(records)
        assert_corner_moves(records, outline)
        x0, y0, x1, y1 = outline
        corners = {(x0, y0), (x1, y1), (x0, y1), (x1, y0)}
        assert not corners & set(stitches_of(records))
        # The first stitch is made where the needle already is: no stitch along the way to it.
        first = next(i for i, r in enumerate(records) if r[2] == pe.STITCH)
        assert records[first - 1][:2] == records[first][:2]


@pytest.mark.parametrize("ext", ["pes", "jef", "dst"])
def test_ludd_reads_each_position_file_with_its_whole_outline(tmp_path, ext):
    """LUDD's own reader (as opening or batch-converting the file would) keeps both corner moves,
    though pyembroidery's JEF and DST readers drop jumps that add up to nothing."""
    out = exported(full_design(), HOOP, tmp_path, f"design.{ext}")
    for path in out["paths"]:
        loaded = design.load(path)
        # (DST's reader also drops the trim wiggles, which leaves the outline its header declares.)
        assert loaded.bounds() == (_dst_extents(path) if ext == "dst" else bounds_of(read_back(path))), Path(path).name
        assert_corner_moves([(x, y, c & pe.COMMAND_MASK) for x, y, c in loaded.stitches], loaded.bounds())


def test_a_stitch_goes_to_the_nearest_position_and_a_tie_to_the_earlier():
    def owners(positions):
        p = pe.EmbPattern()
        p.add_thread(pe.EmbThread("#000000"))
        for y in (-18.0, -17.999, -18.001):
            p.add_stitch_absolute(pe.JUMP, 0, y * 10)
            p.add_stitch_absolute(pe.STITCH, 0, y * 10)
        p.add_stitch_absolute(pe.END, 0, 0)
        _, sections, _, _ = split.plan(p, 100, 172, 10.0, positions)
        return {round(run[0][1], 3): sec.name for sec in sections for _, run, _ in sec.runs}

    assert owners(POSITIONS) == {-18.0: "Top", -17.999: "Middle", -18.001: "Top"}
    assert owners([POSITIONS[1], POSITIONS[0], POSITIONS[2]])[-18.0] == "Middle"


def test_a_stitch_nearer_a_position_that_cant_hold_it_goes_to_one_that_can():
    """Only a stitch outside every field is refused, so a small field near a stitch it can't reach
    (a profile of your own) doesn't take it."""
    positions = [
        {"id": "big", "name": "Big", "x_mm": 0, "y_mm": 0, "width_mm": 100, "height_mm": 100},
        {"id": "small", "name": "Small", "x_mm": 30, "y_mm": 30, "width_mm": 20, "height_mm": 20},
    ]
    p = pe.EmbPattern()
    p.add_thread(pe.EmbThread("#000000"))
    for x in (440, 450):
        p.add_stitch_absolute(pe.STITCH, x, -50)  # nearer Small's center, but only Big holds it
    p.add_stitch_absolute(pe.END, 0, 0)
    _, sections, _, _ = split.plan(p, 100, 100, 10.0, positions)
    assert [s.name for s in sections] == ["Big"]


def test_thread_across_a_gap_between_positions_is_refused():
    positions = [
        {"id": "a", "name": "A", "x_mm": 0, "y_mm": -30, "width_mm": 40, "height_mm": 40},
        {"id": "b", "name": "B", "x_mm": 0, "y_mm": 30, "width_mm": 40, "height_mm": 40},
    ]
    p = pe.EmbPattern()
    p.add_thread(pe.EmbThread("#000000"))
    p.add_stitch_absolute(pe.STITCH, 0, -120)
    p.add_stitch_absolute(pe.STITCH, 0, 120)  # both ends in a field, the thread between them not
    p.add_stitch_absolute(pe.END, 0, 0)
    with pytest.raises(split.SplitError, match=re.escape(OUTSIDE)):
        split.plan(p, 40, 100, 10.0, positions)


def _runs_pattern(*runs, color="#000000") -> pe.EmbPattern:
    """Runs of stitches 1 mm apart along straight lines: ((x0, y0), (x1, y1)) in mm."""
    p = pe.EmbPattern()
    p.add_thread(pe.EmbThread(color))
    for (x0, y0), (x1, y1) in runs:
        n = int(round(max(abs(x1 - x0), abs(y1 - y0))))
        pts = [(round((x0 + (x1 - x0) * k / n) * 10), round((y0 + (y1 - y0) * k / n) * 10)) for k in range(n + 1)]
        p.add_stitch_absolute(pe.JUMP, *pts[0])
        for x, y in pts:
            p.add_stitch_absolute(pe.STITCH, x, y)
    p.add_stitch_absolute(pe.END, 0, 0)
    return p


def _where(sections) -> dict:
    """Which positions sew each run, by the run's x (mm): [(position, y from, y to)]."""
    out: dict = {}
    for sec in sections:
        for _, run, _ in sec.runs:
            ys = [y for _, y in run]
            out.setdefault(round(run[0][0]), []).append((sec.name, round(min(ys), 1), round(max(ys), 1)))
    return out


def test_a_crossing_run_is_sewn_whole_when_it_fits():
    p = _runs_pattern(
        ((0, -25), (0, -11)),    # crosses the seam, fits Top's window and Middle's: whole, at Top (the nearer)
        ((10, -55), (10, 14)),   # fits Top's field but not its window (1 mm in), nor Middle's: cut
        ((20, -55), (20, 13)),   # reaches exactly Top's window, which alone holds it: whole
        ((-20, -12), (-20, 30)),  # crosses the other seam; whole where its middle is
    )
    _, sections, _, _ = split.plan(p, 100, 172, 10.0, POSITIONS)
    assert _where(sections) == {
        0: [("Top", -25.0, -11.0)],
        10: [("Top", -55.0, -18.0), ("Middle", -18.0, 14.0)],
        20: [("Top", -55.0, 13.0)],
        -20: [("Middle", -12.0, 30.0)],
    }


def test_layering_is_kept_across_positions():
    """A run crossing a seam is sewn whole only where that keeps what's on top: nothing it covers
    may be sewn in a later position, nor anything that covers it in an earlier one."""
    under = ((-5, -15), (5, -15))   # sewn first, in Middle's part
    over = ((0, -25), (0, -11))     # sewn over it; whole at Top would put it underneath
    _, sections, _, _ = split.plan(_runs_pattern(under, over), 100, 172, 10.0, POSITIONS)
    assert _where(sections)[0] == [("Middle", -25.0, -11.0)]
    tall = ((0, -55), (0, -10))     # fits only Top's window: it has to be cut
    _, sections, _, _ = split.plan(_runs_pattern(under, tall), 100, 172, 10.0, POSITIONS)
    assert _where(sections)[0] == [("Top", -55.0, -18.0), ("Middle", -18.0, -10.0)]
    # Real shapes: a red base and a blue top over the seam.
    for top in ((-20, -22, 0, -12), (-20, -16, 0, -6)):
        d = lay(fill("base", -40, -40, 40, 5, "#cc0000"), fill("top", *top, "#0000cc"))
        blocks, sections, _, _ = plan_for(d, HOOP)
        blue = [(s.index, split._bounds(run)) for s in sections for bi, run, _ in s.runs if blocks[bi][0]["color"] == "#0000cc"]
        for s in sections:
            for bi, run, _ in s.runs:
                if blocks[bi][0]["color"] != "#cc0000":
                    continue
                covered = [q for q in run for k, b in blue
                           if s.index > k and b[0] + 0.5 < q[0] < b[2] - 0.5 and b[1] + 0.5 < q[1] < b[3] - 0.5]
                assert not covered, f"red sewn over blue at {s.name}"


# ---------------------------------------------------------------- free splitting stays as it was


def _free_pattern() -> pe.EmbPattern:
    """A hand-made design, all straight lines on whole 0.1 mm (so every computer splits it alike):
    rows across the whole width, a short run over a seam, a stop, a dot, a long line down and runs
    on top of one another, 180 x 150 mm."""
    p = pe.EmbPattern()
    p.add_thread(pe.EmbThread("#cc0000", "Red"))

    def run(x0, y0, x1, y1, step=30):
        n = max(1, max(abs(x1 - x0), abs(y1 - y0)) // step)
        pts = [(x0 + (x1 - x0) * i // n, y0 + (y1 - y0) * i // n) for i in range(n + 1)]
        p.add_stitch_absolute(pe.JUMP, *pts[0])
        for x, y in pts:
            p.add_stitch_absolute(pe.STITCH, x, y)

    for y in range(0, 601, 50):
        run(0, y, 1800, y)
    p.add_stitch_absolute(pe.STOP, 1800, 600)
    run(500, 1000, 750, 1000)
    run(850, 300, 850, 700)
    p.add_stitch_absolute(pe.COLOR_CHANGE, 850, 700)
    p.add_thread(pe.EmbThread("#0000cc", "Blue"))
    run(900, 0, 900, 1500)
    run(300, 1200, 300, 1200)
    run(550, 620, 650, 620)
    run(1200, 1450, 1800, 1500)
    p.add_stitch_absolute(pe.END, 0, 0)
    return p


def _free_fingerprint() -> dict:
    blocks, sections, grid, bounds = split.plan(_free_pattern(), 100, 100, 10)
    return {
        "grid": list(grid),
        "bounds": [round(v, 2) for v in bounds],
        "sections": [{
            "at": [s.col, s.row],
            "cell": [round(v, 2) for v in s.cell],
            "window": [round(v, 2) for v in s.window],
            "runs": len(s.runs),
            "cut": sum(1 for r in s.runs if r[2]),
            "stops": s.stops[-1] if s.stops else 0,
            "marks": [[round(x, 2), round(y, 2)] for x, y in s.marks_start + s.marks_end],
            "sewn": digest_pattern_steady(split.section_pattern(blocks, s))["sha1"],
        } for s in sections],
    }


def _section(at, cell, window, runs, cut, stops, marks, sewn) -> dict:
    return {"at": at, "cell": cell, "window": window, "runs": runs, "cut": cut, "stops": stops, "marks": marks,
            "sewn": sewn}


# Recorded from split.py as it was before positions (commit d4d6a53).
FREE_EXPECTED = {"grid": [3, 2], "bounds": [0.0, 0.0, 180.0, 150.0], "sections": [
    _section([0, 0], [0.0, 0.0, 60.0, 75.0], [-19.0, -11.5, 79.0, 86.5], 13, 13, 0,
             [[44.0, -8.5], [76.0, 83.5], [-16.0, 66.5], [76.0, 83.5]], "0c72677b86014e721d134f09cd0ad78b7936e6d3"),
    _section([1, 0], [60.0, 0.0, 120.0, 75.0], [41.0, -11.5, 139.0, 86.5], 16, 14, 1,
             [[44.0, -8.5], [76.0, 83.5], [104.0, -8.5], [136.0, 83.5], [44.0, 66.5], [136.0, 83.5]],
             "c3b45f75b638f6bb7fae0d692e59a8ec504d5928"),
    _section([2, 0], [120.0, 0.0, 180.0, 75.0], [101.0, -11.5, 199.0, 86.5], 13, 13, 0,
             [[104.0, -8.5], [136.0, 83.5], [104.0, 66.5], [196.0, 83.5]], "b7906f9510b543cdc820d64bd2ef440dd0c090b3"),
    _section([0, 1], [0.0, 75.0, 60.0, 150.0], [-19.0, 63.5, 79.0, 161.5], 1, 0, 1,
             [[-16.0, 66.5], [76.0, 83.5], [44.0, 66.5], [76.0, 158.5]], "8fe636db6650e636dcb3a7f939e3ee9341686b16"),
    _section([1, 1], [60.0, 75.0, 120.0, 150.0], [41.0, 63.5, 139.0, 161.5], 2, 1, 1,
             [[44.0, 66.5], [136.0, 83.5], [44.0, 66.5], [76.0, 158.5], [104.0, 66.5], [136.0, 158.5]],
             "783358385003494a4923ef58322630d70ce9cb2a"),
    _section([2, 1], [120.0, 75.0, 180.0, 150.0], [101.0, 63.5, 199.0, 161.5], 1, 0, 1,
             [[104.0, 66.5], [196.0, 83.5], [104.0, 66.5], [136.0, 158.5]], "e4f8c9fa51641a64c47a94e9ee213c0f9ed54fe0"),
]}


def test_free_splitting_is_unchanged():
    """With no positions the split is exactly what it was before this change (recorded then)."""
    assert _free_fingerprint() == FREE_EXPECTED
    assert split.plan(_free_pattern(), 100, 100, 10, None)[2] == tuple(FREE_EXPECTED["grid"])


# ---------------------------------------------------------------- file names


def _row_of_positions(names) -> dict:
    """Eight positions side by side, each 20 mm wide, 10 mm apart."""
    return {"id": "row", "name": "Row", "width_mm": 90, "height_mm": 20, "positions": [
        {"id": f"p{k}", "name": name, "x_mm": -35 + 10 * k, "y_mm": 0, "width_mm": 20, "height_mm": 20}
        for k, name in enumerate(names)]}


def test_position_names_make_safe_distinct_file_names(tmp_path):
    names = ["../up", "Top", "top", "CON", "a/b\\c:d", "a_b_c_d", "dots...  ", "\u202e\x07new\nline"]
    hoop = _row_of_positions(names)
    out = exported(lay(line("across", [(-40, 0), (40, 0)])), hoop, tmp_path / "files", "design.pes")
    saved = [Path(p) for p in out["paths"]]
    assert len(saved) == 8 and all(p.parent == (tmp_path / "files").resolve() and p.is_file() for p in saved)
    assert len({p.name.casefold() for p in saved}) == 8
    for p in saved:
        label = p.name[len("design ("):-len(").pes")]
        assert label and not re.search(r'[\\/:*?"<>|\x00-\x1f\u202e]', label)
        assert label == label.strip(". ") and len(label) <= 48 and label.upper() not in design.RESERVED_NAMES
    assert sorted(p.name for p in (tmp_path / "files").iterdir()) == sorted(p.name for p in saved)
    # The plan says what each file will be called, so the app can list them.
    labels = [p.name[len("design ("):-len(").pes")] for p in saved]
    assert [s["label"] for s in layout.split_plan(lay(line("across", [(-40, 0), (40, 0)])), hoop)["sections"]] == labels
    assert [s["label"] for s in out["sections"]] == labels


def test_splitting_by_position_never_overwrites(tmp_path):
    first = exported(full_design(), HOOP, tmp_path)["paths"]
    before = [Path(p).read_bytes() for p in first]
    again = exported(full_design(), HOOP, tmp_path)["paths"]
    assert [Path(p).name for p in again] == [f"design (1) ({n}).pes" for n in ("Top", "Middle", "Bottom")]
    assert [Path(p).read_bytes() for p in first] == before


def test_positions_sent_with_the_hoop_are_checked(tmp_path):
    bad = {**HOOP, "positions": [{**POSITIONS[0], "rotate": 90}, POSITIONS[1]]}
    for call in (lambda: layout.split_plan(full_design(), bad), lambda: exported(full_design(), bad, tmp_path)):
        with pytest.raises(split.SplitError, match="rotate must be 0 or 180"):
            call()
    assert not list(tmp_path.glob("*.pes"))


def test_a_record_outside_its_field_is_never_written(tmp_path):
    """Even one that preparing for the machine added: here a cut-stop's lock stitch, which has
    nowhere to head after a single stitch on the field's right edge, goes 0.7 mm past it."""
    p = pe.EmbPattern()
    p.add_thread(pe.EmbThread("#000000"))
    for x, y, c in [(-100, 0, pe.STITCH), (-80, 0, pe.STITCH), (-80, 0, pe.TRIM), (500, 0, pe.JUMP), (500, 0, pe.STITCH)]:
        p.add_stitch_absolute(c, x, y)
    p.add_stitch_absolute(pe.END, 500, 0)
    positions = [{**POSITIONS[1]}, {**POSITIONS[0]}]
    blocks, sections, _, _ = split.plan(p, 100, 172, 10.0, positions)
    from threadline_engine.prepare import Options, prepare

    part, _ = prepare(split.section_pattern(blocks, sections[0]),
                      Options.from_dict({"cut_stops": {"enabled": True, "include_untrimmed": True}}), "pes")
    assert any(abs(x) > 500 for x, _, _ in part.stitches)
    with pytest.raises(split.SplitError, match=re.escape(OUTSIDE)):
        split.keep_place(part, sections[0])


def test_nothing_is_saved_unless_every_part_can_be(tmp_path, monkeypatch):
    """A part refused after the first (a record outside its field) leaves no files behind."""
    real, calls = split.keep_place, []

    def second_fails(pattern, sec, ext=""):
        calls.append(sec.name)
        if len(calls) == 2:
            raise split.SplitError(OUTSIDE)
        return real(pattern, sec, ext)

    monkeypatch.setattr(split, "keep_place", second_fails)
    with pytest.raises(split.SplitError, match=re.escape(OUTSIDE)):
        exported(full_design(), HOOP, tmp_path)
    assert len(calls) == 2 and not list(tmp_path.glob("*"))


def test_cut_stops_keep_each_part_in_place(tmp_path):
    """What preparing for the machine adds (cut-stops and their lock stitches) is framed too."""
    d = full_design()
    options = {"machine": "brother-pe550d", "hoop": "4x6.75-multi", "cut_stops": {"enabled": True}}
    out = exported(d, HOOP, tmp_path, options=options)
    assert out["stops_added"] > 0
    for path in out["paths"]:
        assert_corner_moves(read_back(path))
    placed_all = []
    for path, position in zip(out["paths"], POSITIONS):
        placed_all += placed(read_back(path), position)
    original = sewn_mm(layout.render(d).pattern)
    tree = shapely.STRtree(shapely.points(placed_all))
    _, dist = tree.query_nearest(shapely.points(original), return_distance=True, all_matches=False)
    assert float(dist.max()) <= 0.1 + 1e-6


def _vp3_extents(path) -> tuple:
    """A VP3 header's extents (left, top, right, bottom) in 0.1 mm: it has no jump records, so its
    declared outline is all that places it."""
    data = Path(path).read_bytes()
    at = 6
    length = struct.unpack(">H", data[at:at + 2])[0]
    at += 2 + length + 3 + 4
    length = struct.unpack(">H", data[at:at + 2])[0]
    at += 2 + length
    right, minus_top, left, minus_bottom = struct.unpack(">iiii", data[at:at + 16])
    return left / 100, -minus_top / 100, right / 100, -minus_bottom / 100


def _dst_extents(path) -> tuple:
    """A DST header's extents (left, top, right, bottom) in 0.1 mm, from its start point."""
    header = Path(path).read_bytes()[:512].decode("ascii", "replace")
    found = {k: int(re.search(re.escape(k) + r":\s*(\d+)", header)[1]) for k in ("+X", "-X", "+Y", "-Y")}
    return -found["-X"], -found["-Y"], found["+X"], found["+Y"]


@pytest.mark.parametrize("ext", sorted(f["ext"] for f in design.formats()["write"]))
def test_every_format_keeps_each_part_in_place(tmp_path, ext):
    """Every format split export can write: the file's outline is centered on the field center,
    so that center (the file's own origin, except PES and PEC, which start at their corner) and the
    stitches around it give the design back."""
    d = full_design()
    out = exported(d, HOOP, tmp_path, f"design.{ext}")
    assert len(out["paths"]) == 3
    r = layout.render(d)
    original = shapely.STRtree(shapely.linestrings([[a, b] for a, b in sewn_segments(r.pattern)]))
    sewn_count = 0
    for path, position in zip(out["paths"], POSITIONS):
        records = read_back(path)
        if ext in ("vp3", "dst"):
            # VP3 has no jump records, and DST writes each trim as a 0.2 mm wiggle: their headers
            # hold the framed outline, and both are placed from their origin.
            x0, y0, x1, y1 = (_vp3_extents if ext == "vp3" else _dst_extents)(path)
            assert (x0 + x1, y0 + y1) == (0, 0) and x1 * 2 == 1000, (x0, y0, x1, y1)
            center = (0.0, 0.0)
        else:
            center = outline_center(records)
            if ext not in ("pes", "pec"):  # relative to the field center, as written
                assert abs(center[0]) <= UNITS_TOL and abs(center[1]) <= UNITS_TOL, center
        pts = [((x - center[0]) / 10 + position["x_mm"], (y - center[1]) / 10 + position["y_mm"])
               for x, y in stitches_of(records)]
        _, dist = original.query_nearest(shapely.points(pts), return_distance=True, all_matches=False)
        assert float(dist.max()) <= 0.1 + 1e-6, f"{Path(path).name}: {dist.max():.3f} mm off"
        sewn_count += len(pts)
    assert sewn_count >= len(sewn_mm(r.pattern))


def test_one_file_bigger_than_every_field_says_so(tmp_path):
    """Saved as one file (One file per name does that), a design bigger than any one position's field
    says it can't be sewn that way."""
    options = {"machine": "brother-pe550d", "hoop": "4x6.75-multi"}
    for r in (layout.preview_export(full_design(), options, "pes"),
              layout.export(full_design(), str(tmp_path / "one.pes"), options),
              layout.export(full_design(), str(tmp_path / "one.jef"), options)):
        said = [w for w in r["warnings"] if w["code"] == "hoop_positions"]
        assert len(said) == 1 and said[0]["level"] == "warning"
        # First of the warnings, as One file per name shows only the first.
        assert [w["code"] for w in r["warnings"] if w["level"] != "info"][0] == "hoop_positions"
        assert "one file" in said[0]["message"] and "4\" × 6.75\" multi-position" in said[0]["message"]
        assert "Save for machine" in said[0]["message"]
    # Judged as the app judges it, to 0.1 mm: 100.04 mm tall fits one position's 100 mm.
    edge = lay(line("edge", [(-45, -50.02), (45, -50.02), (45, 50.02), (-45, 50.02)], closed=True))
    assert layout.render_summary(edge)["info"]["height_mm"] == 100.0
    for fits in (lay(fill("a", -45, -45, 45, 45)), edge):
        assert not [w for w in layout.preview_export(fits, options, "pes")["warnings"] if w["code"] == "hoop_positions"]
    for hoop in ("4x4",):  # no positions: only the usual hoop check
        warnings = layout.preview_export(full_design(), {**options, "hoop": hoop}, "pes")["warnings"]
        assert [w["code"] for w in warnings if w["code"].startswith("hoop")] == ["hoop_too_big"]
    # Bigger than the whole hoop too: the usual "too big" says it.
    big = layout.preview_export(lay(fill("a", -60, -90, 60, 90)), options, "pes")["warnings"]
    assert [w["code"] for w in big if w["code"].startswith("hoop")] == ["hoop_too_big"]


def test_the_most_positions_is_a_small_number(tmp_path):
    hoop = _row_of_positions([str(k) for k in range(8)])
    assert len(layout.split_plan(lay(line("across", [(-40, 0), (40, 0)])), hoop)["sections"]) == 8
    assert profiles.MAX_POSITIONS == 8
    extra = {**hoop, "positions": hoop["positions"] + [{**hoop["positions"][0], "id": "p8"}]}
    with pytest.raises(split.SplitError, match="at most 8 positions"):
        layout.split_plan(lay(line("across", [(-40, 0), (40, 0)])), extra)
