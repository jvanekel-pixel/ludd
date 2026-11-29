"""Shapes, layout items and readers shared by the applique, patch-edge and patch tests."""

from __future__ import annotations

import math

import pyembroidery as pe

from threadline_engine import design
from threadline_engine import layout as L

M = pe.COMMAND_MASK
T = {"x": 0, "y": 0, "rotate": 0, "scale_x": 1, "scale_y": 1, "flip_x": False, "flip_y": False}
RED = {"color": "#cc2222", "name": "Red", "catalog": "", "brand": ""}
BLUE = {"color": "#2244cc", "name": "Blue", "catalog": "", "brand": ""}

#: The heart of the app's Shapes menu (design/shapes.ts), its right half, as parts of its width.
_HEART = [(0.1096, -0.39), (0.269, -0.45), (0.4334, -0.39), (0.4981, -0.21), (0.3686, 0.095)]


def nodes(points, kind: str = "c") -> list:
    return [[x, y, kind] for x, y in points]


def rect(x0: float, y0: float, x1: float, y1: float) -> list:
    """A rectangle clockwise on screen from its top left: segment 0 is the top, 1 the right side,
    2 the bottom, 3 the left side."""
    return nodes([(x0, y0), (x1, y0), (x1, y1), (x0, y1)])


def circle(cx: float, cy: float, r: float, count: int = 8, kind: str = "s") -> list:
    """A circle as `count` curve points from its right, clockwise on screen (8, as the app's)."""
    return [[round(cx + r * math.cos(2 * math.pi * k / count), 4),
             round(cy + r * math.sin(2 * math.pi * k / count), 4), kind] for k in range(count)]


def heart(cx: float, cy: float, size: float) -> list:
    def at(x: float, y: float, kind: str) -> list:
        return [round(cx + x, 2), round(cy + y, 2), kind]

    right = [at(size * x, size * y, "s") for x, y in _HEART]
    left = [at(-size * x, size * y, "s") for x, y in reversed(_HEART)]
    return [at(0, size * -0.26, "c"), *right, at(0, size * 0.45, "c"), *left]


def _item(i: str, kind: str, geometry: dict, params: dict | None, thread: dict, extra: dict) -> dict:
    return {"id": i, "kind": kind, "geometry": geometry, "params": dict(params or {}), "thread": dict(thread),
            "transform": dict(T), "threads": [], "ops": [], **extra}


def applique(i: str, outline: list, set_id: str | None = None, thread: dict = RED, params: dict | None = None,
             holes: list | None = None, **extra) -> dict:
    out = _item(i, "applique", {"outline": outline, **({"holes": holes} if holes else {})}, params, thread, extra)
    return {**out, "applique_set": set_id} if set_id else out


def fill(i: str, outline: list, thread: dict = RED, params: dict | None = None, **extra) -> dict:
    return _item(i, "fill", {"outline": outline}, params, thread, extra)


def satin(i: str, line: list, width: float, thread: dict = RED, params: dict | None = None, closed: bool = False,
          **extra) -> dict:
    geometry = {"nodes": line, "width_mm": width, **({"closed": True} if closed else {})}
    return _item(i, "satin", geometry, params, thread, extra)


def run_line(i: str, line: list, thread: dict = RED, params: dict | None = None, **extra) -> dict:
    return _item(i, "run", {"nodes": line}, params, thread, extra)


def placed(objects: list, thread: dict = RED, prefix: str = "p") -> list:
    """The engine's ready-made objects (patch.build) as layout items, as the app adds them."""
    return [{"id": f"{prefix}{n}", "transform": dict(T), "threads": [], "ops": [], "thread": dict(thread), **o}
            for n, o in enumerate(objects)]


# ---------------------------------------------------------------- reading what was made


def count(pattern, command: int) -> int:
    return sum(1 for *_, c in pattern.stitches if c & M == command)


def rows(r) -> list[tuple[float, float, int, int, int]]:
    """A render's records as (x mm, y mm, command, item, record number), without the end mark."""
    return [(x / 10, y / 10, c & M, r.item_of[k], r.src_of[k])
            for k, (x, y, c) in enumerate(r.pattern.stitches) if c & M != pe.END]


def own(r, item: int) -> list[tuple[float, float, int, int, int]]:
    """One item's records in a render."""
    return [row for row in rows(r) if row[3] == item]


def at_stops(records: list) -> list[list]:
    """Records split at the stops (which are left out)."""
    parts: list[list] = [[]]
    for row in records:
        if row[2] == pe.STOP:
            parts.append([])
        else:
            parts[-1].append(row)
    return parts


def order_of(records: list) -> list[int]:
    """The items in the order their stitches come (each run of one item once)."""
    out: list[int] = []
    for row in records:
        if row[2] == pe.STITCH and (not out or out[-1] != row[3]):
            out.append(row[3])
    return out


def points(records: list) -> list[tuple[float, float]]:
    return [(row[0], row[1]) for row in records if row[2] == pe.STITCH]


def exported(layout: dict, tmp_path, ext: str, name: str = "out"):
    """The layout saved for a machine and read back."""
    dest = tmp_path / f"{name}.{ext}"
    L.export(layout, str(dest))
    return pe.read(str(dest), design.READ_SETTINGS.get(ext, {}))


def machine_pauses(pattern, ext: str) -> int:
    """The times the machine stops. A PES keeps a stop as a stop (it reads back as one); a JEF may
    read one back as a change to the same color, which pauses the machine the same way."""
    stops, changes = count(pattern, pe.STOP), count(pattern, pe.COLOR_CHANGE)
    if ext == "pes":
        assert changes == 0, f"a color change in a one-color PES: {changes}"
        return stops
    return stops + changes
