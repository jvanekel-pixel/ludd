"""Freestanding lace: a lattice of lines, every one sewn twice, that holds together with no fabric
under it.

The lattice (fills/lattice.py: a grid, diamonds or honeycomb) is laid from the middle of the shape,
in the shape's own frame (motif.own_frame, so a moved or copied shape sews the same stitches), and
cut to the shape grown 0.3 mm, so every line reaches just past the edge for a border to catch. Each
part of the lattice that hangs together is sewn as a double run, out along every stretch and back,
with a needle point at every crossing, so the threads lock each other.

Thread across an open cell is a flaw in lace, and a jump is a break. So parts apart (across a thin
neck, or round a hole) are joined by the shortest routes along the lattice's lines and the shape's
edges (lattice.route_search): where a route leaves a part, the needle goes out along it, sews the
part at its end, and comes back along it in the same holes. So the fill sews as one path, and only
where no line or edge leads on does it jump, which a note says. The edge run underlay goes from one
edge to the next the same way, along lines the lattice then covers.

Every route stays on the lines and edges: where one bends along a curved edge, needle points keep
the thread within 0.1 mm of it, and every crossing it passes gets a needle point too.

Written from first principles for LUDD. Coordinates are mm. Imports from `..stitches` stay inside
the function bodies: stitches imports this package.
"""

from __future__ import annotations

import math
from bisect import bisect_right
from typing import Sequence

import numpy as np
import shapely

from ..paths import Point, cumulative, dist, point_at, resample
from . import FillPattern, Param, register, spiral
from .lattice import SHORTEST_PIECE_MM, _cells, _graph, double_run_paths, route_search, tile_segments
from .motif import GRAZE_MM, clip, edge_rings, edges, grown, kept_points, own_frame, place

LATTICES = ("grid", "diamonds", "honeycomb")  # (stitches.FillParams checks the choice)
CELL_SIZE = Param(3.0, 1.5, 8.0, "Cell size")  # mm (honeycomb: across the flats)
REACH_MM = 0.3  # lines are cut to the shape grown this much, so every end reaches just past the edge
LONGEST_MM = 2.5  # the shape's stitch length, at most this
SMALL_CELL_MM = 2.0  # smaller cells warn
CELLS_NEEDED = 2  # a shape holding fewer whole cells than this is refused
ROUTE_KEEP_MM = 0.1  # needle points keep a join's thread this close to the lines and edges it follows
BEND_PART_POINTS = 1000  # where a stretch bends is worked out this many of its points at a time
ON_LINE_MM = 0.002  # a point this near a line is on it
EDGE_PIECE_MM = 3.0  # edges are given to the route search in pieces at most this long
WARN_STITCHES = 60_000  # a bigger lace says it is a very long sew-out
# Limits, each checked by a count before the work it guards. The slowest designs they let through,
# far bigger than any hoop, fill in 10 to 20 s on a 2026 desktop PC (longer when it is busy), so
# they stay within the app's 60 s wait on a slower one.
MAX_OUTLINE_POINTS = 20_000  # points along the shape's edges (curves: one about every 0.25 mm, some 5 m)
MAX_LATTICE_LINES = 150_000  # lines from crossing to crossing over the shape's box, before any are laid
MAX_SEPARATE_PARTS = 2_000  # parts of the lattice apart, and edges to run, before any route is searched
MAX_LACE_STITCHES = 150_000  # estimated; lace takes much longer to lay out than other fills' 400,000


def _stitch(params) -> float:
    return min(max(params.stitch_mm, 1.0), LONGEST_MM)


def _key(p: Point) -> tuple[float, float]:
    return round(p[0], 6), round(p[1], 6)


# ---------------------------------------------------------------- limits, worked out before the work


def line_count(kind: str, cell: float, width: float, height: float) -> int:
    """How many lines from crossing to crossing tile_segments lays over a box this big."""
    if kind == "grid":
        across, down = len(_cells(width, cell)), len(_cells(height, cell))
        return down * (across - 1) + across * (down - 1)
    if kind == "diamonds":
        reach = len(_cells(math.hypot(width, height), cell))
        return 2 * reach * (reach - 1)
    across, down = len(_cells(width, cell)), len(_cells(height, 1.5 * cell / math.sqrt(3)))
    return 3 * across * down


def estimate(poly, params) -> float:
    """About how many stitches a piece takes: every stretch in whole stitches, sewn twice, a little
    more where the lattice meets the edge, and the edge run."""
    cell, stitch = params.value("lace_mm"), _stitch(params)
    stretch = cell / math.sqrt(3) if params.lace_lattice == "honeycomb" else cell  # crossing to crossing
    per_mm2 = 2 * (2 / cell) / stretch * max(1, math.ceil(round(stretch / stitch, 6)))
    return poly.area * per_mm2 + 2 * poly.length / cell + poly.length / LONGEST_MM


def _refuse_too_big(shapes: Sequence, params) -> None:
    """Refused before anything is laid out: edges too detailed to follow, a lattice far bigger than
    any design (a long sliver has a small area but a lattice over its whole box), or too many
    stitches."""
    from ..stitches import DigitizeError

    points = sum(len(ring.coords) for shape in shapes for ring in [shape.exterior, *shape.interiors])
    if points > MAX_OUTLINE_POINTS:  # (curves are followed about every 0.25 mm)
        raise DigitizeError(f"This shape's edges are too detailed for lace ({points:,} points along them). "
                            "Make the shape simpler or smaller.")
    bounds = np.array([shape.bounds for shape in shapes])
    width = float(bounds[:, 2].max() - bounds[:, 0].min())
    height = float(bounds[:, 3].max() - bounds[:, 1].min())
    lines = line_count(params.lace_lattice, params.value("lace_mm"), round(width, 6), round(height, 6))
    if lines > MAX_LATTICE_LINES:
        raise DigitizeError(f"This lace would need a lattice of about {lines:,} lines, far more than any design. "
                            "Make it smaller, or use bigger cells.")
    about = sum(estimate(shape, params) for shape in shapes)
    if about > MAX_LACE_STITCHES:
        raise DigitizeError(f"This lace would need about {about:,.0f} stitches, far more than any design. "
                            "Make it smaller, or use bigger cells.")


# ---------------------------------------------------------------- the lattice


def _entering(segments: list, inner) -> list[bool]:
    """Which of the lattice's lines reach into the shape (`inner`: the shape grown a hair, prepared):
    a line only in the 0.3 mm round it (past a corner, say) would be a loose end of its own."""
    if not segments:
        return []
    return shapely.intersects(inner, shapely.linestrings(np.asarray(segments, dtype=float))).tolist()


def _cut(segments: list, area) -> list:
    """The parts of the lattice's lines in `area` (prepared), in their order, as clip_segments cuts
    them but with the short parts too. Each line is cut against only the sides near it (motif.clip
    passes over the rest anyway): clip_segments looks at every side for every line, which with a
    very detailed shape, or one in hundreds of pieces, takes minutes."""
    if not segments:
        return []
    lines = np.asarray(segments, dtype=float)
    geoms = shapely.linestrings(lines)
    whole = shapely.covers(area, geoms)
    partly = np.flatnonzero(shapely.intersects(area, geoms) & ~whole)
    a, b = edges(area)
    low, high = np.minimum(a, b), np.maximum(a, b)
    sides = shapely.STRtree(shapely.box(low[:, 0], low[:, 1], high[:, 0], high[:, 1]))
    near_low, near_high = lines[partly].min(axis=1) - 1e-6, lines[partly].max(axis=1) + 1e-6
    which, side = sides.query(shapely.box(near_low[:, 0], near_low[:, 1], near_high[:, 0], near_high[:, 1]))
    order = np.lexsort((side, which))
    which, side = which[order], side[order]
    starts = np.searchsorted(which, np.arange(len(partly) + 1))
    cut_up = {int(k): side[starts[n] : starts[n + 1]] for n, k in enumerate(partly)}
    out = []
    for k, (p, q) in enumerate(segments):
        if whole[k]:
            out.append((p, q))
        elif k in cut_up:
            near = cut_up[k]
            out += [(piece[0], piece[-1]) for piece in clip([p, q], area, (a[near], b[near]))]
    return out


def _cell_corners(kind: str, cell: float, bounds: Sequence[float]) -> np.ndarray:
    """Every cell of the lattice over the box (cells, corners, x and y), laid as tile_segments lays
    its lines."""
    minx, miny, maxx, maxy = bounds
    middle = np.array([(minx + maxx) / 2, (miny + maxy) / 2])
    if kind == "honeycomb":
        side = cell / math.sqrt(3)
        across, down = _cells(maxx - minx, cell), _cells(maxy - miny, 1.5 * side)
        i, j = np.meshgrid(np.array(across), np.array(down))
        centers = np.stack([(2 * i + j % 2).ravel(), (3 * j).ravel()], axis=1)  # half cells and half sides
        ring = np.array([(0, -2), (1, -1), (1, 1), (0, 2), (-1, 1), (-1, -1)])
        return (centers[:, None, :] + ring[None, :, :]) * np.array([cell / 2, side / 2]) + middle
    span = _cells(maxx - minx, cell), _cells(maxy - miny, cell)
    if kind == "diamonds":
        span = (_cells(math.hypot(maxx - minx, maxy - miny), cell),) * 2
    i, j = np.meshgrid(np.array(span[0][:-1]), np.array(span[1][:-1]))
    square = np.array([(0, 0), (1, 0), (1, 1), (0, 1)])
    units = np.stack([i.ravel(), j.ravel()], axis=1)[:, None, :] + square[None, :, :]
    if kind == "grid":
        return units * cell + middle
    half = cell / math.sqrt(2)
    return np.stack([units[..., 0] + units[..., 1], units[..., 0] - units[..., 1]], axis=-1) * half + middle


def _whole_cells(kind: str, cell: float, bounds: Sequence[float], area) -> int:
    """How many whole cells of the lattice lie in `area` (the shape as its lines are cut)."""
    corners = _cell_corners(kind, cell, bounds)
    centers = corners.mean(axis=1)
    near = corners[shapely.contains_xy(area, centers[:, 0], centers[:, 1])]
    if not len(near):
        return 0
    drawn_in = near.mean(axis=1, keepdims=True)
    drawn_in = drawn_in + (near - drawn_in) * (1 - 1e-6)  # (a cell with a side on the edge counts)
    return int(np.count_nonzero(shapely.covers(area, shapely.polygons(drawn_in))))


def _unreached(pieces: list, lines: list) -> int:
    """How many of the shape's pieces no lace line reaches (within the 0.3 mm the lines are cut to)."""
    if not lines or len(pieces) < 2:
        return 0
    tree = shapely.STRtree(shapely.linestrings(np.asarray(lines, dtype=float)))
    return sum(1 for piece in pieces if not len(tree.query(piece.buffer(REACH_MM), predicate="intersects")))


def _components(segments: list) -> list[tuple[list[Point], list]]:
    """The parts of the lattice that hang together, each as its places (where its lines cross, meet
    and end) and its stretches from place to place, in a fixed order (upper first, then left)."""
    at, keys, links = _graph(segments)
    order = sorted(links, key=lambda k: (keys[k], k))
    seen: set[int] = set()
    out = []
    for start in order:
        if start in seen:
            continue
        seen.add(start)
        nodes, to_see = [], [start]
        while to_see:
            u = to_see.pop()
            nodes.append(u)
            for v in links[u]:
                if v not in seen:
                    seen.add(v)
                    to_see.append(v)
        nodes.sort(key=lambda k: (keys[k], k))
        stretches = [(at[u], at[v]) for u in nodes for v in links[u] if (keys[u], u) < (keys[v], v)]
        out.append(([at[u] for u in nodes], stretches))
    return out


# ---------------------------------------------------------------- the shape's edges


def _parts_of(shape) -> list:
    """The pieces of a shape in a fixed order (biggest first, then by place)."""
    pieces = [shape] if shape.geom_type == "Polygon" else list(shape.geoms)
    return sorted(pieces, key=lambda g: (-round(g.area, 3), round(g.bounds[0], 3), round(g.bounds[1], 3)))


def _edge_segments(shape) -> list:
    """The shape's edges, which joins may follow, in pieces at most EDGE_PIECE_MM long: the route
    graph pairs lines by their boxes, and a long slanting edge's box would take in half the lattice."""
    out = []
    for part in _parts_of(shape):
        for ring in edge_rings(part):
            points = [(float(x), float(y)) for x, y in ring.coords]
            for a, b in zip(points, points[1:]):
                n = math.ceil(round(dist(a, b) / EDGE_PIECE_MM, 6))
                cuts = [a, *((a[0] + (b[0] - a[0]) * k / n, a[1] + (b[1] - a[1]) * k / n) for k in range(1, n)), b]
                out += [(p, q) for p, q in zip(cuts, cuts[1:]) if p != q]
    return out


def _run_rings(shape) -> list[list[Point]]:
    """The edge run's rings (every edge 0.5 mm in, as any fill's edge run), each closed, going the
    same way round from its top left point, in a fixed order, so every computer sews them alike."""
    from ..stitches import _edge_rings

    rings = []
    for ring in _edge_rings(shape):
        points = [(round(float(x), 6), round(float(y), 6)) for x, y in ring]
        points = [p for i, p in enumerate(points) if p != points[i - 1]]
        if len(points) < 3:
            continue
        if sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(points, points[1:] + points[:1])) < 0:
            points.reverse()
        k = min(range(len(points)), key=lambda i: (round(points[i][1], 3), round(points[i][0], 3), i))
        points = points[k:] + points[:k]
        rings.append([*points, points[0]])
    return sorted(rings, key=lambda r: (round(min(p[1] for p in r), 3), round(min(p[0] for p in r), 3),
                                        -round(cumulative(r)[-1], 3)))


def _ring_crossings(ring: list[Point], lines: np.ndarray, tree: shapely.STRtree) -> list[tuple]:
    """Where the lattice's lines (an array of their two ends, with their tree) cross a ring of the
    edge run, in order round it: (how far round, the place on the line, which line, how far along it
    from 0 to 1). Plain arithmetic, so every computer finds the same places."""
    a, b = np.asarray(ring[:-1], dtype=float), np.asarray(ring[1:], dtype=float)
    cum = cumulative(ring)
    # (Only pairs that really come this near: a long slanting side's box takes in much of the lattice.)
    ei, li = tree.query(shapely.linestrings(np.stack([a, b], axis=1)), predicate="dwithin", distance=1e-5)
    if not len(ei):
        return []
    c, d = lines[li, 0], lines[li, 1]
    p, r, s = a[ei], b[ei] - a[ei], d - c
    q = c - p
    denom = r[:, 0] * s[:, 1] - r[:, 1] * s[:, 0]
    with np.errstate(divide="ignore", invalid="ignore"):
        t = (q[:, 0] * s[:, 1] - q[:, 1] * s[:, 0]) / denom
        u = (q[:, 0] * r[:, 1] - q[:, 1] * r[:, 0]) / denom
        step, along = np.hypot(r[:, 0], r[:, 1]), np.hypot(s[:, 0], s[:, 1])
        meet = (np.abs(denom) > 1e-9) & (t * step >= -1e-6) & ((1 - t) * step >= -1e-6) \
            & (u * along >= -1e-6) & ((1 - u) * along >= -1e-6)
    found = []
    for k in np.flatnonzero(meet):
        uk = min(1.0, max(0.0, float(u[k])))
        point = (float(c[k, 0] + uk * s[k, 0]), float(c[k, 1] + uk * s[k, 1]))
        arc = cum[ei[k]] + min(1.0, max(0.0, float(t[k]))) * float(step[k])
        found.append((arc % cum[-1], point, int(li[k]), uk))
    found.sort(key=lambda f: (round(f[0], 6), f[2]))
    kept: list[tuple] = []
    for f in found:  # a line through a corner of the ring is found on both its sides: once is enough
        if kept and dist(f[1], kept[-1][1]) <= ON_LINE_MM:
            continue
        kept.append(f)
    if len(kept) > 1 and dist(kept[0][1], kept[-1][1]) <= ON_LINE_MM:
        kept.pop()
    return kept


def _split(lines: list, cuts: dict) -> list:
    """The lines cut at the places given for each (how far along it, the place)."""
    out = []
    for k, (a, b) in enumerate(lines):
        along = [a, *(p for _, p in sorted(cuts.get(k, ()))), b]
        out += [(p, q) for p, q in zip(along, along[1:]) if p != q]
    return out


# ---------------------------------------------------------------- joining


class _Marks:
    """What the places along a route are, to know where it needs needle points: 2 a crossing of the
    lattice, 1 a place on one of its lines, 0 a bend of an edge."""

    def __init__(self, lines: list, spare: list, parts: list):
        crossings = []
        for places, stretches in parts:
            degree: dict = {}
            for a, b in stretches:
                degree[a] = degree.get(a, 0) + 1
                degree[b] = degree.get(b, 0) + 1
            crossings += [p for p in places if degree.get(p, 0) >= 3]
        self.crossings = shapely.STRtree(shapely.points(np.asarray(crossings, dtype=float).reshape(-1, 2)))
        self.lines = shapely.STRtree(shapely.linestrings(np.asarray([*lines, *spare], dtype=float)))

    def __call__(self, way: list[Point]) -> list[int]:
        points = shapely.points(np.asarray(way, dtype=float))
        ranks = np.zeros(len(way), dtype=int)
        for tree, rank in ((self.lines, 1), (self.crossings, 2)):
            near, _ = tree.query(points, predicate="dwithin", distance=ON_LINE_MM)
            ranks[near] = rank
        return ranks.tolist()


def _bends(points: list[Point]) -> list[int]:
    """Which points a stretch needs to keep within ROUTE_KEEP_MM of itself (motif.kept_points, a
    part at a time so a long wiggly edge stays quick)."""
    keep: set[int] = set()
    for first in range(0, max(len(points) - 1, 1), BEND_PART_POINTS):
        keep.update(first + k for k in kept_points(points[first : first + BEND_PART_POINTS + 1], ROUTE_KEEP_MM))
    return sorted(keep)


def _needles(way: list[Point], marks: _Marks, longest: float) -> list[Point]:
    """Needle points along a route: where it crosses or meets a lattice line (the crossings first)
    and wherever it bends, none under 0.3 mm, and no stitch longer than `longest`."""
    from ..stitches import MIN_STITCH_MM, _subdivide

    if len(way) < 2:
        return list(way)
    ranks = marks(way)
    ranks[0] = ranks[-1] = 3
    wanted = [(way[0], 3)]
    last = 0
    for k in range(1, len(way)):
        if ranks[k]:
            leg = way[last : k + 1]  # between needle points, only the bends needed to keep to it
            wanted += [(leg[m], 0) for m in _bends(leg)[1:-1]]
            wanted.append((way[k], ranks[k]))
            last = k
    out = [wanted[0]]
    for p, rank in wanted[1:]:
        # Closer than a stitch: the more telling of the two places stays (the start always does).
        while len(out) > 1 and rank > out[-1][1] and round(dist(out[-1][0], p), 6) < MIN_STITCH_MM:
            out.pop()
        if round(dist(out[-1][0], p), 6) >= MIN_STITCH_MM:
            out.append((p, rank))
    if out[-1][0] != way[-1]:  # always end exactly there
        if len(out) > 1 and round(dist(out[-1][0], way[-1]), 6) < MIN_STITCH_MM:
            out.pop()
        out.append((way[-1], 3))
    return _subdivide([p for p, _ in out], longest)


def _sewable(points: list[Point], longest: float) -> list[Point]:
    """The needle points with any closer than a stitch to the one before left out (where a join
    meets a walk, the same hole comes twice). Where leaving one out (the end of a very short join,
    say) makes the next stitch longer than `longest`, that stitch is split. In the shape's own frame
    and rounded: lines end exactly 0.3 mm past the edge, and where the shape is placed must not decide
    whether a stitch that long is sewn."""
    from ..stitches import MIN_STITCH_MM, _subdivide

    out = points[:1]
    for before, p in zip(points, points[1:]):
        if round(dist(out[-1], p), 6) >= MIN_STITCH_MM:
            moved = round(dist(out[-1], before), 6) > 0  # a hole other than the one just before p
            out += _subdivide([out[-1], p], longest)[1:] if moved else [p]
    return out


def _links(routes: list, groups: list, needles) -> dict[int, list]:
    """Each group's joins, both ways, as (its place, the group joined, the needle points to it from
    here, its place there). The way back goes through the same holes."""
    out: dict[int, list] = {}
    for a, i, b, j, way in routes:
        sewn = needles(way)
        out.setdefault(a, []).append((groups[a][i], b, sewn, groups[b][j]))
        out.setdefault(b, []).append((groups[b][j], a, sewn[::-1], groups[a][i]))
    return out


def _tree_path(root: int, entry: Point, walk, links: dict, done: set) -> list[Point]:
    """A tree of joined groups as one path from `entry`: each group walked (walk(group, entry,
    places) gives its needle points from there and where each place comes), and where a join leaves
    it, out along the join, the group at its end (and all beyond it) walked, and back. Without
    recursion, however long a chain of groups is."""
    done.add(root)

    def frame(group: int, start: Point):
        children = [link for link in links.get(group, ()) if link[1] not in done]
        done.update(link[1] for link in children)
        points, where = walk(group, start, [link[0] for link in children])
        leaving: dict[int, list] = {}
        for link in children:
            leaving.setdefault(where[_key(link[0])], []).append(link)
        for i, p in enumerate(points):
            yield [p]
            for _, child, way, there in leaving.get(i, ()):
                yield way[1:]
                yield (child, there)  # walked here
                yield way[::-1][1:]

    out: list[Point] = []
    stack = [frame(root, entry)]
    while stack:
        step = next(stack[-1], None)
        if step is None:
            stack.pop()
        elif isinstance(step, tuple):
            stack.append(frame(*step))
        else:
            out += step
    return out


class _Waiting:
    """The groups not yet sewn, and the nearest of their places to a point (all measured at once,
    so even thousands of groups apart are quick)."""

    def __init__(self, groups: list):
        self.groups = [(g, p) for g, places in enumerate(groups) for p in places]
        self.at = np.array([p for _, p in self.groups], dtype=float).reshape(-1, 2)
        self.group = np.array([g for g, _ in self.groups])
        self.upper, self.left = np.round(self.at[:, 1], 6), np.round(self.at[:, 0], 6)
        self.open = np.ones(len(self.groups), dtype=bool)

    def __bool__(self) -> bool:
        return bool(self.open.any())

    def nearest(self, here: Point) -> tuple[int, Point]:
        """The waiting group with the place nearest `here` (to a millionth of a mm; of equally near
        ones, the upper, then the left, then the first group), and that place."""
        away = np.round(np.hypot(self.at[:, 0] - here[0], self.at[:, 1] - here[1]), 6)
        away[~self.open] = np.inf
        near = np.flatnonzero(away == away.min())
        return self.groups[int(near[np.lexsort((self.group[near], self.left[near], self.upper[near]))[0]])]

    def sewn(self, groups: set) -> None:
        self.open &= ~np.isin(self.group, list(groups))


def _ring_walk(ring: list[Point], crossings: list, start: Point, places: list) -> tuple[list[Point], dict]:
    """A ring of the edge run all the way round from `start` and back to it, with a needle point at
    each of `places` (where its joins leave it), and where in the walk each comes."""
    from ..stitches import TRAVEL_STITCH_MM

    cum = cumulative(ring)
    total = cum[-1]
    twice = [*ring, *ring[1:]]  # so a stretch can run on past the ring's start
    twice_cum = [*cum, *(total + c for c in cum[1:])]
    arcs = {_key(p): arc for arc, p, _, _ in crossings}
    begin = arcs[_key(start)]
    stops = sorted((round((arcs[_key(p)] - begin) % total, 6), p) for p in places)
    stops = [(d, p) for d, p in stops if d > 1e-6]
    points = [start]
    where = {_key(start): 0}
    done = 0.0
    for d, p in [*stops, (total, start)]:
        s0, s1 = begin + done, begin + d
        i = bisect_right(twice_cum, s0 + 1e-9)
        part = [point_at(twice, twice_cum, s0)]
        while i < len(twice_cum) and twice_cum[i] < s1 - 1e-9:
            part.append(twice[i])
            i += 1
        part.append(point_at(twice, twice_cum, s1))
        sewn = resample(part, TRAVEL_STITCH_MM, _bends(part))[1:] or [p]
        sewn[-1] = p
        points += sewn
        where.setdefault(_key(p), len(points) - 1)
        done = d
    return points, where


def _lattice_walk(stretches: list, stitch: float, start: Point) -> tuple[list[Point], dict]:
    """A part of the lattice sewn as a double run from its place `start` back to it, and where in it
    each place first comes."""
    points = double_run_paths(stretches, stitch, start)[0]
    where: dict = {}
    for i, p in enumerate(points):
        where.setdefault(_key(p), i)
    return points, where


class _Lace:
    """A fill's lattice in its own frame, the lines and edges its joins may follow, and its edge run.
    A fill in several pieces gets one lattice, so pieces that touch are joined along it."""

    def __init__(self, shapes: list, params, underlay: bool):
        whole = shapely.union_all(shapes) if len(shapes) > 1 else shapes[0]
        self.shape, self.origin = own_frame(whole)
        kind, cell = params.lace_lattice, params.value("lace_mm")
        area = grown(self.shape.buffer(REACH_MM - GRAZE_MM))  # REACH_MM in all: grown() adds GRAZE_MM
        pieces = _cut(tile_segments(kind, cell, self.shape.bounds), area)
        lengths = [round(dist(p, q), 6) for p, q in pieces]
        cut = [s for s, n in zip(pieces, lengths) if n >= SHORTEST_PIECE_MM]  # clip_segments' pieces
        short = [s for s, n in zip(pieces, lengths) if ON_LINE_MM < n < SHORTEST_PIECE_MM]
        inner = self.shape.buffer(ON_LINE_MM)
        shapely.prepare(inner)  # one test for each of many lines
        enters = _entering(cut, inner)
        self.lines = [s for s, inside in zip(cut, enters) if inside]  # sewn, each twice
        self.spare = [*(s for s, inside in zip(cut, enters) if not inside), *short]  # for joins only
        self.cells = _whole_cells(kind, cell, self.shape.bounds, area)
        self.bare = _unreached(_parts_of(self.shape), self.lines)
        self.parts = _components(self.lines)
        self.rings: list = []
        self.crossings: list = []
        if underlay and self.lines:
            ends = np.asarray(self.lines, dtype=float)
            tree = shapely.STRtree(shapely.linestrings(ends))
            for ring in _run_rings(self.shape):
                found = _ring_crossings(ring, ends, tree)
                if found:  # a ring no line crosses would hang loose, so it isn't run
                    self.rings.append(ring)
                    self.crossings.append(found)

    def paths(self, stitch: float, start: Point | None) -> list[list[Point]]:
        """The needle points in sewing order, where the shape is (mm), as paths each sewn without a
        jump: the edge run first, then the lattice."""
        here = (start[0] - self.origin[0], start[1] - self.origin[1]) if start is not None else spiral.FAR
        cuts: dict[int, list] = {}
        for found in self.crossings:
            for _, point, k, u in found:
                cuts.setdefault(k, []).append((u, point))
        search = route_search([*_split(self.lines, cuts), *self.spare, *_edge_segments(self.shape)])
        marks = _Marks(self.lines, self.spare, self.parts)

        def needles(way):
            return _needles(way, marks, stitch)

        paths = self._edge_run(search, needles, here)
        self._lattice(search, needles, paths, here, stitch)
        return [place(_sewable(p, stitch), self.origin) for p in paths]

    def _edge_run(self, search, needles, here: Point) -> list[list[Point]]:
        if not self.rings:
            return []
        groups = [[p for _, p, _, _ in found] for found in self.crossings]
        links = _links(search(groups), groups, needles)

        def walk(ring, start, places):
            return _ring_walk(self.rings[ring], self.crossings[ring], start, places)

        paths: list[list[Point]] = []
        waiting = _Waiting(groups)
        while waiting:
            ring, entry = waiting.nearest(paths[-1][-1] if paths else here)
            done: set[int] = set()
            paths.append(_tree_path(ring, entry, walk, links, done))
            waiting.sewn(done)
        return paths

    def _lattice(self, search, needles, paths: list, here: Point, stitch: float) -> None:
        """Sew the lattice onto the end of `paths`: from the end of the edge run along the lines to
        it, then each tree of joined parts (a jump between trees)."""
        groups = [places for places, _ in self.parts]
        if not groups:
            return
        links = _links(search(groups), groups, needles)

        def walk(part, start, places):
            return _lattice_walk(self.parts[part][1], stitch, start)

        first = None
        if paths:
            everywhere = [(g, p) for g, places in enumerate(groups) for p in places]
            lead = search([[paths[-1][-1]], [p for _, p in everywhere]])
            if lead:
                _, _, _, j, way = lead[0]
                first = (*everywhere[j], needles(way))
        waiting = _Waiting(groups)
        while waiting:
            if first is not None:
                part, entry, lead_in = first
                first = None
            else:
                part, entry = waiting.nearest(paths[-1][-1] if paths else here)
                lead_in = None
            done: set[int] = set()
            sewn = _tree_path(part, entry, walk, links, done)
            waiting.sewn(done)
            if lead_in is not None:
                paths[-1] = [*paths[-1], *lead_in[1:], *sewn[1:]]
            else:
                paths.append(sewn)


# ---------------------------------------------------------------- the fill


def _records(paths: list) -> list:
    """The paths as one list of records, with a jump (trimmed when long) from each to the next, locked
    on both sides, as stitches.join_pieces joins a fill's pieces (without going over all that's sewn
    again at every jump)."""
    from ..stitches import STITCH, tie_in, tie_off, travel

    out: list = []
    last: list = []  # the newest path, not locked off yet
    for path in paths:
        recs = [(x, y, STITCH) for x, y in path]
        if last:
            out += tie_off(last) + travel(last[-1][:2], recs[0][:2])
            recs = tie_in(recs)
        last = recs
    return out + last


def _jumps_note(recs) -> list[str]:
    """How many times the fill had to jump, and what that means for the person sewing it."""
    from ..stitches import JUMP

    n = sum(1 for r in recs if r[2] == JUMP)
    if not n:
        return []
    times, threads = ("once", "a thread to snip") if n == 1 else (f"{n} times", f"{n} threads to snip")
    return [f"This lace jumps {times}, where no line or edge leads from one part of the fill to the next. "
            f"On a machine that cuts only at color changes, that's {threads}."]


def _fill(shapes: list, params) -> list[tuple[list, list[str], int]]:
    """The whole fill, underlay and all (FillPattern.parts, so the edge run goes from edge to edge
    along the lines instead of straight across the open cells)."""
    from ..stitches import STITCH, DigitizeError

    cell = params.value("lace_mm")
    _refuse_too_big(shapes, params)
    lace = _Lace(shapes, params, "edge" in params.underlay)
    if lace.cells < CELLS_NEEDED:
        advice = "make the cells smaller" if cell > CELL_SIZE.lo else "make it bigger"
        raise DigitizeError(f"This shape is too small for {cell:g} mm lace cells; {advice}.")
    bits = len(lace.parts) + len(lace.rings)
    if bits > MAX_SEPARATE_PARTS:
        bigger = ", or use bigger cells" if cell < CELL_SIZE.hi else ""
        raise DigitizeError(f"This shape breaks the lace into {bits:,} separate bits, far more than any design. "
                            f"Make it simpler (fewer thin parts and holes){bigger}.")
    recs = _records(lace.paths(_stitch(params), params.start_mm))
    warnings = []
    if cell < SMALL_CELL_MM:
        warnings.append("Cells this small sew stiff, more like a fill than lace.")
    if lace.bare:
        one = lace.bare == 1
        which = ("A piece of this shape is too small for any lace line to reach, so it isn't sewn." if one else
                 f"{lace.bare} pieces of this shape are too small for any lace line to reach, so they aren't sewn.")
        grow = f"make {'that part' if one else 'those parts'} bigger"
        # (With the smallest cells there are none smaller to try.)
        advice = f"Use smaller cells, or {grow}." if cell > CELL_SIZE.lo else f"{grow[0].upper()}{grow[1:]}."
        warnings.append(f"{which} {advice}")
    sewn = sum(1 for r in recs if r[2] == STITCH)
    if sewn > WARN_STITCHES:
        warnings.append(f"This lace takes about {round(sewn, -2):,} stitches: a very long sew-out on a home "
                        "machine. Bigger cells or a smaller shape sew faster.")
    return [(recs, [*warnings, *_jumps_note(recs)], 0)]


register(FillPattern("lace", "open", params={"lace_mm": CELL_SIZE},
                     step_mm2=lambda p: p.value("lace_mm") * min(p.stitch_mm, LONGEST_MM) / 4,
                     tatami_underlay=False, auto_underlay=lambda level: ["edge"], parts=_fill))
