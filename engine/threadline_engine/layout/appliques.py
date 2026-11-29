"""Applique sets and partial cover (P8-B1, P8-B2).

An applique set is appliques with the same `applique_set` id that share their two stops.
set_runs() says which of them sew as one set; the "applique_sets" pass and the commands that
reorder shapes (layout/order.py) both go by it.

Partial cover: an applique set to leave its border out where a later shape covers it
(cover_under "skip") gets the gaps worked out in prepared_items(), which render() calls just
before it makes the items. A later shape is one sewn after it (the order of the items; within a
set the covers sew in that order too). It counts where it really hides what's under it, as "Don't
sew what's hidden under shapes on top" judges that (repair/overlap.py): an applique inside its
outline (its fabric, a patch base's too), a fill in rows at covering density, and a satin. Open
patterns, gradients, rows far apart, lines, lettering and stitch files don't count. The gaps are
where the edge runs at least GAP_INSET_MM inside such a shape; digitize/applique.py leaves the
cover out there, reaching a little way under it at each end.
"""

from __future__ import annotations

import copy
import math
from typing import Any

import numpy as np
import pyembroidery as pe
import shapely

from ..digitize import applique as ap
from ..digitize import stitches as dz
from ..digitize.paths import cumulative, point_at
from . import passes
from .branch import _name, _thread_of
from .model import Block

GAP_INSET_MM = 0.5  # a later shape hides an edge only this far inside its own edge
GAP_SAMPLE_MM = 0.25  # an edge is tried this far apart for what covers it
AREA_KINDS = ("applique", "fill", "satin")  # the later shapes that can cover an edge
#: Looking for what covers a border costs its samples times the shapes near it. An applique with
#: more samples than this (5 m of edge), or one that would take a layout past MAX_GAP_TESTS in all,
#: sews its whole border, and a note says so.
MAX_GAP_SAMPLES = 20_000
MAX_GAP_TESTS = 10_000_000

COVER_NOTE = ("{name}: its edge is too long, or has too many shapes over it, for LUDD to work out what covers it, "
              "so its whole border is sewn. To leave covered parts out, make it smaller or put fewer shapes over it.")


def set_id(item: Any) -> str | None:
    """An applique's set id, or None. Only appliques can be in a set."""
    if not isinstance(item, dict) or item.get("kind") != "applique":
        return None
    s = item.get("applique_set")
    return s if isinstance(s, str) and s else None


def set_runs(items: list) -> list[list[int]]:
    """The applique sets as they sew: for each run of two or more appliques next to each other in
    the sewing order with the same set id and the same thread, their indices, in order. A member
    on its own (apart from the others, or in another thread) isn't listed: it sews as an ordinary
    applique, and so does a set of one."""
    runs: list[list[int]] = []
    current: list[int] = []
    key = None
    for i, it in enumerate(items):
        s = set_id(it)
        k = (s, _thread_of(it)) if s else None
        if k is not None and k == key:
            current.append(i)
            continue
        if len(current) > 1:
            runs.append(current)
        current = [i] if k is not None else []
        key = k
    if len(current) > 1:
        runs.append(current)
    return runs


# ---------------------------------------------------------------- partial cover


def prepared_items(layout: dict) -> list:
    """The items as render() makes them: each applique that leaves its border out under later
    shapes gets the gaps worked out for it (cover_gaps) on a copy of its settings, so the cache of
    its stitches covers them. Gaps a project file holds are dropped: only this works them out."""
    items = layout.get("items") or []
    out = [_without_gaps(it) for it in items]
    todo, _ = _cover_plan(out, layout.get("fabric"))
    for i, (edges, near) in todo.items():
        gaps = _gaps_round(edges, [_shrunk(area, key) for _, area, key in near])
        if any(gaps):
            out[i] = {**out[i], "params": {**(out[i].get("params") or {}), "cover_gaps": ap.derived_gaps(gaps)}}
    return out if any(a is not b for a, b in zip(out, items)) else items


def _without_gaps(item: Any) -> Any:
    params = item.get("params") if isinstance(item, dict) else None
    if not isinstance(params, dict) or "cover_gaps" not in params:
        return item
    return {**item, "params": {k: v for k, v in params.items() if k != "cover_gaps"}}


def _skips(item: Any) -> bool:
    params = item.get("params") if isinstance(item, dict) else None
    return (isinstance(item, dict) and item.get("kind") == "applique" and isinstance(params, dict)
            and params.get("cover_under") == "skip" and not params.get("no_cover"))


def _samples(length: float) -> int:
    return max(4, math.ceil(round(length / GAP_SAMPLE_MM, 6)))


def _cover_plan(items: list, fabric: str | None) -> tuple[dict[int, tuple], list[int]]:
    """For each applique whose gaps are worked out, its edges and the later shapes near them, as
    {index: (edges, [(index, area, key)])}; and the ones left whole because that would cost too
    much, counted before any of it is done."""
    wanted = [i for i, it in enumerate(items) if _skips(it)]
    if not wanted:
        return {}, []
    from ..repair import overlap  # (repair imports this package, so not at the top)

    covers = []
    for j in range(wanted[0] + 1, len(items)):
        it = items[j]
        if isinstance(it, dict) and it.get("kind") in AREA_KINDS:
            found = overlap._area("cover", it, fabric)  # None: it hides nothing (or is damaged)
            if found is not None:
                covers.append((j, *found))
    if not covers:
        return {}, []
    tree = shapely.STRtree([area for _, area, _ in covers])
    todo: dict[int, tuple] = {}
    left: list[int] = []
    tests = 0
    for i in wanted:
        edges = _edges_as_sewn(items[i], fabric)
        if edges is None:
            continue
        near = sorted({k for edge in edges for k in tree.query(shapely.box(*_box(edge))).tolist() if covers[k][0] > i})
        if not near:
            continue
        samples = sum(_samples(cumulative(edge)[-1]) for edge in edges)
        if samples > MAX_GAP_SAMPLES or tests + samples * len(near) > MAX_GAP_TESTS:
            left.append(i)
            continue
        tests += samples * len(near)
        todo[i] = (edges, [covers[k] for k in near])
    return todo, left


def _edges_as_sewn(item: dict, fabric: str | None) -> list | None:
    """An applique's edges as it sews them (turned, resized, moved and started), or None if it is
    damaged: render() then says what's wrong with it."""
    from ..repair import overlap

    try:
        obj = overlap._placed(item, fabric)
        params = ap.AppliqueParams.from_dict(obj.get("params"))
        g = obj.get("geometry") or {}
        return [edge for edge, _ in ap.edges_for(g.get("outline") or [], params, g.get("holes") or [])]
    except overlap._DAMAGED:
        return None


def _box(edge: list) -> tuple[float, float, float, float]:
    xs, ys = [p[0] for p in edge], [p[1] for p in edge]
    return min(xs), min(ys), max(xs), max(ys)


_shrunk_cache: dict[str, Any] = {}


def _shrunk(area, key: str):
    """A covering shape's area less GAP_INSET_MM round its edge (a millionth more, so a point just
    that far in counts the same on every computer), ready for quick tests."""
    from ..repair import overlap

    def make():
        inside = area.buffer(-(GAP_INSET_MM + 1e-6))
        shapely.prepare(inside)
        return inside

    return overlap._remember(_shrunk_cache, key, make)


def _gaps_round(edges: list, hides: list) -> list[list[tuple[float, float]]]:
    """For each edge, the stretches of it (from, to: mm along it, "to" past its length when one
    runs through its start) inside any of the shrunk areas, tried every GAP_SAMPLE_MM."""
    out = []
    for edge in edges:
        along = cumulative(edge)
        total = along[-1]
        n = _samples(total)
        at = [total * k / n for k in range(n)]
        points = np.array([point_at(edge, along, s) for s in at])
        hidden = np.zeros(n, dtype=bool)
        for area in hides:
            if not area.is_empty:
                hidden |= shapely.contains_xy(area, points[:, 0], points[:, 1])
        out.append(_hidden_runs(hidden.tolist(), at, total))
    return out


def _hidden_runs(hidden: list[bool], at: list[float], total: float) -> list[tuple[float, float]]:
    """The runs of hidden samples round a closed edge, from the first to the last of each."""
    n = len(hidden)
    if all(hidden):
        return [(0.0, total)]
    if not any(hidden):
        return []
    start = hidden.index(False)  # a run is read from a sample that shows, round to it again
    runs, first = [], None
    for step in range(1, n + 1):
        j = (start + step) % n
        if hidden[j] and first is None:
            first = j
        elif not hidden[j] and first is not None:
            a, b = at[first], at[(j - 1) % n]
            runs.append((a, b if b >= a else b + total))
            first = None
    return sorted(runs)


def cover_notes(blocks: list[Block], layout: dict, warnings: list[dict]) -> list[Block]:
    """An "after_items" pass that only says which borders were sewn whole because working out what
    covers them would cost too much (prepared_items counts the same way)."""
    items = layout.get("items") or []
    for i in _cover_plan(items, layout.get("fabric"))[1]:
        warnings.append({"level": "warning", "code": f"applique_cover_{i}",
                         "message": COVER_NOTE.format(name=_name(items[i], i))})
    return blocks


# ---------------------------------------------------------------- sets


def sew_sets(blocks: list[Block], layout: dict, warnings: list[dict]) -> list[Block]:
    """The "after_items" pass for sets: each run of members (set_runs) becomes one block that sews
    all their placements, one stop, all their tack-downs, one stop, all their covers. The members'
    stitches are the ones render made, split at their own two stops."""
    items = layout.get("items") or []
    runs = set_runs(items)
    warnings += _set_notes(items, runs)
    where = {blk.sources[0][0]: n for n, blk in enumerate(blocks) if len(blk.sources) == 1}
    made: dict[int, Block] = {}  # where each set's block goes (its first member's place)
    gone: set[int] = set()
    for run in runs:
        found = [i for i in run if i in where]
        spots = [where[i] for i in found]
        if len(found) < 2 or spots != list(range(spots[0], spots[0] + len(spots))):
            continue  # not side by side after all (a member sews nothing): they sew as they are
        parts = [_parts(blocks[n].recs, items[i]) for i, n in zip(found, spots)]
        if any(p is None for p in parts):
            continue
        made[spots[0]] = _set_block([blocks[n] for n in spots], parts)
        gone.update(spots[1:])
    if not made:
        return blocks
    return [made.get(n, blk) for n, blk in enumerate(blocks) if n not in gone]


def _parts(recs: list, item: dict) -> tuple | None:
    """A member's records split at its own two stops (one, without a placement line):
    (placement, its stop, tack-down, its stop, cover). A stop you added (record number -1) stays
    in its part, on the stitch it follows."""
    stops = [k for k, r in enumerate(recs) if r[2] == pe.STOP and r[4] >= 0]
    if bool((item.get("params") or {}).get("placement", True)):
        if len(stops) != 2:
            return None
        a, b = stops
        return recs[:a], recs[a], recs[a + 1 : b], recs[b], recs[b + 1 :]
    if len(stops) != 1:
        return None
    a = stops[0]
    return [], None, recs[:a], recs[a], recs[a + 1 :]


def _move(last: list, lead: list, first: list) -> list:
    """The records that take the needle from `last` to a part's first stitch, as the applique's
    own join_parts does: a jump after a stop; else a trim (over 3 mm) and a jump, or nothing when
    the next stitch is right there. `lead`: the part's own move, whose jump keeps its number."""
    own = next((r for r in reversed(lead) if r[2] == pe.JUMP), None)
    jump = [first[0], first[1], pe.JUMP, *((own[3], own[4]) if own else (first[3], -1))]
    if last[2] == pe.STOP:
        return [jump]
    moves = dz.travel((last[0] / 10, last[1] / 10), (first[0] / 10, first[1] / 10))
    return [[last[0], last[1], pe.TRIM, last[3], -1] if kind == pe.TRIM else jump for _, _, kind in moves]


def _set_block(blocks: list[Block], parts: list[tuple]) -> Block:
    """One block for a set's members, in their order."""
    out: list = []
    # A member with no cover ends with its stop, which the set leaves out; the next move keeps that
    # record's number, so the app still counts the member's records as the engine does (design/
    # layout.ts insertAt: a stop you add is left out if the two differ).
    kept: tuple[int, int] | None = None

    def add(part: list) -> None:
        nonlocal kept
        k = next((k for k, r in enumerate(part) if r[2] == pe.STITCH), None)
        if k is None:
            return
        move = _move(out[-1], part[:k], part[k]) if out else part[:k]
        if kept is not None:
            move = move or [[part[k][0], part[k][1], pe.JUMP, part[k][3], -1]]
            move = [[*move[0][:3], *kept], *move[1:]]
            kept = None
        out.extend(move)
        out.extend(part[k:])

    for placement, *_ in parts:
        add(placement)
    placement_stops = [p[1] for p in parts if p[1] is not None]
    if placement_stops:
        out.append(placement_stops[-1])  # one stop: lay the fabric
    for n, (_, _, tack, stop, cover) in enumerate(parts):
        add(tack)
        if n + 1 < len(parts) and not any(r[2] == pe.STITCH for r in cover):
            kept = (stop[3], stop[4])
    out.append(parts[-1][3])  # one stop: trim the fabric
    for *_, cover in parts:
        add(cover)
    first = blocks[0]
    return Block(first.thread, out, [s for blk in blocks for s in blk.sources], first.original, True,
                 any(blk.sew_last for blk in blocks))


def _set_notes(items: list, runs: list[list[int]]) -> list[dict]:
    """What to say about each set that doesn't sew all at once: a member in another thread, or
    shapes sewn between its members. Worked out on every render: they name what is there now."""
    sets: dict[str, list[int]] = {}
    for i, it in enumerate(items):
        s = set_id(it)
        if s:
            sets.setdefault(s, []).append(i)
    sewn_with = {i: run for run in runs for i in run}  # the members that share stops
    notes: list[dict] = []
    for members in sets.values():
        if len(members) > 1 and sewn_with.get(members[0]) != members:  # (else it sews all at once)
            notes += _notes_for(items, members, sewn_with)
    return notes


def _thread_note(names: list[str], first: str, ours: list[int], together: list[int]) -> str:
    """The note for members sewn together (or one on its own) in another thread than most of the
    set (`ours`: the set's main-thread members side by side with them)."""
    one = len(names) == 1
    who = names[0] if one else f"{', '.join(names[:-1])} and {names[-1]}"
    it = "it" if one else "them"
    note = (f"{who} {'is' if one else 'are'} in an applique set but {'sews' if one else 'sew'} in a different thread "
            f"from the rest of it, so the machine stops for {it} on {'its' if one else 'their'} own. To share the "
            f"set's stops, give {it} the same thread as {first}")
    if not ours:
        return f"{note} and move {it} next to the rest in Order & colors."
    if ours[0] < together[0] and together[-1] < ours[-1]:
        where = "it is, it also splits" if one else "they are, they also split"
        ends = "before it and after it" if one else "before them and after them"
        return f"{note}. Where {where} the set: the shapes {ends} stop separately."
    return f"{note}."


def _notes_for(items: list, members: list[int], sewn_with: dict[int, list[int]]) -> list[dict]:
    threads = {i: _thread_of(items[i]) for i in members}
    votes: dict[tuple, list[int]] = {}  # thread -> [members in it, the first of them]
    for i in members:
        votes.setdefault(threads[i], [0, i])[0] += 1
    main = max(votes, key=lambda t: (votes[t][0], -votes[t][1]))  # most members; a tie: listed first
    first = votes[main][1]
    side_by_side: list[list[int]] = [[members[0]]]  # whatever their threads
    for i in members[1:]:
        if i == side_by_side[-1][-1] + 1:
            side_by_side[-1].append(i)
        else:
            side_by_side.append([i])
    out: list[dict] = []
    name = {i: _name(items[i], i) for i in members}
    for stretch in side_by_side:
        ours = [i for i in stretch if threads[i] == main]
        for i in stretch:
            together = sewn_with.get(i, [i])
            if threads[i] != main and i == together[0]:  # one note for those that sew together
                out.append({"level": "warning", "code": f"applique_set_thread_{i}",
                            "message": _thread_note([name[k] for k in together], name[first], ours, together)})
    in_main = [s for s in side_by_side if any(threads[i] == main for i in s)]
    for before, stretch in zip(in_main, in_main[1:]):
        start = next(i for i in stretch if threads[i] == main)
        between = [k for k in range(before[-1] + 1, stretch[0]) if k not in threads]
        who = _name(items[between[0]], between[0]) if len(between) == 1 else f"{len(between)} other shapes"
        out.append({"level": "warning", "code": f"applique_set_apart_{start}", "message": (
            f"{name[start]} is in an applique set with {name[first]}, but {who} {'is' if len(between) == 1 else 'are'} "
            "sewn between them, so the machine stops for them separately. To share two stops, move the set's shapes "
            "next to each other in Order & colors.")})
    return out


# ---------------------------------------------------------------- after a stop


def move_after_stops(blocks: list[Block], layout: dict, warnings: list[dict]) -> list[Block]:
    """The "after_order" pass: after the stop that ends an applique's own stitching (a patch's
    base, or a border left out all round), the way to what comes next in the same thread is a jump,
    never sewn, even where hidden travel under later stitching would sew it."""
    items = layout.get("items") or []
    mine = {i for i, it in enumerate(items) if isinstance(it, dict) and it.get("kind") == "applique"}
    if not mine:
        return blocks
    last: dict[int, int] = {}  # each applique's last record number
    for blk in blocks:
        for r in blk.recs:
            if r[3] in mine and r[4] > last.get(r[3], -1):
                last[r[3]] = r[4]
    return [_jumping(blk, last) for blk in blocks]


def _jumping(blk: Block, last: dict[int, int]) -> Block:
    recs = blk.recs
    out: list = []
    changed = False
    k = 0
    while k < len(recs):
        r = recs[k]
        out.append(r)
        k += 1
        if not (r[2] == pe.STOP and r[4] >= 0 and last.get(r[3]) == r[4]):
            continue
        while k < len(recs) and recs[k][2] == pe.TRIM:
            out.append(recs[k])
            k += 1
        if k < len(recs) and recs[k][2] == pe.STITCH:
            to = next((m for m in range(k, len(recs)) if recs[m][3] >= 0), None)  # the next shape's own
            if to is not None:
                out.append([recs[to][0], recs[to][1], pe.JUMP, recs[to][3], -1])
                k = to
                changed = True
    if not changed:
        return blk
    new = copy.copy(blk)  # a branch's block keeps what the app shows about it
    new.recs = out
    return new


# The branch pass is registered first (importing .branch above), so sets are made after it.
passes.register_pass("after_items", "applique_sets", sew_sets)
passes.register_pass("after_items", "applique_cover_notes", cover_notes)
passes.register_pass("after_order", "applique_stops", move_after_stops)
