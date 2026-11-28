"""Applique: a piece of fabric sewn on and edged with satin.

The machine sews, in one thread:
1. a placement line (the outline), then stops: lay the fabric piece over it;
2. a tack-down (a narrow zigzag or a straight line) holding the piece, then stops: trim the fabric
   close to the stitching (or skip this if the piece was pre-cut from the SVG cut file);
3. the cover: a satin border over the raw edge.
A piece with holes gets the same three parts round each hole's edge too (all before each stop), and
the cut file has a cutting line for every hole.

Outline segments left open by hand (open_edges: segment i runs from point i to point i + 1) get none
of the three. A patch's base has no cover (no_cover). Where a later shape covers the edge, the cover
can be left out there (cover_under "skip"); layout/appliques.py works out where (cover_gaps) for
each render.

Each stop is a STOP command; ties go before and after every stop, because single-needle machines
(the PE550D) cut the thread there. Written for LUDD from first principles.
"""

from __future__ import annotations

import math
import secrets
from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from typing import Any, Sequence

import numpy as np
import shapely
from shapely.geometry import Polygon

from .paths import Point, cumulative, flatten, point_at, resample, sharp_points
from .stitches import (
    FOLD_WARNING,
    LONG_STITCH_MM,
    TRAVEL_STITCH_MM,
    DigitizeError,
    Rec,
    SatinParams,
    _crossing_rungs,
    _finite,
    _start_point,
    check_points,
    satin_from_pairs,
    stitch_run,
    tie_in,
    tie_off,
    travel,
    valid_parts,
)
import pyembroidery as pe

STOP = pe.STOP

#: A span of an edge, from and to, in mm along it from its start. Round the closed edge, "to" can
#: run past its length.
Span = tuple[float, float]

COVER_CHOICES = ("keep", "skip")  # the cover where a later shape covers the edge: sewn anyway, or left out
MAX_OPEN_EDGES = 1000  # far more segments than any drawn outline has
ON_EDGE_MM = 1e-6  # a piece of an edge this near an open segment is that segment
#: Each cut end of the cover reaches this far under the covering shape, past where its gap starts...
TUCK_MM = 1.0
#: ...and a gap that would leave less than this out between its two cut ends is sewn through.
MIN_CUT_MM = 1.0

#: Marks the gaps layout/appliques.py works out for a render ("cover_gaps"). A project file can't
#: know it, so gaps saved in one are never used.
_GAPS_BY = secrets.token_hex(8)


def derived_gaps(edges: list[list[Span]]) -> dict[str, Any]:
    """The "cover_gaps" setting for the gaps worked out round each edge, in edges_for()'s order."""
    return {"by": _GAPS_BY, "edges": [[[a, b] for a, b in gaps] for gaps in edges]}


def _gaps(value: Any) -> tuple[tuple[Span, ...], ...]:
    """The gaps in a "cover_gaps" setting, if this run of the engine worked them out."""
    if not (isinstance(value, dict) and value.get("by") == _GAPS_BY):
        return ()
    return tuple(tuple((float(a), float(b)) for a, b in gaps) for gaps in value["edges"])


def _open_edges(value: Any) -> tuple[int, ...]:
    """The numbers of the outline segments left unsewn (0 up), from settings."""
    if value is None:
        return ()
    if not isinstance(value, (list, tuple)) or len(value) > MAX_OPEN_EDGES or not all(
            isinstance(i, int) and not isinstance(i, bool) and i >= 0 for i in value):
        raise DigitizeError(f"Open edges must be a list of up to {MAX_OPEN_EDGES} edge numbers")
    return tuple(sorted(set(value)))


@dataclass
class AppliqueParams:
    cover_width_mm: float = 3.0  # satin border over the cut edge
    cover_spacing_mm: float = 0.4
    tack: str = "zigzag"  # zigzag | run
    tack_width_mm: float = 1.5
    placement: bool = True  # sew the placement line (off for pre-cut pieces placed by eye)
    #: Each edge starts at its point nearest this (mm; Optimize jumps sets it). None: as drawn.
    start_mm: Point | None = None
    cover_under: str = "keep"  # keep | skip (leave the border out where a later shape covers it)
    no_cover: bool = False  # placement and tack-down only (a patch's base)
    open_edges: tuple[int, ...] = ()  # outline segments left unsewn
    #: For cover_under "skip": the gaps round each edge (see derived_gaps).
    cover_gaps: tuple[tuple[Span, ...], ...] = ()

    @classmethod
    def from_dict(cls, d: dict[str, Any] | None) -> "AppliqueParams":
        d = d or {}
        p = cls(
            cover_width_mm=_finite(d, "cover_width_mm", 3.0),
            cover_spacing_mm=_finite(d, "spacing_mm", _finite(d, "cover_spacing_mm", 0.4)),
            tack=str(d.get("tack", "zigzag")),
            tack_width_mm=_finite(d, "tack_width_mm", 1.5),
            placement=bool(d.get("placement", True)),
            start_mm=_start_point(d.get("start_mm")),
            cover_under=str(d.get("cover_under") or "keep"),
            no_cover=bool(d.get("no_cover", False)),
            open_edges=_open_edges(d.get("open_edges")),
            cover_gaps=_gaps(d.get("cover_gaps")),
        )
        if not 1 <= p.cover_width_mm <= 8:
            raise DigitizeError("The applique border must be between 1 and 8 mm wide")
        if p.tack not in ("zigzag", "run"):
            raise DigitizeError(f"Unknown tack-down: {p.tack}")
        if not 0.5 <= p.tack_width_mm <= 4:
            raise DigitizeError("The tack-down zigzag must be between 0.5 and 4 mm wide")
        if not 0.2 <= p.cover_spacing_mm <= 1.5:
            raise DigitizeError("Border spacing must be between 0.2 and 1.5 mm")
        if p.cover_under not in COVER_CHOICES:
            raise DigitizeError(f"Unknown choice for covered edges: {p.cover_under}")
        return p


MIN_PIECE_MM2 = 4.0  # smaller pieces are too small to sew as applique
MIN_HOLE_MM2 = 2.0


def _ccw(coords) -> list[Point]:
    pts = [(float(x), float(y)) for x, y in coords]
    if Polygon(pts).exterior.is_ccw is False:
        pts = pts[::-1]
    return pts


def _pieces(outline: Sequence, holes: Sequence[Sequence] = ()) -> list[Polygon]:
    """The fabric pieces: the outline less its holes, biggest first. An outline that crosses
    itself gives several pieces, and each is sewn (not just the biggest)."""
    try:
        shell, _ = flatten(outline, closed=True)
        hole_rings = [flatten(h, closed=True)[0] for h in holes or [] if len(h) >= 3]
    except (TypeError, ValueError, IndexError):
        raise DigitizeError("This applique has a point that isn't a number") from None
    if len(shell) < 3:
        raise DigitizeError("An applique needs at least three points")
    check_points(shell, "applique")
    for h in hole_rings:
        check_points(h, "hole")  # QA2 S7
    parts = [p for p in valid_parts(shell, hole_rings) if p.area >= MIN_PIECE_MM2]
    if not parts:
        raise DigitizeError("This applique shape is too small to sew")
    return parts


def _marked_edges(outline: Sequence, holes: Sequence[Sequence] = ()) -> list[tuple[list[Point], bool]]:
    """Every edge of every piece as a dense closed line (counter-clockwise), each piece's outline,
    then its holes, and whether it is an outline (True) or a hole."""
    out = []
    for part in _pieces(outline, holes):
        out.append((_ccw(part.exterior.coords), True))
        out += [(_ccw(r.coords), False) for r in part.interiors if Polygon(r).area >= MIN_HOLE_MM2]
    return out


def _edges(outline: Sequence, holes: Sequence[Sequence] = ()) -> list[list[Point]]:
    """Every edge of every piece as a dense closed line (counter-clockwise): each piece's outline,
    then its holes."""
    return [edge for edge, _ in _marked_edges(outline, holes)]


def _sampled(edge: list[Point], step: float) -> list[Point]:
    """An edge sampled at most `step` apart, with its sharp corners kept."""
    return resample(edge, step, sharp_points(edge))


def _sampled_at(line: list[Point], step: float) -> tuple[list[Point], list[float]]:
    """_sampled(line, step) (the same points, as paths.resample makes them), with how far along the
    line each one is, in mm."""
    along = cumulative(line)
    stops = sorted({0, len(line) - 1, *sharp_points(line)})
    pts, at = [line[0]], [0.0]
    for a, b in zip(stops, stops[1:]):
        part = line[a : b + 1]
        cum = cumulative(part)
        total = cum[-1]
        if total == 0:
            continue
        k = max(1, math.ceil(total / step - 1e-9))
        for i in range(1, k + 1):
            pts.append(point_at(part, cum, total * i / k))
            at.append(along[a] + total * i / k)
    return pts, at


def outline_ring(outline: Sequence) -> list[Point]:
    """The applique's (biggest piece's) edge as a closed polyline, counter-clockwise, sampled about every mm."""
    return _sampled(_edges(outline)[0], 1.0)


def rings(outline: Sequence, holes: Sequence[Sequence] = ()) -> list[list[Point]]:
    """The pieces' edges as closed polylines (about every mm): each piece's outline, then each
    of its holes."""
    return [_sampled(e, 1.0) for e in _edges(outline, holes)]


# ---------------------------------------------------------------- spans of an edge


def _merged(spans: Sequence[Span]) -> list[Span]:
    """Spans in order, those that touch or overlap made one."""
    out: list[Span] = []
    for a, b in sorted(spans):
        if out and a <= out[-1][1] + 1e-6:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


def _left_between(taken: Sequence[Span], lo: float, hi: float) -> list[Span]:
    """What's left of lo..hi outside the (merged) spans in `taken`."""
    out, at = [], lo
    for a, b in taken:
        if a > at + 1e-6:
            out.append((at, a))
        at = max(at, b)
    if hi > at + 1e-6:
        out.append((at, hi))
    return out


def _rest_round(spans: Sequence[Span], total: float) -> list[Span] | None:
    """What's left of a closed edge `total` mm long outside `spans`: None when nothing is taken out
    of it (the whole edge), else the stretches, with one that runs through the edge's start first
    (its end then past `total`)."""
    inside: list[Span] = []
    for a, b in spans:
        if b - a >= total - 1e-6:
            return []
        a0 = a % total
        b0 = a0 + (b - a)
        inside += [(a0, b0)] if b0 <= total + 1e-6 else [(a0, total), (0.0, b0 - total)]
    taken = _merged(inside)
    if not taken:
        return None
    left = _left_between(taken, 0.0, total)
    if len(left) > 1 and left[0][0] <= 1e-6 and left[-1][1] >= total - 1e-6:
        left = [(left[-1][0], total + left[0][1]), *left[1:-1]]
    return left


def _stretch(edge: list[Point], along: list[float], a: float, b: float) -> list[Point]:
    """The part of a closed edge from a to b mm along it (b past its length: on past the start)."""
    total = along[-1]
    out = [point_at(edge, along, a)]
    for lap in (0.0, total):
        out += [edge[k] for k in range(len(edge) - 1) if a + 1e-9 < along[k] + lap < b - 1e-9]
    out.append(point_at(edge, along, b - total if b > total + 1e-9 else b))
    return [p for k, p in enumerate(out) if k == 0 or math.dist(p, out[k - 1]) > 1e-9]


def _open_spans(outline: Sequence, open_edges: Sequence[int], edge: list[Point]) -> list[Span]:
    """Where the open segments of `outline` run along `edge` (a piece's outline)."""
    poly, index = flatten(outline, closed=True)
    ends = [*index[1:], len(poly) - 1]
    pieces = [(poly[k], poly[k + 1]) for i in open_edges if i < len(index) for k in range(index[i], ends[i])
              if math.dist(poly[k], poly[k + 1]) > 1e-9]
    if not pieces:
        return []
    tree = shapely.STRtree(shapely.linestrings(np.array(pieces, dtype=float)))
    middles = shapely.points(np.array([((a[0] + b[0]) / 2, (a[1] + b[1]) / 2) for a, b in zip(edge, edge[1:])]))
    on = sorted(set(tree.query(middles, predicate="dwithin", distance=ON_EDGE_MM)[0].tolist()))
    along = cumulative(edge)
    return _merged([(along[k], along[k + 1]) for k in on])


def _cuts(gaps: Sequence[Span], total: float) -> list[Span]:
    """What of an edge's cover to leave out for its gaps: all of it for a gap right round it, else
    each gap less TUCK_MM at each end (the cut ends reach under the covering shape), where that
    still leaves at least MIN_CUT_MM out."""
    if any(b - a >= total - 1e-6 for a, b in gaps):
        return [(0.0, total)]
    return [(a + TUCK_MM, b - TUCK_MM) for a, b in gaps if b - a - 2 * TUCK_MM >= MIN_CUT_MM - 1e-9]


# ---------------------------------------------------------------- the parts


def _offset_rails(ring: list[Point], half: float, closed: bool = True) -> tuple[list[list], list[list]]:
    """Two rails either side of a line (outside, inside), one rung per point. A closed ring's last
    point repeats its first; an open line's ends are cut square."""
    n = len(ring) - 1 if closed else len(ring)
    outer, inner = [], []
    for i in range(len(ring)):
        p = ring[i % n]
        a, b = ring[(i - 1) % n], ring[(i + 1) % n]
        # Edge normals either side of the point; for a counter-clockwise ring, (dy, -dx) points out.
        def normal(u: Point, v: Point) -> Point:
            dx, dy = v[0] - u[0], v[1] - u[1]
            ln = math.hypot(dx, dy) or 1.0
            return dy / ln, -dx / ln

        if not closed and i == 0:
            n1 = n2 = normal(p, ring[1])
        elif not closed and i == n - 1:
            n1 = n2 = normal(ring[n - 2], p)
        else:
            n1, n2 = normal(a, p), normal(p, b)
        mx, my = n1[0] + n2[0], n1[1] + n2[1]
        ml = math.hypot(mx, my)
        if ml < 1e-6:
            mx, my, ml = n2[0], n2[1], 1.0
        mx, my = mx / ml, my / ml
        # Mitre: keep the border its full width through corners (capped for very sharp ones).
        cos_half = max(0.5, mx * n2[0] + my * n2[1])
        d = half / cos_half
        outer.append([p[0] + mx * d, p[1] + my * d, "c"])
        inner.append([p[0] - mx * d, p[1] - my * d, "c"])
    return outer, inner


def _picked(at: Sequence[float], lo: float, hi: float) -> range:
    """The samples (at those places along the edge, in order) of the stretch lo..hi: from the last
    one at or before lo to the first at or after hi."""
    first = max(bisect_right(at, lo + 1e-6) - 1, 0)
    last = min(bisect_left(at, hi - 1e-6), len(at) - 1)
    return range(first, last + 1)


def _border(edge: list[Point], width: float, spacing: float, pull_comp: float, opened: Sequence[Span] = (),
            cuts: Sequence[Span] = ()) -> tuple[list[list[Rec]], list[str]]:
    """A satin border `width` wide centred on the edge, its stitches `spacing` apart along it (as
    asked: one stitch per sample of the edge), long stitches split, in as many runs as it takes.
    It is laid out for the whole edge (or each stretch left between the open segments, their ends
    cut square), and the covered stretches (`cuts`) are left out of it."""
    folded = False

    def laid(line: list[Point], closed: bool) -> tuple[list, list[float] | None]:
        nonlocal folded
        ring, at = _sampled_at(line, spacing) if cuts or opened else (_sampled(line, spacing), None)
        a, b = _offset_rails(ring, width / 2, closed)
        pairs = [((p[0], p[1]), (q[0], q[1])) for p, q in zip(a, b)]
        corners = {i for i in sharp_points(ring)} | {0, len(ring) - 1}
        folded = folded or _crossing_rungs(pairs, corners) >= 3
        return pairs, at

    runs: list[list] = []
    along = cumulative(edge)
    total = along[-1]
    if not opened:
        pairs, at = laid(edge, True)
        left = _rest_round(cuts, total) if cuts else None
        if left is None:
            runs.append(pairs)
        else:
            n = len(pairs) - 1  # the last rung is the first again
            for lo, hi in left:
                if hi <= total + 1e-6:
                    picked = list(_picked(at, lo, hi))
                else:
                    picked = [i for i in _picked(at, lo, total) if i < n] + list(_picked(at, 0.0, hi - total))
                runs.append([pairs[i] for i in picked])
    else:
        for a, b in _rest_round(opened, total) or []:
            pairs, at = laid(_stretch(edge, along, a, b), False)
            at = [a + s for s in at]
            within = _merged([(max(c0 + lap, a), min(c1 + lap, b)) for c0, c1 in cuts for lap in (-total, 0.0, total)
                              if min(c1 + lap, b) - max(c0 + lap, a) > 1e-6])
            if not within:
                runs.append(pairs)
                continue
            for lo, hi in _left_between(within, a, b):
                runs.append([pairs[i] for i in _picked(at, lo, hi)])

    parts: list[list[Rec]] = []
    warnings: list[str] = []
    params = SatinParams(spacing_mm=spacing, pull_comp_mm=pull_comp, underlay=(), split_mm=LONG_STITCH_MM)
    for pairs in runs:
        if len(pairs) < 2:
            continue
        recs, said = satin_from_pairs(pairs, params)
        warnings += [w for w in said if w not in warnings]
        parts.append(recs)
    if folded:
        warnings.append(FOLD_WARNING)
    return parts, warnings


def _line_runs(edge: list[Point], opened: Sequence[Span], step: float) -> list[list[Rec]]:
    """Running stitches along an edge, `step` long at most, less its open stretches."""
    if not opened:
        return [stitch_run(_sampled(edge, step))]
    along = cumulative(edge)
    runs = [stitch_run(_sampled(_stretch(edge, along, a, b), step))
            for a, b in _rest_round(opened, along[-1]) or []]
    return [r for r in runs if len(r) >= 2]


def _started_at(edge: list[Point], at: Point) -> list[Point]:
    """A closed edge re-started at its point nearest `at` (a new point where that is between two).
    Of equally near places the first round the edge wins, to the millionth of a mm."""
    body = edge[:-1] if len(edge) > 1 and edge[0] == edge[-1] else list(edge)
    best: tuple[float, int, Point] | None = None
    for i, (ax, ay) in enumerate(body):
        bx, by = body[(i + 1) % len(body)]
        dx, dy = bx - ax, by - ay
        long2 = dx * dx + dy * dy
        t = 0.0 if long2 == 0 else max(0.0, min(1.0, ((at[0] - ax) * dx + (at[1] - ay) * dy) / long2))
        q = (ax + dx * t, ay + dy * t)
        d = round(math.dist(q, at), 6)
        if best is None or d < best[0]:
            best = (d, i, q)
    _, i, q = best
    rest = [p for p in body[i + 1:] + body[:i + 1] if math.dist(p, q) > 1e-6]
    return [q, *rest, q]


def edges_for(outline: Sequence, params: AppliqueParams,
              holes: Sequence[Sequence] = ()) -> list[tuple[list[Point], bool]]:
    """The edges an applique sews, in sewing order, each started where `params` says, and whether
    it is a piece's outline (True) or a hole. cover_gaps are measured round these."""
    edges = _marked_edges(outline, holes)
    if params.start_mm is not None:
        edges = [(_started_at(e, params.start_mm), whole) for e, whole in edges]
    return edges


def sections(outline: Sequence, params: AppliqueParams,
             holes: Sequence[Sequence] = ()) -> tuple[list[list[Rec]], list[list[Rec]], list[list[Rec]], list[str]]:
    """An applique's three parts, each a list of runs in sewing order, not yet locked or joined:
    (placement, tack-down, cover, warnings). The placement is empty when it's off, and the cover
    when there is none (no_cover)."""
    edges = edges_for(outline, params, holes)
    if params.open_edges and sum(1 for i in params.open_edges if i < len(outline)) >= len(outline):
        raise DigitizeError("Every edge of this applique is left open, so there is nothing to sew. Keep at least "
                            "one edge sewn (Choose open edges).")
    warnings: list[str] = []
    placement: list[list[Rec]] = []
    tacks: list[list[Rec]] = []
    covers: list[list[Rec]] = []
    for n, (edge, whole) in enumerate(edges):
        opened = _open_spans(outline, params.open_edges, edge) if whole and params.open_edges else []
        if params.placement:
            placement += _line_runs(edge, opened, TRAVEL_STITCH_MM)
        if params.tack == "zigzag":
            tacks += _border(edge, params.tack_width_mm, 1.2, 0.0, opened)[0]
        else:
            tacks += _line_runs(edge, opened, 2.0)
        if params.no_cover:
            continue
        gaps = params.cover_gaps[n] if n < len(params.cover_gaps) else ()
        cover, said = _border(edge, params.cover_width_mm, params.cover_spacing_mm, 0.2, opened,
                              _cuts(gaps, cumulative(edge)[-1]) if gaps else ())
        warnings += [w for w in said if w not in warnings]
        covers += cover
    return placement, tacks, covers, warnings


def join_parts(out: list[Rec], parts: list[list[Rec]], stop_after: bool) -> None:
    """Sew one section's runs after `out`, each locked at both ends, moving (never sewing) between
    them; with `stop_after`, the machine stops at the end of the section."""
    for recs in parts:
        recs = tie_off(tie_in(recs))
        if out and out[-1][2] == STOP:  # move (not sew) to where this part starts
            out.append((recs[0][0], recs[0][1], pe.JUMP))
        elif out:  # a long move between edges is trimmed, as in fills (QA2 S3)
            out.extend(travel(out[-1][:2], recs[0][:2]))
        out.extend(recs)
    if stop_after:
        last = out[-1]
        out.append((last[0], last[1], STOP))


def applique(outline: Sequence, params: AppliqueParams, holes: Sequence[Sequence] = ()) -> tuple[list[Rec], list[str]]:
    placement, tacks, covers, warnings = sections(outline, params, holes)
    out: list[Rec] = []
    if params.placement:
        join_parts(out, placement, True)
    join_parts(out, tacks, True)
    join_parts(out, covers, False)  # none for a patch's base: the last stop ends it
    return out, warnings


def cut_path(outline: Sequence) -> list[Point]:
    """The line to cut the fabric piece on: the placement line."""
    return outline_ring(outline)


def cut_rings(outline: Sequence, holes: Sequence[Sequence] = ()) -> list[list[Point]]:
    """Every line to cut the piece on: its outline and each hole."""
    return rings(outline, holes)
