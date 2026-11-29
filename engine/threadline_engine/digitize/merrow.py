"""The faux-merrow patch edge: a satin sewn to look overlocked (P8-B4).

stitches.py hands a satin with `merrow` here: spacing() says how far apart its pairs are laid, and
satin() sews them:
1. underlay, whatever the satin's underlay setting: a run just inside each edge, then a zigzag
   out and back;
2. the top: each stitch slants, from a point on the outer edge to the one k rungs on along the
   inner edge (k from SLANT and the edge's width). Round a closed ring the count wraps; on an open
   ribbon the first and last slants are cut off square at its ends;
3. last, the bead: a line just inside the outer edge, each of its stitches sewn three times.
The outer edge is the longer one of a closed ring (side A if both are as long), and side A of an
open ribbon. As on any satin, the hand-sewn look moves the top's rungs and Split long stitches
splits its long stitches; the edge pad is at least EDGE_PAD_MIN_MM.

Every number that shapes a stitch is a constant here, so a stitch-out can change it in one place.
Written for LUDD from first principles.
"""

from __future__ import annotations

import math
from typing import Sequence

from .paths import Point, dist, resample, sharp_points
from .rows import hand
from .stitches import (
    MIN_STITCH_MM,
    SATIN_MAX_WIDTH_MM,
    STITCH,
    DigitizeError,
    Rec,
    SatinParams,
    _min_step,
    _split_across,
    _subdivide,
    width_comp,
)

SPACING_MAX_MM = 0.32  # top stitches are never further apart than this
WIDTH_MM = (2.5, 6.0)  # a patch edge looks overlocked at these widths (as they sew)
SLANT = 0.25  # how far on along the inner edge each stitch ends, as a share of the width
EDGE_PAD_MIN_MM = 0.3
UNDER_RUN_INSET_MM = 0.4  # the underlay's runs, this far inside each edge...
UNDER_RUN_STITCH_MM = 2.5
UNDER_ZIG_INSET_MM = 0.5  # ...and its zigzag this far inside them,
UNDER_ZIG_STEP_MM = 2.0  # with a point every 2 mm along
BEAD_INSET_MM = 0.3  # the bead, this far inside the outer edge as sewn
BEAD_STITCH_MM = 2.0
#: The most stitches one patch edge may need (the bead sews its line three times): a 120 mm patch's
#: edge takes about 6,000, so this is metres of edge.
MAX_EDGE_STITCHES = 100_000

NARROW_NOTE = ("This patch edge sews {w} mm wide, too narrow to look overlocked and cover the fabric's edge: make it "
               "wider (2.5 to 6 mm), or untick Patch edge (faux merrow).")
WIDE_NOTE = ("This patch edge sews {w} mm wide, too wide for its slanted stitches to lie flat: make it narrower "
             "(2.5 to 6 mm), or untick Patch edge (faux merrow).")


def spacing(params: SatinParams) -> float:
    """How far apart the patch edge's top stitches are, mm."""
    return min(params.spacing_mm, SPACING_MAX_MM)


def _toward(a: Point, b: Point, f: float) -> Point:
    return (a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f)


def _inset(a: Point, b: Point, amount: float) -> tuple[Point, Point]:
    """Both ends of a rung moved toward each other by `amount` (negative widens), as satins do."""
    w = dist(a, b)
    if w < 1e-9:
        return a, b
    f = min(amount, w * 0.45) / w
    return _toward(a, b, f), _toward(b, a, f)


def _along(line: list[Point], step: float) -> list[Point]:
    return resample(line, step, sharp_points(line))


def _run(points: Sequence[Point], min_mm: float, prev: Sequence | None = None) -> list[Rec]:
    """Points as stitches, leaving out ones closer than `min_mm` to the one before (the distance
    to a millionth of a mm, so that a last digit can't decide)."""
    out: list[Rec] = []
    last = (prev[0], prev[1]) if prev is not None else None
    for p in points:
        if last is not None and round(dist(last, p), 6) < min_mm:
            continue
        out.append((p[0], p[1], STITCH))
        last = (p[0], p[1])
    return out


def _is_ring(pairs: Sequence[tuple[Point, Point]]) -> bool:
    """Whether the first rung is also the last one: a closed ring."""
    return len(pairs) > 2 and dist(pairs[0][0], pairs[-1][0]) < 1e-6 and dist(pairs[0][1], pairs[-1][1]) < 1e-6


def most_stitches(pairs: Sequence[tuple[Point, Point]], params: SatinParams, limit: int | None = None) -> int:
    """No fewer than the stitches satin() makes of these pairs, counted before any is laid out
    (the bead sews its line three times over). With `limit`, an edge over it even without its
    corners' extra stitches is counted without looking for the corners, which is slow on a long,
    crossing edge."""
    widest = max(dist(a, b) for a, b in pairs) + max(EDGE_PAD_MIN_MM, 2 * params.pull_comp_mm)
    pieces = max(1, math.ceil(widest / (0.75 * params.split_mm))) if params.split_mm else 1
    step = spacing(params)
    slants = len(pairs) + math.ceil(SLANT * widest / step) + 1
    sides = [[p[side] for p in pairs] for side in (0, 1)]
    lengths = [sum(map(dist, s, s[1:])) for s in sides]
    zigzag = 2 * (len(pairs) // max(1, round(UNDER_ZIG_STEP_MM / step)) + 3)

    def count(corners: list[int]) -> int:
        runs = sum(math.ceil(n / UNDER_RUN_STITCH_MM) + c + 2 for n, c in zip(lengths, corners))
        bead = 3 * (math.ceil(max(lengths) / BEAD_STITCH_MM) + max(corners) + 2)
        return slants * (pieces + 1) + (runs + zigzag) * pieces + bead

    least = count([0, 0])
    if limit is not None and least > limit:
        return least
    return count([len(sharp_points(s)) for s in sides])


def _slants(outer: list[Point], inner: list[Point], k: int, ring: bool) -> list[tuple[Point, Point]]:
    """The top's stitches: from outer point i to inner point i + k."""
    n = len(outer)
    if ring:
        return [(outer[i], inner[(i + k) % n]) for i in range(n)]
    out = []
    for i in range(1 - k if k else 0, n):
        # Past either end of the ribbon, a slant is cut off at the end's own rung.
        a = outer[i] if i >= 0 else _toward(outer[0], inner[0], -i / k)
        b = inner[i + k] if i + k < n else _toward(outer[n - 1], inner[n - 1], (n - 1 - i) / k)
        if dist(a, b) > 1e-6:
            out.append((a, b))
    return out


def satin(pairs: Sequence[tuple[Point, Point]], params: SatinParams) -> tuple[list[Rec], list[str]]:
    """The patch edge's stitches and warnings, given matching points on its two edges."""
    ring = _is_ring(pairs)
    rungs = list(pairs[:-1]) if ring else list(pairs)
    if len(rungs) < 2:
        raise DigitizeError("This patch edge is too short to sew")
    need = most_stitches(pairs, params, MAX_EDGE_STITCHES)
    if need > MAX_EDGE_STITCHES:
        raise DigitizeError(f"This patch edge would need up to {need:,} stitches, far more than any patch (the most "
                            f"is {MAX_EDGE_STITCHES:,}). Make it shorter, or untick Patch edge (faux merrow).")
    if ring:
        around = [sum(map(dist, side, side[1:] + side[:1])) for side in ([a for a, _ in rungs], [b for _, b in rungs])]
        if round(around[1], 6) > round(around[0], 6):  # the outer edge is the longer one
            rungs = [(b, a) for a, b in rungs]

    widths = [dist(a, b) for a, b in rungs]
    width = sorted(widths)[len(widths) // 2]  # the typical width (a ribbon's own, past its corners)
    warnings: list[str] = []
    if round(width, 3) < WIDTH_MM[0]:
        warnings.append(NARROW_NOTE.format(w=f"{round(width, 2):g}"))
    elif round(width, 3) > WIDTH_MM[1]:
        warnings.append(WIDE_NOTE.format(w=f"{round(width, 2):g}"))

    def padded(a: Point, b: Point) -> tuple[Point, Point]:
        comp = width_comp(params.pull_comp_mm, dist(a, b)) if params.comp_by_width else params.pull_comp_mm
        return _inset(a, b, -max(comp, EDGE_PAD_MIN_MM) / 2)

    step = spacing(params)
    sewn = [padded(a, b) for a, b in rungs]  # the edges as sewn, for the bead
    moved = [padded(a, b) for a, b in hand.satin_pairs(rungs, params.hand_pct)] if params.hand_pct else sewn
    k = round(round(SLANT * width / step, 6))
    slants = _slants([a for a, _ in moved], [b for _, b in moved], k, ring)
    top: list[Point] = []
    for j, (a, b) in enumerate(slants):
        p, q = (a, b) if j % 2 == 0 else (b, a)
        top += [p, *_split_across(p, q, params.split_mm, j), q]
    if params.split_mm:
        top = _subdivide(top, params.split_mm)
    longest = max(dist(a, b) for a, b in slants)
    if longest > SATIN_MAX_WIDTH_MM and not params.split_mm:
        warnings.append(f"Parts of this satin are {longest:.1f} mm wide. Stitches over {SATIN_MAX_WIDTH_MM:.0f} mm "
                        "lie loose and can snag: tick Split long stitches, or make it narrower.")

    loop = [*rungs, rungs[0]] if ring else rungs
    run = [_inset(a, b, UNDER_RUN_INSET_MM) for a, b in loop]
    under = (_along([a for a, _ in run], UNDER_RUN_STITCH_MM)
             + _along([b for _, b in run][::-1], UNDER_RUN_STITCH_MM))
    every = max(1, round(round(UNDER_ZIG_STEP_MM / step, 6)))
    zig = [_inset(a, b, UNDER_ZIG_INSET_MM) for a, b in loop[::every]]
    if (len(loop) - 1) % every:
        zig.append(_inset(*loop[-1], UNDER_ZIG_INSET_MM))
    # Out, side to side; back, each time on the other side, so the two passes cross.
    under += [ab[i % 2] for i, ab in enumerate(zig)]
    under += [ab[1 - i % 2] for i, ab in reversed(list(enumerate(zig)))]
    if params.split_mm:
        under = _subdivide([*under, top[0]], params.split_mm)[:-1]

    line = [_inset(a, b, BEAD_INSET_MM)[0] for a, b in sewn]
    line = [*line, line[0]] if ring else line[::-1]  # round the ring, or back from where the top ended
    along = _along(line, BEAD_STITCH_MM)
    bead = [along[0]]
    for a, b in zip(along, along[1:]):
        bead += [b, a, b]  # each stitch three times: on, back, on again

    recs = _run(under, MIN_STITCH_MM)
    recs += _run(top, _min_step(step), recs[-1] if recs else None)
    recs += _run(bead, MIN_STITCH_MM, recs[-1] if recs else None)
    return recs, warnings
