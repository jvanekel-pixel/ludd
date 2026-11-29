"""Machine profiles: formats, hoops, cutting behavior and limits.

Built-ins live here; users can add or override profiles as JSON files in
<data dir>/machines/*.json with the same shape (schema: schemas/machine.schema.json).
"""

from __future__ import annotations

import json
import math
from typing import Any

from .storage import data_dir


class ProfileError(Exception):
    rpc_code = -32000  # rpc.APP_ERROR


MAX_POSITIONS = 8  # fields one hoop can be moved between (real multi-position hoops have 2 to 5)
MAX_POSITION_TEXT = 40  # characters in a position's id or name
_POSITION_KEYS = ("id", "name", "x_mm", "y_mm", "width_mm", "height_mm")

# Brother's 4" x 6.75" multi-position hoop. Its positions are taken as 36 mm apart ((172 - 100) / 2),
# worked out from its size, not read from its sheet (docs/phases/PHASE-08, decision 2).
_PE550D_MULTI = {
    "id": "4x6.75-multi", "name": '4" × 6.75" multi-position (10 × 17.2 cm)', "width_mm": 100, "height_mm": 172,
    "positions": [
        {"id": "a", "name": "Top", "x_mm": 0, "y_mm": -36, "width_mm": 100, "height_mm": 100},
        {"id": "b", "name": "Middle", "x_mm": 0, "y_mm": 0, "width_mm": 100, "height_mm": 100},
        {"id": "c", "name": "Bottom", "x_mm": 0, "y_mm": 36, "width_mm": 100, "height_mm": 100},
    ],
}


# "cuts": where the machine cuts thread on its own.
#   "trim"         - honors trim commands in the file
#   "color_change" - only at color changes/stops (cut-stops can emulate trims)
#   "none"         - never; every cut is by hand
BUILTIN_MACHINES: list[dict[str, Any]] = [
    {
        "id": "brother-pe550d",
        "name": "Brother PE550D",
        "brand": "Brother",
        "formats": ["pes"],
        "needles": 1,
        "hoops": [{"id": "4x4", "name": '4" × 4" (10 × 10 cm)', "width_mm": 100, "height_mm": 100}, _PE550D_MULTI],
        "cuts": "color_change",
        "max_stitch_mm": None,
        "max_stitches": None,
        "max_colors": None,
        "speed_spm": 650,
        "notes": (
            "Cuts automatically only at the end of each color (Operation Manual 888-M36, p. 26); "
            "it has no jump stitch trim setting. Use cut-stops to cut jump threads. "
            f"The {_PE550D_MULTI['name']} hoop's positions: check against your hoop's sheet; unverified until stitched."
        ),
    },
    {
        "id": "janome-generic",
        "name": "Janome (generic)",
        "brand": "Janome",
        "formats": ["jef"],
        "needles": 1,
        "hoops": [
            {"id": "sq14", "name": "SQ14 (14 × 14 cm)", "width_mm": 140, "height_mm": 140},
            {"id": "a", "name": "A (12.6 × 11 cm)", "width_mm": 126, "height_mm": 110},
            {"id": "re20b", "name": "RE20b (14 × 20 cm)", "width_mm": 140, "height_mm": 200},
            {"id": "sq20b", "name": "SQ20b (20 × 20 cm)", "width_mm": 200, "height_mm": 200},
        ],
        "cuts": "trim",
        "max_stitch_mm": 12.7,
        "max_stitches": None,
        "max_colors": None,
        "speed_spm": 650,
        "notes": "Generic profile; check hoop sizes and trim support against your model.",
    },
]

REQUIRED = {"id", "name", "formats", "hoops", "cuts"}


def _number(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _positive(v: Any) -> bool:
    return _number(v) and v > 0


def _text(v: Any) -> bool:
    return isinstance(v, str) and bool(v.strip()) and len(v) <= MAX_POSITION_TEXT


def check_positions(hoop: dict[str, Any], source: str | None = None) -> list[dict[str, Any]]:
    """A hoop's positions (the fields the machine moves it between), with `rotate` filled in, or
    ProfileError in plain words. Also used for the hoop the app sends to split a design."""
    where = f"{source + ': ' if source else ''}hoop {hoop.get('id')}"
    positions = hoop.get("positions")
    if not isinstance(positions, list):
        raise ProfileError(f"{where}: positions must be a list")
    if len(positions) > MAX_POSITIONS:
        raise ProfileError(f"{where}: at most {MAX_POSITIONS} positions")
    if len(positions) < 2:
        raise ProfileError(f"{where}: a hoop with positions needs two or more positions")
    if not all(_positive(hoop.get(k)) for k in ("width_mm", "height_mm")):
        raise ProfileError(f"{where}: width_mm and height_mm must be numbers above 0")
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for k, p in enumerate(positions, 1):
        if not isinstance(p, dict) or not set(_POSITION_KEYS) <= p.keys():
            raise ProfileError(f"{where}: position {k} needs {', '.join(_POSITION_KEYS[:-1])} and {_POSITION_KEYS[-1]}")
        for key in ("id", "name"):
            if not _text(p[key]):
                raise ProfileError(f"{where}: position {k}: {key} must be 1 to {MAX_POSITION_TEXT} characters of text")
        for key in ("x_mm", "y_mm"):
            if not _number(p[key]):
                raise ProfileError(f"{where}: position {k}: {key} must be a number")
        if not all(_positive(p[key]) for key in ("width_mm", "height_mm")):
            raise ProfileError(f"{where}: position {k}: width_mm and height_mm must be numbers above 0")
        rotate = p.get("rotate", 0)
        if not _number(rotate) or rotate not in (0, 180):
            raise ProfileError(f"{where}: position {k}: rotate must be 0 or 180")
        if p["id"] in seen:
            raise ProfileError(f"{where}: two positions have the id {p['id']}")
        seen.add(p["id"])
        for center, size, whole in (("x_mm", "width_mm", "width_mm"), ("y_mm", "height_mm", "height_mm")):
            if abs(p[center]) + p[size] / 2 > hoop[whole] / 2 + 1e-6:
                raise ProfileError(f"{where}: position {k} ({p['name']}) reaches outside the hoop "
                                   f"({hoop['width_mm']:g} × {hoop['height_mm']:g} mm)")
        out.append({**p, "rotate": int(rotate)})
    return out


def _validate(p: dict[str, Any], source: str) -> dict[str, Any]:
    """The profile with defaults filled in, or ProfileError in plain words (schemas/machine.schema.json)."""
    if not isinstance(p, dict):
        raise ProfileError(f"{source}: not a machine profile")
    missing = REQUIRED - p.keys()
    if missing:
        raise ProfileError(f"{source}: missing {', '.join(sorted(missing))}")
    if not isinstance(p.get("id"), str) or not p["id"] or not isinstance(p.get("name"), str):
        raise ProfileError(f"{source}: id and name must be text")
    if p["cuts"] not in ("trim", "color_change", "none"):
        raise ProfileError(f"{source}: cuts must be trim, color_change or none")
    if not isinstance(p["formats"], list) or not p["formats"] or not all(isinstance(f, str) and f for f in p["formats"]):
        raise ProfileError(f"{source}: formats must list at least one file type, like \"pes\"")
    if not isinstance(p["hoops"], list) or not p["hoops"] or not all(
            isinstance(h, dict) and {"id", "width_mm", "height_mm"} <= h.keys() for h in p["hoops"]):
        raise ProfileError(f"{source}: each hoop needs id, width_mm, height_mm")
    for h in p["hoops"]:
        if not all(_positive(h[k]) for k in ("width_mm", "height_mm")):
            raise ProfileError(f"{source}: hoop {h['id']}: width_mm and height_mm must be numbers above 0")
    positions = [check_positions(h, source) if "positions" in h else None for h in p["hoops"]]
    for k in ("max_stitch_mm", "max_stitches", "max_colors", "speed_spm"):
        if p.get(k) is not None and not _positive(p[k]):
            raise ProfileError(f"{source}: {k} must be a number above 0, or null for no limit")
    return {
        "brand": "",
        "needles": 1,
        "max_stitch_mm": None,
        "max_stitches": None,
        "max_colors": None,
        "speed_spm": None,
        "notes": "",
        **p,
        "hoops": [{"name": h["id"], **h, **({"positions": found} if found else {})}
                  for h, found in zip(p["hoops"], positions)],
    }


def list_machines() -> list[dict[str, Any]]:
    """Built-ins plus user profiles; a user profile with a built-in's id replaces it."""
    by_id = {m["id"]: _validate(m, m["id"]) | {"builtin": True} for m in BUILTIN_MACHINES}
    d = data_dir() / "machines"
    if d.is_dir():
        for f in sorted(d.glob("*.json")):
            try:
                # utf-8-sig: Notepad may save a byte-order mark at the start.
                p = _validate(json.loads(f.read_text(encoding="utf-8-sig")), f.name)
            except (OSError, ValueError, TypeError, AttributeError, ProfileError):
                continue  # a broken user file shouldn't hide the others
            by_id[p["id"]] = p | {"builtin": False}
    return list(by_id.values())


def get_machine(machine_id: str) -> dict[str, Any]:
    for m in list_machines():
        if m["id"] == machine_id:
            return m
    raise ProfileError(f"Unknown machine: {machine_id}")


def get_hoop(machine: dict[str, Any], hoop_id: str | None) -> dict[str, Any]:
    if hoop_id is None:
        return machine["hoops"][0]
    for h in machine["hoops"]:
        if h["id"] == hoop_id:
            return h
    raise ProfileError(f"{machine['name']} has no hoop {hoop_id}")
