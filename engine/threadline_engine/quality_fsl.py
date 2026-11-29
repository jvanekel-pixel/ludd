"""The lace checks, run when a design is stitched on wash-away stabilizer only (freestanding lace,
the "fsl" fabric): once the stabilizer washes away, only thread holds the design together.

- fsl_pieces: every stitch drawn 0.4 mm wide on a 0.25 mm grid; more than one connected piece of
  4 mm² or more and the design would come apart.
- fsl_border, one for each lace fill: its edge, sampled every 1 mm, is held by a satin (within half
  its width plus 0.5 mm of its center line) or a line sewn more than once (within 0.6 mm); under 90%
  held, the lattice would fray there.
- fsl_single_run: single running-stitch lines, which can't hold on their own.

Only thread that is sewn and stays counts: each stitch from where the needle was (jumps and trims
draw nothing), without the basting box, which is taken out afterwards. The grid is laid from the
design's own corner, so moving the design doesn't change what the checks say, and distances are
rounded to a millionth, so every computer agrees.

Written from first principles for LUDD. Coordinates are mm.
"""

from __future__ import annotations

import math
from collections import Counter
from typing import Any, Iterator

import numpy as np
import pyembroidery as pe
import shapely

from . import fabrics
from .digitize import stitches as dz
from .digitize.fills import lace as lace_fill
from .digitize.fills.motif import edge_rings
from .digitize.paths import Point, cumulative, dist, flatten, point_at
from .quality import _check

GRID_MM = 0.25  # the grid the thread is drawn on
THREAD_MM = 0.4  # how wide a stitch is drawn
PIECE_MM2 = 4.0  # smaller bits (a stray tie) aren't pieces
MARGIN_MM = 1.0  # round the thread
# Checked before anything is drawn: past these the check says the design is too big to check.
MAX_GRID_CELLS = 16_000_000  # a square 1 m across
MAX_GRID_STEPS = 10_000_000  # thread drawn, counted in grid cells along it: about 2.5 km
DRAW_CHUNK = 200_000  # grid cells along the thread drawn at a time
EDGE_SAMPLE_MM = 1.0
MAX_EDGE_SAMPLES = 100_000  # a longer edge is sampled further apart
HELD_SHARE = 0.9
SATIN_SLACK_MM = 0.5
LINE_HOLD_MM = 0.6
HELD_STYLES = ("triple", "bean", "backstitch", "redwork")  # the line styles sewn more than once
ON_EDGE_MM = 0.05  # a bare place this near the drawn outline is on it (else it's on a hole's edge)
MAX_BORDER_CHECKS = 5  # lace shapes listed; the last says how many more there are


def lace_checks(layout: dict[str, Any], rendered: Any) -> list[dict[str, Any]]:
    """The checks for freestanding lace; none on a fabric that stays. `rendered`: render(layout)."""
    if not fabrics.get(layout.get("fabric")).get("freestanding"):
        return []
    items = layout.get("items") or []
    thread, owner = _thread(layout, rendered)
    sewn = {int(i) for i in np.unique(owner) if i >= 0}
    names = {i: info["name"] for i, info in enumerate(rendered.items)}
    return [*_pieces(thread, owner, names), *_borders(items, sewn, names), *_single_runs(items, sewn, names)]


def _thread(layout: dict, rendered: Any) -> tuple[np.ndarray, np.ndarray]:
    """The thread that stays: each stitch from where the needle was (x0, y0, x1, y1 in mm), and the
    item that sewed it (-1: no one shape, such as travel hidden under later stitching)."""
    from .layout.extras import BASTING_THREAD

    basting = bool((layout.get("basting") or {}).get("enabled"))
    segments: list[tuple] = []
    owner: list[int] = []
    for n, block in enumerate(rendered.blocks):
        if n == 0 and basting and not block.sources and block.thread == BASTING_THREAD:
            continue  # sewn first, and taken out afterwards
        at = None  # where the needle is, with the thread running on from there
        for x, y, command, item, _ in block.recs:
            command &= pe.COMMAND_MASK
            here = (x / 10.0, y / 10.0)
            if command == pe.STITCH:
                segments.append((*(at or here), *here))
                owner.append(item)
                at = here
            elif command == pe.JUMP:
                at = here  # moved there, drawing nothing
            elif command != pe.STOP:
                at = None  # cut: the next stitch starts afresh
    return np.round(np.array(segments, dtype=float).reshape(-1, 4), 6), np.array(owner, dtype=np.int64)


# ---------------------------------------------------------------- pieces


def _drawn(segments: np.ndarray) -> Iterator[tuple[np.ndarray, np.ndarray, np.ndarray]]:
    """The grid cells whose middles lie within half a thread of each segment (given in grid cells),
    a part at a time: (rows, columns, which segment)."""
    radius = THREAD_MM / 2 / GRID_MM
    ax, ay, bx, by = segments.T
    steep = np.abs(by - ay) > np.abs(bx - ax)  # each is walked a cell at a time along its longer way
    a0, a1 = np.where(steep, ay, ax), np.where(steep, ax, ay)  # along, across
    d0, d1 = np.where(steep, by, bx) - a0, np.where(steep, bx, by) - a1
    first = np.ceil(np.minimum(a0, a0 + d0) - radius - 0.5).astype(np.int64)
    steps = np.maximum(np.floor(np.maximum(a0, a0 + d0) + radius - 0.5).astype(np.int64) - first + 1, 0)
    done = np.cumsum(steps)
    start = 0
    while start < len(segments):
        stop = max(start + 1, int(np.searchsorted(done, done[start] - steps[start] + DRAW_CHUNK, side="right")))
        n = steps[start:stop]
        which = np.repeat(np.arange(start, stop), n)
        along = first[which] + np.arange(n.sum()) - np.repeat(np.cumsum(n) - n, n)
        t = np.clip(np.divide(along + 0.5 - a0[which], d0[which], out=np.zeros(len(which)), where=d0[which] != 0), 0, 1)
        near = a1[which] + t * d1[which]
        across = (np.floor(near - 0.5).astype(np.int64) - 1)[:, None] + np.arange(4)  # four cells straddle it
        along, which, across = np.repeat(along, 4), np.repeat(which, 4), across.ravel()
        u, v = along + 0.5 - a0[which], across + 0.5 - a1[which]
        du, dv = d0[which], d1[which]
        square = du * du + dv * dv
        s = np.clip(np.divide(u * du + v * dv, square, out=np.zeros(len(u)), where=square > 0), 0, 1)
        hit = np.round((u - s * du) ** 2 + (v - s * dv) ** 2, 6) <= round(radius * radius, 6)
        rows = np.where(steep[which], along, across)
        columns = np.where(steep[which], across, along)
        yield rows[hit], columns[hit], which[hit]
        start = stop


def _pieces(thread: np.ndarray, owner: np.ndarray, names: dict[int, str]) -> list[dict[str, Any]]:
    """fsl_pieces: the thread drawn on a grid, its pieces counted."""
    if not len(thread):
        return []
    low = np.array([thread[:, [0, 2]].min(), thread[:, [1, 3]].min()]) - MARGIN_MM
    high = np.array([thread[:, [0, 2]].max(), thread[:, [1, 3]].max()]) + MARGIN_MM
    width, height = (int(v) for v in np.ceil(np.round((high - low) / GRID_MM, 6)) + 1)
    longer = np.maximum(np.abs(thread[:, 2] - thread[:, 0]), np.abs(thread[:, 3] - thread[:, 1]))
    steps = float(np.ceil(longer / GRID_MM).sum() + 3 * len(thread))
    if width * height > MAX_GRID_CELLS or steps > MAX_GRID_STEPS:
        across, down = high - low - 2 * MARGIN_MM
        meters = float(np.hypot(thread[:, 2] - thread[:, 0], thread[:, 3] - thread[:, 1]).sum()) / 1000
        return [_check("fsl_pieces", "info", "This design is too big to check whether the lace holds together.",
                       f"It spans {across:,.0f} × {down:,.0f} mm with {meters:,.0f} m of thread, more than the check "
                       "can draw.",
                       "Check by eye that every part touches another or a border.")]
    cells = (thread - np.tile(low, 2)) / GRID_MM
    grid = np.zeros((height, width), dtype=np.uint8)
    for rows, columns, _ in _drawn(cells):
        grid[rows, columns] = 1
    import cv2

    _, labels, stats, _ = cv2.connectedComponentsWithStats(grid, connectivity=8, ltype=cv2.CV_32S)
    least = math.ceil(round(PIECE_MM2 / GRID_MM**2, 6))
    pieces = [int(k) for k in np.flatnonzero(stats[:, cv2.CC_STAT_AREA] >= least) if k > 0]
    if len(pieces) < 2:
        return []
    smallest = min(pieces, key=lambda k: (int(stats[k, cv2.CC_STAT_AREA]), int(stats[k, cv2.CC_STAT_TOP]),
                                          int(stats[k, cv2.CC_STAT_LEFT])))
    left, top, w, h = (int(v) for v in stats[smallest, :4])
    at = [round(float(low[0] + (left + w / 2) * GRID_MM), 2), round(float(low[1] + (top + h / 2) * GRID_MM), 2)]
    item = _sewn_by(cells, owner, labels, smallest, (left, top, w, h))
    fix = "Overlap the loose part with the rest, or add a line or border that touches both."
    if item is not None:
        fix += f" The smallest piece is part of {names.get(item, 'a shape')}."
    return [_check("fsl_pieces", "warning", f"This lace would come apart into {len(pieces)} pieces.",
                   "Once the stabilizer washes away, only thread holds the design together.", fix, at, item)]


def _sewn_by(cells: np.ndarray, owner: np.ndarray, labels: np.ndarray, label: int, box: tuple) -> int | None:
    """The item that sewed most of a piece (of equal ones, the first)."""
    left, top, w, h = box
    xs, ys = cells[:, [0, 2]], cells[:, [1, 3]]
    near = np.flatnonzero((xs.max(axis=1) >= left - 1) & (xs.min(axis=1) <= left + w + 1)
                          & (ys.max(axis=1) >= top - 1) & (ys.min(axis=1) <= top + h + 1))
    counts: Counter = Counter()
    for rows, columns, which in _drawn(cells[near]):
        on = (rows >= 0) & (rows < labels.shape[0]) & (columns >= 0) & (columns < labels.shape[1])
        mine = labels[rows[on], columns[on]] == label
        counts.update(owner[near][which[on][mine]].tolist())
    counts.pop(-1, None)
    return min(counts, key=lambda i: (-counts[i], i)) if counts else None


# ---------------------------------------------------------------- the border


def _placed(item: dict) -> dict:
    """The shape where it sews: its transform applied to its points, as layout/objects.py does."""
    from .layout.model import Transform

    x0, y0, x1, y1 = dz.bounds(dz.geometry_points(item))
    t = Transform.from_dict(item.get("transform"))
    return item if t.is_identity() else dz.transform_geometry(item, t, ((x0 + x1) / 2, (y0 + y1) / 2))


def _line_points(geometry: dict) -> list[Point]:
    """A line's (or a ribbon's center line's) points, round to its start when closed."""
    closed = bool(geometry.get("closed"))
    points = flatten(geometry.get("nodes") or [], closed)[0]
    return [*points, points[0]] if closed and points else points


def _holds(items: list, sewn: set[int]) -> tuple[np.ndarray, np.ndarray]:
    """What holds a lace's edge, as segments (x0, y0, x1, y1) and how near each the edge must come:
    along satins' center lines, as sewn, and lines sewn more than once."""
    segments: list[tuple] = []
    reach: list[float] = []

    def add(points: list[Point], near: list[float]) -> None:
        segments.extend((*a, *b) for a, b in zip(points, points[1:]))
        reach.extend(near)

    for i, item in enumerate(items):
        if i not in sewn:
            continue
        kind, p = item.get("kind"), item.get("params") or {}
        if kind == "satin":
            g = _placed(item).get("geometry") or {}
            widen = dz.SATIN_WIDEN_TO_MM if p.get("auto_widen", True) else 0.0  # thinner spots sew wider
            if g.get("nodes") is not None:
                points = _line_points(g)
                half = max(float(g.get("width_mm") or 3.0), widen) / 2
                add(points, [half + SATIN_SLACK_MM] * max(0, len(points) - 1))
            else:
                pairs = dz.satin_pairs(g.get("rail_a") or [], g.get("rail_b") or [], EDGE_SAMPLE_MM, steady=True)
                half = [max(dist(a, b), widen) / 2 for a, b in pairs]
                add([((a[0] + b[0]) / 2, (a[1] + b[1]) / 2) for a, b in pairs],
                    [(u + v) / 2 + SATIN_SLACK_MM for u, v in zip(half, half[1:])])
        elif kind == "run" and (p.get("style") or "single") in HELD_STYLES:
            points = _line_points(_placed(item).get("geometry") or {})
            add(points, [LINE_HOLD_MM] * max(0, len(points) - 1))
    return np.array(segments, dtype=float).reshape(-1, 4), np.array(reach, dtype=float)


def _held(places: np.ndarray, segments: np.ndarray, reach: np.ndarray) -> np.ndarray:
    """Which places lie within reach of some segment."""
    held = np.zeros(len(places), dtype=bool)
    if not len(segments):
        return held
    tree = shapely.STRtree(shapely.points(places))
    si, pi = tree.query(shapely.linestrings(segments.reshape(-1, 2, 2)), predicate="dwithin", distance=reach + 1e-5)
    a, d, p = segments[si, :2], segments[si, 2:] - segments[si, :2], places[pi]
    square = (d * d).sum(axis=1)
    t = np.clip(np.divide(((p - a) * d).sum(axis=1), square, out=np.zeros(len(si)), where=square > 0), 0, 1)
    off = np.hypot(*(p - a - d * t[:, None]).T)
    held[pi[np.round(off, 6) <= np.round(reach[si], 6)]] = True
    return held


def _longest_bare(held: np.ndarray) -> tuple[int, int]:
    """The longest run of bare places round a ring: how many, and where it starts."""
    n = len(held)
    if not held.any():
        return n, 0
    first = int(np.argmax(held))
    best = start = run = begin = 0
    for k in range(1, n + 1):
        i = (first + k) % n
        if held[i]:
            run = 0
            continue
        if not run:
            begin = i
        run += 1
        if run > best:
            best, start = run, begin
    return best, start


def _bare_edge(item: dict, segments: np.ndarray, reach: np.ndarray) -> tuple | None:
    """Where a lace fill's edge is held less than 90%: (about how many mm are bare, the middle of the
    longest bare stretch, whether the outer edge is bare somewhere, how many holes' edges are)."""
    g = _placed(item).get("geometry") or {}
    parts = sorted(dz.fill_parts(g.get("outline") or [], g.get("holes") or []),
                   key=lambda p: (-round(p.area, 3), round(p.bounds[0], 3), round(p.bounds[1], 3)))
    rings = [ring for part in parts for ring in edge_rings(part)]
    total = sum(ring.length for ring in rings)
    step = max(EDGE_SAMPLE_MM, total / MAX_EDGE_SAMPLES)
    places = []
    for ring in rings:
        n = max(1, math.ceil(round(ring.length / step, 6)))
        spots = shapely.line_interpolate_point(ring, np.arange(n) * (ring.length / n))
        places.append(shapely.get_coordinates(spots))
    held = _held(np.concatenate(places), segments, reach)
    per_ring = np.split(held, np.cumsum([len(p) for p in places])[:-1])
    spacing = [ring.length / len(p) for ring, p in zip(rings, places)]
    bare = sum(float(np.count_nonzero(~h)) * s for h, s in zip(per_ring, spacing))
    if round((total - bare) / total, 6) >= HELD_SHARE:
        return None
    stretches = [(_longest_bare(h), k) for k, h in enumerate(per_ring)]
    (count, start), k = max(stretches, key=lambda s: (round(s[0][0] * spacing[s[1]], 6), -s[1]))
    middle = places[k][(start + (count - 1) // 2) % len(places[k])]
    # Which edges are bare: Shift+B borders the drawn outline only.
    gaps = shapely.points(np.concatenate(places)[~held])
    outline = flatten(g.get("outline") or [], True)[0]
    on_outline = np.round(shapely.distance(shapely.LineString([*outline, outline[0]]), gaps), 3) <= ON_EDGE_MM
    holes = 0
    for hole in g.get("holes") or []:
        if len(hole) >= 3:
            line = flatten(hole, True)[0]
            near = np.round(shapely.distance(shapely.LineString([*line, line[0]]), gaps[~on_outline]), 3)
            holes += bool((near <= ON_EDGE_MM).any())
    return bare, [round(float(middle[0]), 2), round(float(middle[1]), 2)], bool(on_outline.any()), holes


def _border_fix(name: str, outer: bool, holes: int) -> str:
    if outer or not holes:
        fix = f"Select the lace ({name}) and press Shift+B, 2.5 mm or wider."
        if holes:
            edge = "the hole's edge" if holes == 1 else "each bare hole's edge"
            fix += f" Shift+B borders only the outer edge: draw a satin along {edge} too."
        return fix
    edge = f"the bare edge of the hole in {name}" if holes == 1 else f"each bare hole's edge in {name}"
    return f"Draw a satin along {edge}, 2.5 mm or wider (Shift+B borders only the outer edge)."


def is_lace(item: dict) -> bool:
    return item.get("kind") == "fill" and (item.get("params") or {}).get("pattern") == "lace"


def lace_area(item: dict) -> Any:
    """A lace fill's stitched area: its outline, holes and all, grown as far as its lines reach past
    it. Whatever needs to know where a lace's thread lies takes this instead of closing up its
    stitches: that makes a hole of every cell, which takes seconds at hoop size and most of a minute
    on a big one."""
    g = _placed(item).get("geometry") or {}
    parts = dz.fill_parts(g.get("outline") or [], g.get("holes") or [])
    return shapely.union_all(parts).buffer(lace_fill.REACH_MM, quad_segs=2)


def _borders(items: list, sewn: set[int], names: dict[int, str]) -> list[dict[str, Any]]:
    """fsl_border: one for each lace fill whose edge is held less than 90%."""
    lace = [i for i, item in enumerate(items) if i in sewn and is_lace(item)]
    if not lace:
        return []
    segments, reach = _holds(items, sewn)
    bare = [(i, found) for i in lace if (found := _bare_edge(items[i], segments, reach))]
    out = []
    for n, (i, (length, at, outer, holes)) in enumerate(bare[:MAX_BORDER_CHECKS]):
        fix = _border_fix(names.get(i, "the lace"), outer, holes)
        more = len(bare) - MAX_BORDER_CHECKS
        if n == MAX_BORDER_CHECKS - 1 and more > 0:
            fix += f" {more} more lace shape{'s have' if more > 1 else ' has'} bare edges too."
        out.append(_check("fsl_border" if not n else f"fsl_border_{n + 1}",  # the app lists checks by code
                          "warning", f"The lace's edge has no border for about {max(1, round(length)):,} mm.",
                          "Without a border the lattice frays at the edge.", fix, at, i))
    return out


# ---------------------------------------------------------------- single lines


def _single_runs(items: list, sewn: set[int], names: dict[int, str]) -> list[dict[str, Any]]:
    """fsl_single_run: one note for all the single running-stitch lines, naming them."""
    singles = [i for i, item in enumerate(items) if i in sewn and item.get("kind") == "run"
               and ((item.get("params") or {}).get("style") or "single") == "single"]
    if not singles:
        return []
    first = names.get(singles[0], "the line")
    if len(singles) == 1:
        which = f"{first} and"
    elif len(singles) == 2:
        which = f"{first} and {names.get(singles[1], 'the other line')}, and"
    else:
        which = f"{first} and {len(singles) - 1} more single lines, and"
    points = _line_points(_placed(items[singles[0]]).get("geometry") or {})
    cum = cumulative(points)
    x, y = point_at(points, cum, cum[-1] / 2)
    return [_check("fsl_single_run", "info", "A single line of stitching won't hold on its own in lace.",
                   "With no fabric under it, one thread can break or pull loose.",
                   f"Use Triple: select {which} choose Triple under Style.", [round(x, 2), round(y, 2)], singles[0])]
