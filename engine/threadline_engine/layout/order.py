"""The order same-thread shapes sew in: the shortest way (optimize_order) or from the center out,
for caps (center_out_order).

Both move pieces: a single item; a branch sewn as one path (its shapes stay together, with the
stitches that join them); or an applique set (layout/appliques.set_runs: its members stay
together, in their order). A piece never moves ahead of an earlier piece it overlaps (that order
decides which is on top), and one holding a shape that sews last (a patch's edge) never moves
ahead of anything that sewed before it."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Callable

import pyembroidery as pe

from .. import quality_fsl
from . import appliques, joins
from .model import M, Block, _thread_key
from .objects import OBJECT_KINDS
from .render import Rendered, render


@dataclass
class _Piece:
    items: list[int]  # item indices, side by side in the layout, in its order
    ends: tuple | None  # its first and last needle point, mm
    recs: list[tuple]  # its stitching (x, y, command); a branch's or set's with its joins
    sew_last: bool
    area: Any = None  # a lace's stitched area (quality_fsl.lace_area)

    @property
    def box(self) -> tuple[float, float, float, float] | None:
        sewn = [(x, y) for x, y, c in self.recs if c == pe.STITCH]
        if not sewn:
            return None
        return min(x for x, _ in sewn), min(y for _, y in sewn), max(x for x, _ in sewn), max(y for _, y in sewn)


def _ids(items: list) -> list:
    return [it.get("id", str(i)) for i, it in enumerate(items)]


def _pieces(r: Rendered, items: list) -> list[_Piece]:
    """The items grouped into the pieces that are reordered, in the layout's order."""
    # Each shape's own stitches (src >= 0): not travel or ties added between shapes.
    own: dict[int, list[tuple[float, float]]] = {}
    for (x, y, k), it, src in zip(r.pattern.stitches, r.item_of, r.src_of):
        if it >= 0 and src >= 0 and k & M == pe.STITCH:
            own.setdefault(it, []).append((x, y))

    # A branch sewn as one path (its shapes, side by side in the list) and an applique set are one
    # piece each: first item -> (last item, where it starts, where it ends).
    place = {str(x): k for k, x in enumerate(_ids(items))}
    together: dict[int, tuple] = {}
    for info in r.branches:
        at = sorted(place[m] for m in info["items"] if m in place)
        if at:
            together[at[0]] = (at[-1], tuple(info["start"]), tuple(info["end"]))
    for run in appliques.set_runs(items):
        together[run[0]] = (run[-1], None, None)

    pieces: list[_Piece] = []
    k = 0
    while k < len(items):
        last, start, end = together.get(k, (k, None, None))
        members = range(k, last + 1)
        if k in together:
            spots = [n for n, it in enumerate(r.item_of) if it in members]
            # With the stitches that join its shapes (and its jumps, so a gap it jumps isn't covered):
            # a shape sewn later over a join stays after it, so the join stays hidden.
            recs = [(x, y, c & M) for (x, y, c), it in zip(r.pattern.stitches[slice(spots[0], spots[-1] + 1)],
                    r.item_of[slice(spots[0], spots[-1] + 1)]) if it < 0 or it in members] if spots else []
            if start is None:
                sewn = [(x / 10, y / 10) for x, y, c in recs if c == pe.STITCH]
                start, end = (sewn[0], sewn[-1]) if sewn else (None, None)
            ends = (start, end) if start is not None else None
        else:
            pts = own.get(k) or []
            ends = ((pts[0][0] / 10, pts[0][1] / 10), (pts[-1][0] / 10, pts[-1][1] / 10)) if pts else None
            recs = [(x, y, pe.STITCH) for x, y in pts]
        area = quality_fsl.lace_area(items[k]) if last == k and quality_fsl.is_lace(items[k]) else None
        pieces.append(_Piece(list(members), ends, recs, any(items[m].get("sew_last") for m in members), area))
        k = last + 1
    return pieces


def _overlaps(pieces: list[_Piece]) -> Callable[[int, int], bool]:
    """Whether two pieces' stitching really overlaps (then their order decides which is on top)."""
    shapes: dict[int, Block] = {}
    boxes = [p.box for p in pieces]

    def overlap(a: int, b: int) -> bool:
        ba, bb = boxes[a], boxes[b]
        if not ba or not bb:
            return True
        if ba[2] < bb[0] or bb[2] < ba[0] or ba[3] < bb[1] or bb[3] < ba[1]:
            return False
        for p in (a, b):
            if p not in shapes:
                shapes[p] = Block({}, [[x, y, c, pieces[p].items[0], 0] for x, y, c in pieces[p].recs],
                                  area=pieces[p].area)
        if not shapes[a].recs or not shapes[b].recs:
            return True
        return joins._blocks_overlap(shapes[a], shapes[b])  # read from joins, so a test can replace it there

    return overlap


def _waits_for(pieces: list[_Piece], run: list[int], overlap: Callable[[int, int], bool]) -> dict[int, set[int]]:
    """For each piece of a run: the pieces before it that have to sew first."""
    return {b: {a for a in run if a < b and (pieces[b].sew_last or overlap(a, b))} for b in run}


def _in_order(run: list[int], waits: dict[int, set[int]], start: list[int],
              choose: Callable[[list[int], list[int]], int]) -> list[int]:
    """The run's pieces, each chosen (by `choose(sequence so far, ready)`) among those whose
    waits are all sewn; `ready` is in the run's own order."""
    seq = list(start)
    todo = [k for k in run if k not in seq]
    while todo:
        done = set(seq)
        nxt = choose(seq, [k for k in todo if waits[k] <= done])
        todo.remove(nxt)
        seq.append(nxt)
    return seq


def optimize_order(layout: dict[str, Any]) -> dict[str, Any]:
    """Sew same-thread shapes in the shortest order: within each run of consecutive drawn shapes
    in one thread, shapes that don't overlap each other are reordered so each starts near where the
    last ended (overlapping ones keep their order: it decides which is on top). A branch sewn as one
    path, and an applique set, move as one piece: their shapes stay together, in their order. A
    shape that sews last never moves ahead.
    Returns {"order": [item ids], "saved_mm": travel saved}."""
    r = render(layout)
    items = layout.get("items") or []
    ids = _ids(items)
    pieces = _pieces(r, items)

    def key(it: dict[str, Any]) -> tuple:
        t = it.get("thread") or {}
        o = (it.get("threads") or [None])[0] or {}
        t = {**t, **o}
        return _thread_key({k: str(v) for k, v in t.items() if v is not None})  # as the file groups them (QA2 P5)

    def drawn(p: int) -> bool:
        return items[pieces[p].items[0]].get("kind") in OBJECT_KINDS

    overlap = _overlaps(pieces)
    order: list[int] = []
    saved = 0.0
    i = 0
    while i < len(pieces):
        j = i + 1
        if drawn(i):
            first = key(items[pieces[i].items[0]])
            while j < len(pieces) and drawn(j) and key(items[pieces[j].items[0]]) == first:
                j += 1
        run = list(range(i, j))
        e = {p: pieces[p].ends for p in run}
        if len(run) > 2 and all(e.values()):
            # A piece may be sewn next once every piece before it in the run that it overlaps is
            # sewn: overlapping pieces keep their order, the others go nearest-first (equally near,
            # to a millionth of a mm: in the order they had).
            def length(seq):
                return sum(math.dist(e[a][1], e[b][0]) for a, b in zip(seq, seq[1:]))

            seq = _in_order(run, _waits_for(pieces, run, overlap), run[:1],
                            lambda s, ready: min(ready, key=lambda k: round(math.dist(e[s[-1]][1], e[k][0]), 6)))
            if length(seq) < length(run) - 1e-6:
                saved += length(run) - length(seq)
                run = seq
        order += [k for p in run for k in pieces[p].items]
        i = j
    return {"order": [ids[k] for k in order], "saved_mm": round(saved, 1)}


def _sewn_threads(r: Rendered) -> dict[int, set]:
    """The threads each item is sewn in, as the file groups them."""
    keys = [_thread_key({"color": t.hex_color(), "brand": t.brand or "", "catalog": t.catalog_number or "",
                         "name": t.description or ""}) for t in r.pattern.threadlist]
    out: dict[int, set] = {}
    color = 0
    for (_, _, c), item in zip(r.pattern.stitches, r.item_of):
        if c & M == pe.COLOR_CHANGE:
            color += 1
        elif c & M == pe.STITCH and item >= 0:
            out.setdefault(item, set()).add(keys[color])
    return out


def center_out_order(layout: dict[str, Any], ids: list | None = None) -> dict[str, Any]:
    """Sew from the center out, for caps. Within each run of pieces side by side that all sew in
    one and the same thread (shapes, lettering and stitch files alike; a piece in several threads
    stays where it is), the piece whose middle is nearest the design's center line sews first,
    keeping overlapping pieces' order (see the top of this file). The measure: how far the middle
    of the piece's stitched bounds is, left or right, from the middle of all the design's
    stitching, in mm to a millionth; equally far, the lower one first (bottom up, as on a cap);
    equally low too, the order they had. Colors keep their order.

    Returns {"order": [item ids], "moved": [the ids whose place changed, in their new order],
    "texts": [the lettering to sew from its middle letter out: the texts among `ids`, or every
    text when there are none]}."""
    r = render(layout)
    items = layout.get("items") or []
    names = _ids(items)
    pieces = _pieces(r, items)
    threads = _sewn_threads(r)
    boxes = [p.box for p in pieces]

    def thread_of(p: int):
        found = set().union(*(threads.get(k, set()) for k in pieces[p].items))
        return found.pop() if boxes[p] and len(found) == 1 else None

    sewn_x = [x for (x, _, c), item in zip(r.pattern.stitches, r.item_of) if item >= 0 and c & M == pe.STITCH]
    middle = (min(sewn_x) + max(sewn_x)) / 2 if sewn_x else 0.0
    # (how far from the center line, then how high: smaller sews first) in mm, to a millionth
    ranks = [(round(abs((b[0] + b[2]) / 2 - middle) / 10, 6), -round((b[1] + b[3]) / 20, 6), p) if b else None
             for p, b in enumerate(boxes)]

    overlap = _overlaps(pieces)
    order: list[int] = []
    i = 0
    while i < len(pieces):
        j = i + 1
        t = thread_of(i)
        if t is not None:
            while j < len(pieces) and thread_of(j) == t:
                j += 1
        run = list(range(i, j))
        if len(run) > 1:
            run = _in_order(run, _waits_for(pieces, run, overlap), [], lambda _, ready: min(ready, key=ranks.__getitem__))
        order += [k for p in run for k in pieces[p].items]
        i = j
    new = [names[k] for k in order]
    chosen = set(map(str, ids or []))
    texts = [names[k] for k, it in enumerate(items) if it.get("kind") == "text"]
    picked = [x for x in texts if str(x) in chosen]
    return {"order": new, "moved": [new[n] for n, k in enumerate(order) if k != n], "texts": picked or texts}
