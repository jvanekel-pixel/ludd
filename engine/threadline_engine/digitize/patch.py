"""Make a patch: a base and its edge, as ordinary shapes (P8-B5). There is no new object kind.

- Fabric base: "Patch base", an applique with no border: the placement line, a stop to lay the
  fabric, the tack-down, and a stop to trim it (nothing to trim on a piece cut beforehand from the
  cut file).
- Thread base: "Patch background", a tatami fill of the outline shrunk by BACKGROUND_INSET_MM, with
  no stops.
Then "Patch edge": a faux-merrow satin ribbon round the outline, border_mm wide, which sews last.
The named shapes come out in the middle of the hoop; a chosen shape's outline stays where it is,
resized to the size asked. The shapes have no id or thread (the app gives them its own).

Written for LUDD from first principles. Coordinates are mm.
"""

from __future__ import annotations

import math
from typing import Any

from shapely.errors import GEOSException
from shapely.geometry import Polygon

from .paths import cumulative, flatten, point_at, resample
from .patterns import polygons
from .smallobjects import _size
from .stitches import DigitizeError

SHAPES = ("circle", "ellipse", "rectangle", "roundedRect", "shield", "outline")  # the app's ids
BASES = ("fabric", "thread")
SIZE_MM = (20.0, 120.0)
BORDER_MM = (2.5, 6.0)
SPLIT_MM = 7.0  # the edge's longer stitches (at sharp corners) are split
BACKGROUND_INSET_MM = 0.5
BACKGROUND_NODE_MM = 3.0  # a thread patch's background gets a point about this often...
CORNER_DEG = 25.0  # ...and keeps a corner wherever its outline turns more than this
FILL_START_SHARE = 0.1234  # its fill starts this far round it (see _background)
#: A chosen shape's outline, limited by its count before anything is made of it. A hand-drawn or
#: traced outline has far fewer points.
MAX_OUTLINE_POINTS = 1000
MAX_OUTLINE_LENGTH_MM = 2000.0  # the edge sews all round it: a 120 mm shape, however curly, is well within
MIN_AREA_MM2 = 100.0
FARTHEST_MM = 10_000.0  # far past any hoop: a point beyond it is a typing slip

PICK = "Pick a closed shape (a fill, an applique or a closed line) to make a patch from its outline"
TOO_THIN = "This outline is too thin to make a patch from. Pick a fuller shape."
BAD_POINT = "This outline has a point LUDD can't use. Draw the shape again."


def _number(v: Any) -> bool:
    return (isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)
            and -FARTHEST_MM <= v <= FARTHEST_MM)


def _chosen(outline: Any) -> list:
    """A chosen shape's outline as pen points, checked (its point count first)."""
    if not isinstance(outline, list) or len(outline) < 3:
        raise DigitizeError(PICK)
    if len(outline) > MAX_OUTLINE_POINTS:
        raise DigitizeError(f"This outline has {len(outline):,} points; a patch's outline can have at most "
                            f"{MAX_OUTLINE_POINTS} points. Make the shape simpler first.")
    nodes = []
    for p in outline:
        if not (isinstance(p, (list, tuple)) and 2 <= len(p) <= 3 and _number(p[0]) and _number(p[1])
                and (len(p) < 3 or p[2] in ("s", "l", "c"))):
            raise DigitizeError(BAD_POINT)
        nodes.append([float(p[0]), float(p[1]), p[2] if len(p) > 2 else "c"])
    return nodes


def _node(x: float, y: float, kind: str) -> list:
    return [round(x, 4) + 0.0, round(y, 4) + 0.0, kind]


def _fitted(nodes: list, width: float, height: float) -> list:
    """A chosen outline resized to width x height about its own middle."""
    line = flatten(nodes, closed=True)[0]
    xs, ys = [p[0] for p in line], [p[1] for p in line]
    w, h = max(xs) - min(xs), max(ys) - min(ys)
    if w < 1 or h < 1:
        raise DigitizeError(TOO_THIN)
    cx, cy = (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2
    fitted = [_node(cx + (x - cx) * width / w, cy + (y - cy) * height / h, kind) for x, y, kind in nodes]
    line = flatten(fitted, closed=True)[0]
    if cumulative(line)[-1] > MAX_OUTLINE_LENGTH_MM:
        raise DigitizeError("This outline is too long and wiggly for a patch's edge. Use a simpler shape.")
    area = Polygon(line)
    if not area.is_valid:
        raise DigitizeError("This outline crosses itself, so it can't be a patch's edge. Move its points so it "
                            "doesn't cross.")
    if area.area < MIN_AREA_MM2:
        raise DigitizeError(TOO_THIN)
    return fitted


def _named(shape: str, w: float, h: float) -> list:
    """A ready-made shape w x h about (0, 0), clockwise on screen, as the Shapes menu's
    (design/shapes.ts). A circle is w across."""
    rx, ry = w / 2, h / 2
    if shape in ("circle", "ellipse"):
        ry = rx if shape == "circle" else ry
        return [_node(rx * math.cos(math.pi * k / 4), ry * math.sin(math.pi * k / 4), "s") for k in range(8)]
    if shape == "rectangle":
        return [_node(-rx, -ry, "c"), _node(rx, -ry, "c"), _node(rx, ry, "c"), _node(-rx, ry, "c")]
    if shape == "roundedRect":
        r = min(0.15 * max(w, h), 0.25 * min(w, h))
        corners = [(rx - r, r - ry, -90), (rx - r, ry - r, 0), (r - rx, ry - r, 90), (r - rx, r - ry, 180)]
        # A straight side runs into a corner's first point ("l"), three curve points lie on the
        # corner, and the next side leaves straight from where it ends ("c").
        return [_node(x + r * math.cos(math.radians(start + turn)), y + r * math.sin(math.radians(start + turn)),
                      "l" if turn == 0 else "c" if turn == 90 else "s")
                for x, y, start in corners for turn in (0, 22.5, 45, 67.5, 90)]
    # A shield: a straight top, straight sides down to just above the middle, curving to a point.
    return [_node(-rx, -ry, "c"), _node(rx, -ry, "c"), _node(rx, -0.05 * h, "l"), _node(0.36 * w, 0.28 * h, "s"),
            _node(0, ry, "c"), _node(-0.36 * w, 0.28 * h, "s"), _node(-rx, -0.05 * h, "c")]


def _turn(a: tuple, b: tuple, c: tuple) -> float:
    """How much (degrees) a line turns at b, coming from a and going on to c."""
    t = math.atan2(c[1] - b[1], c[0] - b[0]) - math.atan2(b[1] - a[1], b[0] - a[0])
    return abs(math.degrees((t + math.pi) % (2 * math.pi) - math.pi))


def _background(nodes: list) -> tuple[list, list[float]]:
    """The outline shrunk by BACKGROUND_INSET_MM, as pen points, and where its fill starts. The
    shrunk ring is rounded, wound clockwise on screen and started at its topmost (then leftmost)
    point before anything is chosen, so every computer gets the same points, whatever order the
    geometry library gives. The fill starts a little way round it, off any line of symmetry: from a
    corner on one, the two ends of the first underlay row would be equally near, and the last digit
    of a sine would choose between them."""
    area = Polygon(flatten(nodes, closed=True)[0]).buffer(-BACKGROUND_INSET_MM, join_style="mitre")
    pieces = [p for p in polygons(area) if p.area >= 1.0]
    if len(pieces) != 1:
        raise DigitizeError("This outline pinches to under 1 mm somewhere, so a thread patch's background can't be "
                            "made from it. Choose a fabric base, or a fuller shape.")
    ring: list[tuple] = []
    for x, y in list(pieces[0].exterior.coords)[:-1]:
        p = (round(x, 4) + 0.0, round(y, 4) + 0.0)
        if not ring or math.dist(p, ring[-1]) > 0.01:
            ring.append(p)
    if len(ring) > 1 and math.dist(ring[0], ring[-1]) <= 0.01:
        ring.pop()
    if sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(ring, ring[1:] + ring[:1])) < 0:
        ring.reverse()
    first = min(range(len(ring)), key=lambda i: (ring[i][1], ring[i][0]))
    ring = ring[first:] + ring[:first]
    corners = [i for i in range(len(ring))
               if round(_turn(ring[i - 1], ring[i], ring[(i + 1) % len(ring)]), 3) > CORNER_DEG]
    sharp = {(round(ring[i][0], 3), round(ring[i][1], 3)) for i in corners}
    closed = [*ring, ring[0]]
    points = resample(closed, BACKGROUND_NODE_MM, corners)[:-1]
    pen = [[round(x, 3) + 0.0, round(y, 3) + 0.0, "c" if (round(x, 3), round(y, 3)) in sharp else "s"]
           for x, y in points]
    along = cumulative(closed)
    start = point_at(closed, along, along[-1] * FILL_START_SHARE)
    return pen, [round(start[0], 3) + 0.0, round(start[1], 3) + 0.0]


def build(shape: str = "circle", width_mm: float = 60.0, height_mm: float = 60.0, border_mm: float = 3.5,
          base: str = "fabric", outline: list | None = None) -> dict[str, Any]:
    """The patch's shapes in sewing order, and warnings: {objects, warnings}."""
    if shape not in SHAPES:
        raise DigitizeError(f"Unknown patch shape: {shape}")
    if base not in BASES:
        raise DigitizeError(f"Unknown patch base: {base}")
    width = _size(width_mm, "Width", *SIZE_MM)
    height = _size(height_mm, "Height", *SIZE_MM)
    border = _size(border_mm, "Border width", *BORDER_MM)
    try:
        nodes = _fitted(_chosen(outline), width, height) if shape == "outline" else _named(shape, width, height)
        if base == "fabric":
            under = {"kind": "applique", "name": "Patch base", "geometry": {"outline": nodes},
                     "params": {"no_cover": True}}
        else:
            inside, start = _background(nodes)
            under = {"kind": "fill", "name": "Patch background", "geometry": {"outline": inside},
                     "params": {"start_mm": start}}
    except GEOSException:
        raise DigitizeError("LUDD couldn't make a patch from this outline. Use a simpler shape.") from None
    edge = {"kind": "satin", "name": "Patch edge",
            "geometry": {"nodes": [list(n) for n in nodes], "width_mm": border, "closed": True},
            "params": {"merrow": True, "spacing_mm": 0.4, "split_mm": SPLIT_MM}, "sew_last": True}
    return {"objects": [under, edge], "warnings": []}
