"""Splitting a design that's bigger than the hoop into several hoopings.

How it works (kept simple and documented on purpose; see the patent note in docs/PLAN.md):

1. The design's area is divided into a grid of equal cells, as few as fit the hoop. Each hooping's
   sewing window is the hoop's size, centred on its cell, so neighbouring windows overlap.
2. Each run of stitches (one object's stitching between jumps) is cut where it crosses from one
   cell into the next (the cut lands exactly on the seam, so the halves meet), and each piece is
   sewn in its own cell's hooping. A run that crosses a seam is sewn whole instead (cleaner) when it
   fits one hooping's window and doing so can't change what's on top: nothing it overlaps that is
   sewn before it may end up in a later hooping, nor anything sewn after it in an earlier one.
   STOPs (applique placement and tack-down, stops you inserted) are kept in every hooping.
   A hooping that would sew nothing is left out.
3. Alignment marks, small crosses inside both windows (on bare fabric where there is room, so they
   can be pulled out), are sewn at the end of the earlier hooping and at the start of the later
   one. After re-hooping, the start of the next file sews over the first marks: if the needle
   lands on them, everything lines up.
4. Each hooping becomes its own file, centred on its window. Within it, colours keep the design's
   order; across hoopings, overlapping stitching keeps its layering (see 2).

A hoop with positions (profiles.py: the machine moves it between fixed fields without
re-hooping) is split at those fields instead, with no alignment marks:

1. The design is where it is on the hoop: its (0, 0) is the hoop's center. A stitch is refused
   only when it lies outside every position's full field, compared as the file will hold it (0.1 mm
   from the field's center; on the edge is inside). A stitch is sewn at the position whose center
   is nearest, among the fields that hold it (distances to a millionth of a mm; equally near, the
   position earlier in the profile). For equal fields in a line, such as Brother's, that is simply
   the nearest center.
2. A run is cut where its position changes: on the line halfway between the two centers, or, where
   only one of the two fields reaches, at that field's edge. A crossing run is sewn whole as in 2
   above when it fits a position's window (its field less SAFETY_MM). Stops are kept, and a
   position with nothing to sew gets no file.
3. The machine centres a design by the size its file declares, so each position's file starts with
   two needle-up moves to opposite corners of the smallest box centred on the field's center that
   holds all its records (keep_place). Its outline is then centred on the field's center, no
   bigger than the field. A position with rotate 180 has its section turned half a turn about that
   center. All positions mode works on stitches rounded to a millionth of a mm, so every computer
   splits a design the same way.

Units: stitches are in 0.1 mm (pyembroidery); everything else here is millimetres.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pyembroidery as pe

from .digitize.stitches import tie_in, tie_off

SAFETY_MM = 1.0  # stay this far inside the hoop's sewing field
MARK_ARM_MM = 3.0
MARK_CLEAR_MM = 1.0  # keep crosses this far from the design's thread where there's room
OCC_CELL_MM = 0.5
CUT_START, CUT_END = 1, 2  # a piece of a run starts / ends on a seam
MARK_THREAD = {"color": "#e0218a", "name": "Alignment marks (pull out afterwards)", "catalog": "", "brand": ""}
JOIN_TRIM_MM = 3.0
OUTSIDE = "Part of the design is outside the hoop's positions. Move it or make it smaller."
# pyembroidery's JEF and DST readers (LUDD's too) drop a run of jumps that adds up to nothing.
CLIPPING_READERS = ("jef", "dst")
_EPS = 1e-9


class SplitError(Exception):
    rpc_code = -32000  # rpc.APP_ERROR


@dataclass
class Section:
    index: int
    col: int
    row: int
    cell: tuple[float, float, float, float]
    window: tuple[float, float, float, float]
    # (colour block index, [(x, y), ...] in mm, cut at a seam) in sewing order
    runs: list[tuple[int, list[tuple[float, float]], bool]] = field(default_factory=list)
    # For each run: how many STOPs came before it in the design (a rise means "stop here first").
    stops: list[int] = field(default_factory=list)
    marks_start: list[tuple[float, float]] = field(default_factory=list)
    marks_end: list[tuple[float, float]] = field(default_factory=list)
    # A hoop's position: its name; 180 if its file is sewn turned half a turn; how far its field
    # reaches from its center, +/- in file units (None: free splitting); and where a run may be
    # sewn whole (the field less SAFETY_MM; None: the window).
    name: str = ""
    rotate: int = 0
    reach: tuple[int, int] | None = None
    whole: tuple[float, float, float, float] | None = None

    @property
    def center(self) -> tuple[float, float]:
        x0, y0, x1, y1 = self.window
        return (x0 + x1) / 2, (y0 + y1) / 2


def _blocks(pattern: pe.EmbPattern, stop_counts: dict[int, int] | None = None) -> list[tuple[dict[str, str], list[list[tuple[float, float]]]]]:
    """Colour blocks, each a thread and its runs of stitches (mm), split at jumps, trims and stops.
    `stop_counts` (if given) is filled with id(run) -> how many STOPs came before that run."""
    threads = pattern.threadlist
    out: list[tuple[dict[str, str], list[list[tuple[float, float]]]]] = []
    cur: list[list[tuple[float, float]]] = []
    run: list[tuple[float, float]] = []
    color = 0
    stops = 0

    def thread(i: int) -> dict[str, str]:
        t = threads[i] if i < len(threads) else None
        if t is None:
            return {"color": "#000000", "name": "", "catalog": "", "brand": ""}
        return {"color": t.hex_color(), "name": t.description or "", "catalog": t.catalog_number or "", "brand": t.brand or ""}

    def end_run() -> None:
        nonlocal run
        if run:  # a single stitch on its own (a dot) is kept too
            cur.append(run)
            if stop_counts is not None:
                stop_counts[id(run)] = stops
        run = []

    for x, y, cmd in pattern.stitches:
        c = cmd & pe.COMMAND_MASK
        if c == pe.STITCH:
            run.append((x / 10.0, y / 10.0))
        elif c == pe.COLOR_CHANGE:
            end_run()
            out.append((thread(color), cur))
            cur = []
            color += 1
        elif c == pe.END:
            break
        else:
            end_run()
            if c == pe.STOP:
                stops += 1
            if c == pe.JUMP:
                run = []
    end_run()
    out.append((thread(color), cur))
    return [(t, runs) for t, runs in out if runs]


def _bounds(pts: list[tuple[float, float]]) -> tuple[float, float, float, float]:
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)


def _inside(b: tuple[float, float, float, float], w: tuple[float, float, float, float]) -> bool:
    return b[0] >= w[0] and b[1] >= w[1] and b[2] <= w[2] and b[3] <= w[3]


def _grid(bounds: tuple[float, float, float, float], hoop_w: float, hoop_h: float, overlap: float) -> list[Section]:
    x0, y0, x1, y1 = bounds
    w, h = hoop_w - 2 * SAFETY_MM, hoop_h - 2 * SAFETY_MM
    if overlap * 2 >= min(w, h):
        raise SplitError("The overlap is too big for this hoop")
    W, H = x1 - x0, y1 - y0
    # Enough hoopings that neighbouring sewing windows overlap by at least `overlap` (each window
    # is the hoop's size, centred on a cell of W / cols): room for the crosses and for shapes
    # across the seam to be sewn whole.
    cols = 1 if W <= w else math.ceil(W / (w - overlap) - 1e-9)
    rows = 1 if H <= h else math.ceil(H / (h - overlap) - 1e-9)
    cw, ch = W / cols, H / rows
    sections = []
    for r in range(rows):
        for c in range(cols):
            cell = (x0 + c * cw, y0 + r * ch, x0 + (c + 1) * cw, y0 + (r + 1) * ch)
            cx, cy = (cell[0] + cell[2]) / 2, (cell[1] + cell[3]) / 2
            window = (cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2)
            sections.append(Section(len(sections), c, r, cell, window))
    return sections


def _cell_of(sections: list[Section], p: tuple[float, float], cols: int, rows: int, bounds) -> Section:
    x0, y0, x1, y1 = bounds
    c = min(cols - 1, max(0, int((p[0] - x0) / ((x1 - x0) / cols or 1))))
    r = min(rows - 1, max(0, int((p[1] - y0) / ((y1 - y0) / rows or 1))))
    return sections[r * cols + c]


def _cut(run: list[tuple[float, float]], sections, cols, rows, bounds) -> list[tuple[Section, list[tuple[float, float]]]]:
    """Cut a run where it crosses from one cell into another, adding the crossing point to both sides."""
    pieces: list[tuple[Section, list[tuple[float, float]]]] = []
    cur_sec = _cell_of(sections, run[0], cols, rows, bounds)
    if len(run) == 1:
        return [(cur_sec, run)]
    cur = [run[0]]
    for p in run[1:]:
        sec = _cell_of(sections, p, cols, rows, bounds)
        if sec is cur_sec:
            cur.append(p)
            continue
        q = cur[-1]
        # Where the stitch leaves the old cell (the seam).
        cx0, cy0, cx1, cy1 = cur_sec.cell
        t = 1.0
        for edge, a, b in ((cx0, q[0], p[0]), (cx1, q[0], p[0])):
            if (a - edge) * (b - edge) < 0:
                t = min(t, (edge - a) / (b - a))
        for edge, a, b in ((cy0, q[1], p[1]), (cy1, q[1], p[1])):
            if (a - edge) * (b - edge) < 0:
                t = min(t, (edge - a) / (b - a))
        m = (q[0] + (p[0] - q[0]) * t, q[1] + (p[1] - q[1]) * t)
        cur.append(m)
        pieces.append((cur_sec, cur))
        cur_sec, cur = sec, [m, p]
    pieces.append((cur_sec, cur))
    return [(s, pts) for s, pts in pieces if len(pts) > 1]


class _Occupancy:
    """Where the design has thread, on a OCC_CELL_MM grid, to keep the crosses off it."""

    def __init__(self, blocks, bounds) -> None:
        m = 2 * (MARK_ARM_MM + MARK_CLEAR_MM)
        self.x0, self.y0 = bounds[0] - m, bounds[1] - m
        self.w = int(math.ceil((bounds[2] - bounds[0] + 2 * m) / OCC_CELL_MM)) + 1
        self.h = int(math.ceil((bounds[3] - bounds[1] + 2 * m) / OCC_CELL_MM)) + 1
        grid = np.zeros((self.h, self.w), dtype=np.int32)
        for _, runs in blocks:
            for run in runs:
                a = np.asarray(run, dtype=float)
                if len(a) > 1:
                    # Points along every stitch, closer than a cell, so rows of fill mark every cell.
                    seg = np.diff(a, axis=0)
                    n = np.maximum(1, np.ceil(np.hypot(seg[:, 0], seg[:, 1]) / (OCC_CELL_MM / 2))).astype(int)
                    t = np.concatenate([np.arange(k) / k for k in n])
                    start = np.repeat(a[:-1], n, axis=0)
                    a = np.vstack([start + np.repeat(seg, n, axis=0) * t[:, None], a[-1:]])
                ix = ((a[:, 0] - self.x0) / OCC_CELL_MM).astype(int).clip(0, self.w - 1)
                iy = ((a[:, 1] - self.y0) / OCC_CELL_MM).astype(int).clip(0, self.h - 1)
                grid[iy, ix] = 1
        # Summed-area table: thread cells in any box in constant time.
        self.sat = np.zeros((self.h + 1, self.w + 1), dtype=np.int64)
        self.sat[1:, 1:] = grid.cumsum(0).cumsum(1)

    def count(self, x0: float, y0: float, x1: float, y1: float) -> int:
        """Cells with thread in the box (mm)."""
        c0 = max(0, int((x0 - self.x0) / OCC_CELL_MM))
        r0 = max(0, int((y0 - self.y0) / OCC_CELL_MM))
        c1 = min(self.w, int(math.ceil((x1 - self.x0) / OCC_CELL_MM)))
        r1 = min(self.h, int(math.ceil((y1 - self.y0) / OCC_CELL_MM)))
        if c1 <= c0 or r1 <= r0:
            return 0
        s = self.sat
        return int(s[r1, c1] - s[r0, c1] - s[r1, c0] + s[r0, c0])


def _occupancy(blocks, bounds) -> _Occupancy:
    return _Occupancy(blocks, bounds)


def _mark_spots(a: Section, b: Section, occ: _Occupancy) -> list[tuple[float, float]]:
    """Two places for crosses inside both hoopings' windows, as far apart as possible, on bare
    fabric where there is any (a cross under later stitching can't be pulled out)."""
    arm, clear = MARK_ARM_MM, MARK_CLEAR_MM
    x0, y0 = max(a.window[0], b.window[0]) + arm, max(a.window[1], b.window[1]) + arm
    x1, y1 = min(a.window[2], b.window[2]) - arm, min(a.window[3], b.window[3]) - arm
    if x1 < x0 or y1 < y0:
        return []
    step = 1.0
    nx, ny = int((x1 - x0) / step) + 1, int((y1 - y0) / step) + 1
    cands = [(x0 + i * (x1 - x0) / max(1, nx - 1), y0 + j * (y1 - y0) / max(1, ny - 1)) for i in range(nx) for j in range(ny)]
    r = arm + clear
    scored = [(occ.count(x - r, y - r, x + r, y + r), (x, y)) for x, y in cands]
    best = min(s for s, _ in scored)
    pool = [p for s, p in scored if s == best]
    if len(pool) < 2:
        pool = [p for s, p in sorted(scored)[:max(2, len(scored) // 20)]]
    # The two spots furthest apart (from the region's middle, the furthest; then the furthest from it).
    mid = ((x0 + x1) / 2, (y0 + y1) / 2)
    p1 = max(pool, key=lambda p: math.dist(p, mid))
    p2 = max(pool, key=lambda p: math.dist(p, p1))
    return [p1, p2] if math.dist(p1, p2) >= 2 * arm else [p1]


def _marks(sections: list[Section], occ: _Occupancy) -> None:
    """Crosses where each hooping meets an earlier one: sewn at the end of the earlier hooping and at
    the start of the later one. Neighbours in the grid are paired; a hooping with no earlier
    neighbour (its neighbours had nothing to sew) pairs with the earlier one its window overlaps most."""
    for s in sections:
        earlier = [p for p in sections if p.index < s.index]
        if not earlier:
            continue
        partners = [p for p in earlier if abs(p.col - s.col) + abs(p.row - s.row) == 1]
        if not partners:
            def shared(p: Section) -> float:
                return max(0.0, min(p.window[2], s.window[2]) - max(p.window[0], s.window[0])) * \
                    max(0.0, min(p.window[3], s.window[3]) - max(p.window[1], s.window[1]))
            best = max(earlier, key=shared)
            partners = [best] if shared(best) > 0 else []
        for p in partners:
            pts = _mark_spots(p, s, occ)
            p.marks_end += pts
            s.marks_start += pts


def _overlap(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> bool:
    return a[0] <= b[2] and b[0] <= a[2] and a[1] <= b[3] and b[1] <= a[3]


# ---------------------------------------------------------------- a hoop's positions


def _units(v_mm: float) -> int:
    """A distance in mm as the file will hold it, in 0.1 mm. Rounded to a millionth first, so
    every computer rounds alike; halves go to the even unit, the same on both sides of 0."""
    return round(round(v_mm * 10, 6))


class _Field:
    """One position's sewing field: its center (mm from the hoop's center) and how far it reaches
    from there in whole file units, so what's inside is what the file holds inside."""

    def __init__(self, k: int, position: dict[str, Any]) -> None:
        self.k = k
        self.x, self.y = float(position["x_mm"]), float(position["y_mm"])
        self.reach = (math.floor(round(float(position["width_mm"]) * 5, 6)),
                      math.floor(round(float(position["height_mm"]) * 5, 6)))
        ux, uy = self.reach
        self.box = (self.x - ux / 10, self.y - uy / 10, self.x + ux / 10, self.y + uy / 10)

    def holds(self, p: tuple[float, float]) -> bool:
        return abs(_units(p[0] - self.x)) <= self.reach[0] and abs(_units(p[1] - self.y)) <= self.reach[1]

    def distance(self, p: tuple[float, float]) -> float:
        return round(math.dist(p, (self.x, self.y)), 6)


def _owner(fields: list[_Field], p: tuple[float, float]) -> int:
    """The position that sews a stitch: the nearest center among the fields that hold it (equally
    near: the one earlier in the profile). SplitError when no field holds it."""
    best = min(((f.distance(p), f.k) for f in fields if f.holds(p)), default=None)
    if best is None:
        raise SplitError(OUTSIDE)
    return best[1]


def _clamped(p: tuple[float, float], f: _Field) -> tuple[float, float]:
    """A stitch its field holds, moved the less than 0.05 mm it may stick out by in mm."""
    return min(max(p[0], f.box[0]), f.box[2]), min(max(p[1], f.box[1]), f.box[3])


def _span(a: tuple[float, float], b: tuple[float, float], f: _Field) -> tuple[float, float] | None:
    """Which part of the line from a to b (0 to 1 along it) lies in a field, or None."""
    lo, hi = 0.0, 1.0
    for axis in (0, 1):
        low, high = f.box[axis], f.box[axis + 2]
        start, step = a[axis], b[axis] - a[axis]
        if abs(step) < _EPS:
            if not low - _EPS <= start <= high + _EPS:
                return None
            continue
        t0, t1 = sorted(((low - start) / step, (high - start) / step))
        lo, hi = max(lo, t0), min(hi, t1)
    return (lo, hi) if lo <= hi + _EPS else None


def _seam_at(a: tuple[float, float], b: tuple[float, float], i: _Field, j: _Field, lo: float, hi: float) -> float:
    """Where to hand a→b from position i to j: on the line halfway between their centers, kept
    within lo..hi (where both fields reach)."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    cross = dx * (j.x - i.x) + dy * (j.y - i.y)
    if abs(cross) < _EPS:  # along the halfway line: change as late, or as early, as the nearer one allows
        return hi if i.distance(a) <= j.distance(a) else lo
    t = ((a[0] - j.x) ** 2 + (a[1] - j.y) ** 2 - (a[0] - i.x) ** 2 - (a[1] - i.y) ** 2) / (2 * cross)
    return min(max(t, lo), max(lo, hi))


def _handovers(fields: list[_Field], q, p, i: int, j: int) -> list[tuple[int, tuple[float, float]]]:
    """How the thread from q (sewn at position i) gets to p (at j): [(position, cut point)], each
    cut point in both fields it joins. Usually one: on the seam between i and j. Where their fields
    don't overlap along the way, through the fields that reach furthest; with none, refused."""
    a, b = _clamped(q, fields[i]), _clamped(p, fields[j])

    def point(t: float) -> tuple[float, float]:
        return a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t

    out: list[tuple[int, tuple[float, float]]] = []
    cur, done = i, 0.0
    to = _span(a, b, fields[j])
    while True:
        here = _span(a, b, fields[cur])
        end = here[1] if here else done
        if to is not None and to[0] <= end + _EPS:
            t = _seam_at(a, b, fields[cur], fields[j], max(to[0], done), end)
            return out + [(j, point(t))]
        onward = [(round(s[1], 6), -f.k, f.k, s[0]) for f in fields
                  if (s := _span(a, b, f)) is not None and s[0] <= end + _EPS and s[1] > end + _EPS]
        if not onward:
            raise SplitError(OUTSIDE)
        _, _, k, start = max(onward)
        done = _seam_at(a, b, fields[cur], fields[k], max(start, done), end)
        out.append((k, point(done)))
        cur = k


def _cut_positions(run: list[tuple[float, float]], sections, fields) -> list[tuple[Section, list[tuple[float, float]]]]:
    """Cut a run where its position changes, adding the cut point to both sides."""
    cur = _owner(fields, run[0])
    if len(run) == 1:
        return [(sections[cur], run)]
    pieces: list[tuple[Section, list[tuple[float, float]]]] = []
    piece = [run[0]]
    for p in run[1:]:
        j = _owner(fields, p)
        if j != cur:
            for k, m in _handovers(fields, piece[-1], p, cur, j):
                if math.dist(piece[-1], m) >= 0.05:  # (nearer, the last stitch is the cut)
                    piece.append(m)
                pieces.append((sections[cur], piece))
                cur, piece = k, [m]
        piece.append(p)
    pieces.append((sections[cur], piece))
    return [(s, pts) for s, pts in pieces if len(pts) > 1]


def _position_sections(positions: list[dict[str, Any]], fields: list[_Field]) -> list[Section]:
    sections = []
    for f, position in zip(fields, positions):
        w, h = float(position["width_mm"]) / 2 - SAFETY_MM, float(position["height_mm"]) / 2 - SAFETY_MM
        sections.append(Section(f.k, 0, 0, f.box, f.box, name=str(position["name"]),
                                rotate=int(position.get("rotate", 0)), reach=f.reach,
                                whole=(f.x - w, f.y - h, f.x + w, f.y + h)))
    return sections


def _rounded(blocks, counts: dict[int, int]):
    """The same blocks with every point rounded to a millionth of a mm (positions mode)."""
    out, again = [], {}
    for thread, runs in blocks:
        mine = []
        for run in runs:
            r = [(round(x, 6), round(y, 6)) for x, y in run]
            again[id(r)] = counts.get(id(run), 0)
            mine.append(r)
        out.append((thread, mine))
    return out, again


def plan(pattern: pe.EmbPattern, hoop_w: float, hoop_h: float, overlap: float = 10.0,
         positions: list[dict[str, Any]] | None = None):
    """(blocks, sections in sewing order, (columns, rows), the design's bounds). `positions`: a
    hoop's positions (profiles.check_positions), to split at them instead of a grid."""
    counts: dict[int, int] = {}
    blocks = _blocks(pattern, counts)
    if positions is not None:
        blocks, counts = _rounded(blocks, counts)
    pts = [p for _, runs in blocks for r in runs for p in r]
    if not pts:
        raise SplitError("There's nothing to split")
    bounds = _bounds(pts)
    if positions is None:
        sections = _grid(bounds, hoop_w, hoop_h, overlap)
        cols = max(s.col for s in sections) + 1
        rows = max(s.row for s in sections) + 1

        def cut_run(run):
            return _cut(run, sections, cols, rows, bounds)

        def home_of(mid):
            return _cell_of(sections, mid, cols, rows, bounds)
    else:
        fields = [_Field(k, p) for k, p in enumerate(positions)]
        sections = _position_sections(positions, fields)

        def cut_run(run):
            return _cut_positions(run, sections, fields)

        def home_of(mid):
            held = [f for f in fields if f.holds(mid)] or fields
            return sections[min((f.distance(mid), f.k) for f in held)[1]]

    # Every run in sewing order, first cut at the seams so each piece lies in one cell.
    runs = []  # [order, block, run, bbox, [(section, points, cut)]]
    for bi, (_, rs) in enumerate(blocks):
        for run in rs:
            pieces = cut_run(run)
            if len({id(sec) for sec, _ in pieces}) == 1:
                pieces = [(pieces[0][0], run)]
                runs.append([len(runs), bi, run, _bounds(run), [(pieces[0][0], run, False)]])
            else:
                # Which ends of each piece lie on a seam: CUT_START, CUT_END or both.
                last = len(pieces) - 1
                runs.append([len(runs), bi, run, _bounds(run), [
                    (sec, pc, (CUT_START if k else 0) | (CUT_END if k < last else 0)) for k, (sec, pc) in enumerate(pieces)]])

    # Sew a seam-crossing run whole when it fits a window and keeps the layering.
    def safe(entry, h: int) -> bool:
        order, _, _, rb, _ = entry
        for other in runs:
            if other is entry or not _overlap(rb, other[3]):
                continue
            for sec, pc, _ in other[4]:
                if not _overlap(rb, _bounds(pc)):
                    continue
                if other[0] < order and sec.index > h:  # sewn before, but in a later hooping: it would cover this
                    return False
                if other[0] > order and sec.index < h:  # sewn after, but in an earlier hooping: this would cover it
                    return False
        return True

    for entry in runs:
        if len(entry[4]) == 1:
            continue
        rb = entry[3]
        mid = ((rb[0] + rb[2]) / 2, (rb[1] + rb[3]) / 2)
        home = home_of(mid)
        fits = sorted((s for s in sections if _inside(rb, s.whole or s.window)), key=lambda s: s is not home)
        for sec in fits:
            if safe(entry, sec.index):
                entry[4] = [(sec, entry[2], 0)]
                break

    for order, bi, run, _, pieces in runs:
        for sec, pc, cut in pieces:
            sec.runs.append((bi, pc, cut))
            sec.stops.append(counts.get(id(run), 0))
    # A hooping with nothing to sew is left out (two badges in opposite corners: 2 hoopings, not 4).
    sections = [s for s in sections if s.runs]
    for i, s in enumerate(sections):
        s.index = i
    if positions is not None:
        cols = len({round(s.center[0], 6) for s in sections})
        rows = len({round(s.center[1], 6) for s in sections})
    elif len(sections) > 1:
        _marks(sections, _occupancy(blocks, bounds))
    return blocks, sections, (cols, rows), bounds


def _mark_stitches(p: tuple[float, float]) -> list[tuple[float, float]]:
    """A plus sign: up, back through the middle, down; left, through, right; back to the middle."""
    x, y, a = p[0], p[1], MARK_ARM_MM
    return [(x, y), (x, y - a), (x, y + a), (x, y), (x - a, y), (x + a, y), (x, y)]


def _tied(run: list[tuple[float, float]], start: bool, end: bool) -> list[tuple[float, float]]:
    recs = [(x, y, pe.STITCH) for x, y in run]
    if start:
        recs = tie_in(recs)
    if end:
        recs = tie_off(recs)
    return [(r[0], r[1]) for r in recs]


def _joined(a: list[tuple[float, float]], b: list[tuple[float, float]]) -> bool:
    """Whether the thread runs on from a to b (at most a short jump, no trim between them)."""
    return math.dist(a[-1], b[0]) <= JOIN_TRIM_MM


def section_pattern(blocks, sec: Section) -> pe.EmbPattern:
    """One hooping as its own design, centred on its window. A hoop's position: in whole file units
    from its field's center, turned half a turn for a turned position."""
    cx, cy = sec.center
    turn = -1 if sec.rotate == 180 else 1

    def at(x: float, y: float) -> tuple[float, float]:
        if sec.reach is None:
            return (x - cx) * 10, (y - cy) * 10
        return turn * _units(x - cx), turn * _units(y - cy)

    out = pe.EmbPattern()
    groups: list[tuple[dict[str, str], list[list[tuple[float, float]]]]] = []
    if sec.marks_start:
        groups.append((MARK_THREAD, [_mark_stitches(p) for p in sec.marks_start]))
    by_block: dict[int, list[tuple[list[tuple[float, float]], int, int]]] = {}
    stops = sec.stops if len(sec.stops) == len(sec.runs) else [0] * len(sec.runs)
    for (bi, run, cut), n_stops in zip(sec.runs, stops):
        by_block.setdefault(bi, []).append((run, n_stops, int(cut)))
    for bi in sorted(by_block):
        rs = by_block[bi]
        tied = []
        for k, (run, n_stops, cut) in enumerate(rs):
            # A run cut at a seam ends there without lock stitches. Add them where the thread will
            # be cut (a trim, stop or colour change next to it); not where the thread runs on to
            # the next piece, as the rows of a fill do at the seam (ties there only pile up holes).
            prev = rs[k - 1] if k else None
            nxt = rs[k + 1] if k + 1 < len(rs) else None
            start = bool(cut & CUT_START) and not (prev and prev[1] == n_stops and _joined(prev[0], run))
            end = bool(cut & CUT_END) and not (nxt and nxt[1] == n_stops and _joined(run, nxt[0]))
            tied.append((_tied(run, start, end) if start or end else run, n_stops))
        groups.append((blocks[bi][0], tied))
    if sec.marks_end:
        groups.append((MARK_THREAD, [(_mark_stitches(p), -1) for p in sec.marks_end]))
    groups = [(t, [r if isinstance(r, tuple) else (r, -1) for r in rs]) for t, rs in groups]

    last = None
    for gi, (thread, runs) in enumerate(groups):
        if gi:
            out.add_stitch_absolute(pe.COLOR_CHANGE, *(last or (0, 0)))
        out.add_thread(pe.EmbThread(thread["color"], thread.get("name", ""), thread.get("catalog", ""),
                                    brand=thread.get("brand", ""), chart=thread.get("brand", "")))
        prev_stops = None
        for run, n_stops in runs:
            # The design stopped here (applique placement, tack-down, a stop you added): so does this file.
            if prev_stops is not None and n_stops > prev_stops and last is not None:
                out.add_stitch_absolute(pe.STOP, *last)
            if n_stops >= 0:
                prev_stops = n_stops
            first = at(*run[0])
            if last is not None and math.dist(first, last) > 0.5:
                if math.dist(first, last) > JOIN_TRIM_MM * 10:
                    out.add_stitch_absolute(pe.TRIM, *last)
                out.add_stitch_absolute(pe.JUMP, *first)
            for x, y in run:
                last = at(x, y)
                out.add_stitch_absolute(pe.STITCH, *last)
    out.add_stitch_absolute(pe.END, *(last or (0, 0)))
    return out


def keep_place(pattern: pe.EmbPattern, sec: Section, ext: str = "") -> pe.EmbPattern:
    """Make a position's file (prepared for the machine) keep its place: the machine centres a
    design by the size its file declares, so before anything is sewn the needle moves, up, to two
    opposite corners of the smallest box centred on the field's center (the origin) that holds
    every record. Then it moves to the first stitch's own point: a PEC writer sews an extra
    stitch when a stitch follows jumps and moves on both axes.

    The second corner is the one in the first stitch's quarter. In the formats whose readers
    (LUDD's too) drop jumps that add up to nothing (CLIPPING_READERS), the move to it goes by way
    of the corner between, so the moves never pass back through the middle, where they started.
    Only a first stitch exactly at the middle still adds up to nothing when such a file is read
    back (the file itself is right).

    Everything is in whole file units, as written; a record outside the field refuses the design.
    Changes `pattern` and returns it."""
    reach_x, reach_y = sec.reach
    recs = [[round(round(x, 6)), round(round(y, 6)), c] for x, y, c in pattern.stitches]
    if any(abs(x) > reach_x or abs(y) > reach_y for x, y, _ in recs):
        raise SplitError(OUTSIDE)
    w, h = max(abs(r[0]) for r in recs), max(abs(r[1]) for r in recs)
    first = next(r for r in recs if r[2] & pe.COMMAND_MASK == pe.STITCH)
    near = (-w if first[0] < 0 else w, -h if first[1] < 0 else h)
    far = (-near[0], -near[1])
    corners = [far, (near[0], far[1]), near] if ext in CLIPPING_READERS else [far, near]
    moves = [[x, y, pe.JUMP] for x, y in [*corners, (first[0], first[1])]]
    pattern.stitches = [*moves, *recs]
    return pattern


def file_center(blocks, sec: Section) -> tuple[float, float]:
    """Where the middle of a hooping's file lies on the design (mm): the point the machine puts at
    the middle of the hoop. A position's file is centred on its field."""
    cx, cy = sec.center
    if sec.reach is not None:
        return cx, cy
    x0, y0, x1, y1 = section_pattern(blocks, sec).bounds()
    return cx + (x0 + x1) / 20, cy + (y0 + y1) / 20


def summary(blocks, sections, grid, bounds) -> dict[str, Any]:
    cols, rows = grid
    positions = any(s.reach is not None for s in sections)
    return {
        "cols": cols,
        "rows": rows,
        "bounds_mm": [round(v, 2) for v in bounds],
        **({"positions": True} if positions else {}),
        "sections": [{
            "index": s.index,
            **({"name": s.name} if s.reach is not None else {}),
            "window_mm": [round(v, 2) for v in s.window],
            "cell_mm": [round(v, 2) for v in s.cell],
            "center_mm": [round(v, 2) + 0.0 for v in file_center(blocks, s)],
            "stitches": sum(len(r) for _, r, _ in s.runs),
            "colors": len({bi for bi, _, _ in s.runs}),
            "marks": [[round(x, 2), round(y, 2)] for x, y in s.marks_start + s.marks_end],
        } for s in sections],
    }
