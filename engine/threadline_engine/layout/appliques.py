"""Applique sets and partial cover (P8-B1, P8-B2).

An applique set is appliques with the same `applique_set` id that share their two stops.
set_runs() says which of them sew as one set; the "applique_sets" pass and the commands that
reorder shapes (layout/order.py) both go by it. render() calls prepared_items() just before it
makes the items.
"""

from __future__ import annotations

from typing import Any

from .branch import _thread_of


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


def prepared_items(layout: dict) -> list:
    """The items as render() makes them. Partial cover (cover_under "skip") will give those
    appliques their gaps here."""
    return layout["items"]
