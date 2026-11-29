"""3D puff satin: a satin sewn over craft foam, to cover it and cut it (P8-A3).

stitches.py hands a satin with `puff` here: spacing() says how far apart its pairs are laid, and
satin() sews them. There is no underlay, whatever the setting or the fabric (underlay flattens the
foam). In order:

1. a run just inside both edges, down one side and back up the other, to hold the foam;
2. a cap at each open end: stitches along the column, from the end edge in, stepping across it. Their
   needle holes along the end edge cut the foam. A closed ring has no open end, so no cap. Between
   the caps the needle goes along the run again, in the same holes;
3. the satin on top, its edge pad half again as wide, never split (a split stitch presses the foam
   down). The hand-sewn look moves the top stitching only, as on any satin.

Start and end dots are ignored (stitches.satin and satin_ribbon): it sews from end to end. A closed
ring starts at its green dot.

Written from first principles for LUDD. Coordinates are mm. The numbers are to be tuned by
stitch-outs.
"""

from __future__ import annotations

import math
from typing import Sequence

from .fills.motif import kept_points
from .paths import Point, cumulative, dist, point_at, resample
from .rows import hand
from .stitches import (MIN_STITCH_MM, SATIN_WIDEN_TO_MM, TRAVEL_STITCH_MM, DigitizeError, Rec, SatinParams,
                       _min_step, _subdivide, _widen, stitch_run, width_comp)

SPACING_FACTOR = 0.5  # the satin's spacing times this...
SPACING_RANGE_MM = (0.15, 0.25)  # ...kept in this range
RUN_INSET_MM = 0.4  # the holding run, this far inside both edges
CAP_DEPTH_MM = 1.5  # a cap's stitches run this far in from the end edge
CAP_STEP_MM = 0.25  # ...at most this far apart across the column
CAP_SIDE_MM = 0.2  # ...and this far in from each side
CAP_NARROWEST_MM = 0.2  # with less room than this across (a pointed tip), there's no end edge to cut
CAP_SHORTEST_MM = 0.1  # a cap's short steps across are all sewn
EDGE_PAD_FACTOR = 1.5  # the top's edge pad, times a satin's
NARROW_MM = 2.5
WIDE_MM = 10.0
RING_CLOSE_MM = 0.3  # a column whose two ends come this near each other is a closed ring
RUN_KEEP_MM = 0.1  # the run follows the edges this closely, round corners too
RUN_PART_POINTS = 1000  # ...worked out this many of the edge's points at a time, so a wiggly one stays quick
MAX_STITCHES = 60_000  # far more than any design (as for motif lines)
NARROW_NOTE = "Where this puff is under 2.5 mm the foam shows at the sides: widen it or turn Puff off."
WIDE_NOTE = "Where this puff is over 10 mm the stitches lie loose over the foam: make it narrower."


def spacing(params: SatinParams) -> float:
    """How far apart a puff satin's top stitches are, mm."""
    return min(max(params.spacing_mm * SPACING_FACTOR, SPACING_RANGE_MM[0]), SPACING_RANGE_MM[1])


def check_size(length_mm: float, rungs: int, params: SatinParams) -> None:
    """Refuse a puff far bigger than any design before it is laid out (puff is twice as dense as
    satin). `length_mm`: how long the column is; `rungs`: how many points it was drawn with, each
    of which takes at least one stitch pair."""
    top = 2 * (length_mm / spacing(params) + rungs)
    run = 4 * (length_mm / TRAVEL_STITCH_MM + rungs)  # down both sides, then along both again between the caps
    if top + run > MAX_STITCHES:
        raise DigitizeError(f"This puff satin would need about {top + run:,.0f} stitches, far more than any design. "
                            "Make it shorter, or turn Puff off.")


def _inset(a: Point, b: Point, amount: float) -> tuple[Point, Point]:
    """Both ends moved toward each other by `amount` (negative: apart), as satin_from_pairs does."""
    width = dist(a, b)
    if width < 1e-9:
        return a, b
    f = min(amount, width * 0.45) / width
    return ((a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f), (b[0] + (a[0] - b[0]) * f, b[1] + (a[1] - b[1]) * f))


def _run(edge: list[Point]) -> list[Point]:
    """Running stitches along one inset edge, keeping to it round curves and corners."""
    keep = []
    for first in range(0, max(len(edge) - 1, 1), RUN_PART_POINTS):
        keep += [first + k for k in kept_points(edge[first : first + RUN_PART_POINTS + 1], RUN_KEEP_MM)]
    return resample(edge, TRAVEL_STITCH_MM, keep)


def _is_ring(pairs: Sequence[tuple[Point, Point]]) -> bool:
    """A closed ring: the column ends where it began (a closed ribbon, or two-sided satin whose
    ends meet)."""
    (a0, b0), (a1, b1) = pairs[0], pairs[-1]
    if round(dist(a0, a1), 6) > RING_CLOSE_MM or round(dist(b0, b1), 6) > RING_CLOSE_MM:
        return False
    middle = [((a[0] + b[0]) / 2, (a[1] + b[1]) / 2) for a, b in pairs]
    return round(cumulative(middle)[-1], 6) > 4 * RING_CLOSE_MM


def _cap(pairs: Sequence[tuple[Point, Point]], a_first: bool) -> list[Point]:
    """The cap at an open end, given the column's pairs from that end: stitches along the column from
    the end edge to CAP_DEPTH_MM in (never past its other end), stepping across it, starting by side
    A or side B."""
    a, b = pairs[0]
    width = dist(a, b)
    room = width - 2 * CAP_SIDE_MM
    if round(room, 6) < CAP_NARROWEST_MM:
        return []
    middle = cumulative([((p[0] + q[0]) / 2, (p[1] + q[1]) / 2) for p, q in pairs])
    depth = min(CAP_DEPTH_MM, middle[-1])
    deep_a = point_at([p for p, _ in pairs], middle, depth)
    deep_b = point_at([q for _, q in pairs], middle, depth)
    count = max(1, math.ceil(round(room / CAP_STEP_MM, 6)))
    across = [(CAP_SIDE_MM + room * k / count) / width for k in range(count + 1)]
    if not a_first:
        across.reverse()
    out: list[Point] = []
    for k, f in enumerate(across):
        edge = (a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f)
        inner = (deep_a[0] + (deep_b[0] - deep_a[0]) * f, deep_a[1] + (deep_b[1] - deep_a[1]) * f)
        out += [edge, inner] if k % 2 == 0 else [inner, edge]
    return out


def satin(pairs: Sequence[tuple[Point, Point]], params: SatinParams) -> tuple[list[Rec], list[str]]:
    """A puff satin's stitches and warnings, given matching points on its two edges."""
    pairs = list(pairs)
    warnings: list[str] = []
    widths = [dist(a, b) for a, b in pairs]
    # (To a millionth: a ribbon drawn 1 mm wide measures a hair under it in places.)
    if params.auto_widen and round(min(widths), 6) < SATIN_WIDEN_TO_MM:
        thin = sum(1 for w in widths if round(w, 6) < SATIN_WIDEN_TO_MM)
        pairs = [_widen(a, b, SATIN_WIDEN_TO_MM) for a, b in pairs]
        warnings.append(f"Widened {thin} stitch{'es' if thin != 1 else ''} to {SATIN_WIDEN_TO_MM:.0f} mm: thinner satin "
                        "piles up in one spot and can break the thread.")
        widths = [dist(a, b) for a, b in pairs]
    # The widths that sew (resized with the shape), to a millionth, so 2.5 mm is not under 2.5 mm.
    if round(min(widths), 6) < NARROW_MM:
        warnings.append(NARROW_NOTE)
    if round(max(widths), 6) > WIDE_MM:
        warnings.append(WIDE_NOTE)

    inside = [_inset(a, b, RUN_INSET_MM) for a, b in pairs]
    side_a, side_b = _run([p for p, _ in inside]), _run([q for _, q in inside])  # each from the start
    out: list[Rec] = []

    def sew(points: list[Point], shortest: float = MIN_STITCH_MM) -> None:
        out.extend(stitch_run(points, shortest, out[-1] if out else None))

    sew(side_a)
    sew(_subdivide([side_a[-1], side_b[-1]], TRAVEL_STITCH_MM))  # across the far end
    sew(side_b[::-1])
    if not _is_ring(pairs):
        sew(_cap(pairs, a_first=False), CAP_SHORTEST_MM)  # at the start, from the side the run ended on
        sew(side_a)  # back along the run, in its holes
        sew(_cap(pairs[::-1], a_first=True), CAP_SHORTEST_MM)  # at the far end
        sew(side_b[::-1])

    top: list[Point] = []
    for i, (a, b) in enumerate(hand.satin_pairs(pairs, params.hand_pct) if params.hand_pct else pairs):
        pad = width_comp(params.pull_comp_mm, dist(a, b)) if params.comp_by_width else params.pull_comp_mm
        a2, b2 = _inset(a, b, -EDGE_PAD_FACTOR * pad / 2)
        top += [a2, b2] if i % 2 == 0 else [b2, a2]
    sew(top, _min_step(spacing(params)))
    return out, warnings
