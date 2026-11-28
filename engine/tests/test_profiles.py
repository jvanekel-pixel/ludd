"""Machine profiles: hoops with fixed positions (P8-C1) are checked field by field, with plain
errors, and schemas/machine.schema.json says the same."""

from __future__ import annotations

import copy
import json
import re
from pathlib import Path

import pytest

from threadline_engine import profiles
from threadline_engine.storage import data_dir

SCHEMA = json.loads((Path(__file__).resolve().parents[2] / "schemas" / "machine.schema.json").read_text(encoding="utf-8"))
_KEYWORDS = {"$schema", "$id", "title", "description", "type", "required", "properties", "items", "minItems",
             "maxItems", "enum", "minimum", "exclusiveMinimum", "pattern", "minLength", "maxLength"}


def _is(value, kind: str) -> bool:
    number = isinstance(value, (int, float)) and not isinstance(value, bool)
    return {"object": isinstance(value, dict), "array": isinstance(value, list), "string": isinstance(value, str),
            "number": number, "integer": number and float(value).is_integer(), "null": value is None}[kind]


def schema_problems(value, schema: dict, at: str = "$") -> list[str]:
    """A checker for the parts of JSON Schema the machine schema uses (no library for it here).
    It refuses a keyword it doesn't know, so the schema can't say something it can't check."""
    assert set(schema) <= _KEYWORDS, f"the checker doesn't know {set(schema) - _KEYWORDS}"
    kinds = schema.get("type")
    if kinds is not None and not any(_is(value, k) for k in (kinds if isinstance(kinds, list) else [kinds])):
        return [f"{at}: not {kinds}"]
    out = []
    if "enum" in schema and not any(value == e and isinstance(value, bool) == isinstance(e, bool) for e in schema["enum"]):
        out.append(f"{at}: not one of {schema['enum']}")
    if isinstance(value, str):
        if "pattern" in schema and not re.search(schema["pattern"], value):
            out.append(f"{at}: doesn't match {schema['pattern']}")
        if not schema.get("minLength", 0) <= len(value) <= schema.get("maxLength", 10**9):
            out.append(f"{at}: length")
    if _is(value, "number"):
        if "minimum" in schema and value < schema["minimum"]:
            out.append(f"{at}: below {schema['minimum']}")
        if "exclusiveMinimum" in schema and not value > schema["exclusiveMinimum"]:
            out.append(f"{at}: not above {schema['exclusiveMinimum']}")
    if isinstance(value, list):
        if not schema.get("minItems", 0) <= len(value) <= schema.get("maxItems", 10**9):
            out.append(f"{at}: {len(value)} items")
        for k, item in enumerate(value):
            out += schema_problems(item, schema.get("items", {}), f"{at}[{k}]")
    if isinstance(value, dict):
        out += [f"{at}: missing {k}" for k in schema.get("required", []) if k not in value]
        for k, sub in schema.get("properties", {}).items():
            if k in value:
                out += schema_problems(value[k], sub, f"{at}.{k}")
    return out


def position(i="a", name="Top", x=0, y=-36, w=100, h=100, **extra) -> dict:
    return {"id": i, "name": name, "x_mm": x, "y_mm": y, "width_mm": w, "height_mm": h, **extra}


def machine(positions) -> dict:
    return {"id": "mine", "name": "Mine", "formats": ["pes"], "cuts": "color_change",
            "hoops": [{"id": "multi", "name": "Multi", "width_mm": 100, "height_mm": 172, "positions": positions}]}


GOOD = [position(), position("c", "Bottom", y=36)]


def test_the_built_in_multi_position_hoop():
    """Brother's 4" x 6.75" hoop, as the spec gives it, with the check-your-sheet note naming it."""
    pe550d = profiles.get_machine("brother-pe550d")
    assert [h["id"] for h in pe550d["hoops"]] == ["4x4", "4x6.75-multi"]  # the 4" x 4" stays the first
    hoop = profiles.get_hoop(pe550d, "4x6.75-multi")
    assert hoop["name"] == '4" × 6.75" multi-position (10 × 17.2 cm)'
    assert (hoop["width_mm"], hoop["height_mm"]) == (100, 172)
    assert hoop["positions"] == [
        {"id": "a", "name": "Top", "x_mm": 0, "y_mm": -36, "width_mm": 100, "height_mm": 100, "rotate": 0},
        {"id": "b", "name": "Middle", "x_mm": 0, "y_mm": 0, "width_mm": 100, "height_mm": 100, "rotate": 0},
        {"id": "c", "name": "Bottom", "x_mm": 0, "y_mm": 36, "width_mm": 100, "height_mm": 100, "rotate": 0},
    ]
    assert hoop["name"] in pe550d["notes"] and "check against your hoop's sheet" in pe550d["notes"]
    assert "unverified until stitched" in pe550d["notes"]


@pytest.mark.parametrize("positions, said, schema_says", [
    ("Top", "positions must be a list", True),
    ([GOOD[0]], "two or more positions", True),
    ([None] * 9, "at most 8 positions", True),  # the count is checked first
    ([GOOD[0], "Bottom"], "position 2 needs", True),
    ([GOOD[0], {k: v for k, v in GOOD[1].items() if k != "x_mm"}], "needs id, name, x_mm", True),
    ([GOOD[0], position("c", y="3")], "y_mm must be a number", True),
    ([GOOD[0], position("c", x=True, y=36)], "x_mm must be a number", True),
    ([GOOD[0], position("c", y=None)], "y_mm must be a number", True),
    ([GOOD[0], position("c", x=float("nan"), y=36)], "x_mm must be a number", False),
    ([GOOD[0], position("c", y=float("inf"))], "y_mm must be a number", False),
    ([GOOD[0], position("c", y=36, w=0)], "width_mm and height_mm must be numbers above 0", True),
    ([GOOD[0], position("c", y=36, h=-5)], "width_mm and height_mm must be numbers above 0", True),
    ([GOOD[0], position("c", y=36, h="100")], "must be numbers", True),
    ([GOOD[0], position("c", y=36, rotate=90)], "rotate must be 0 or 180", True),
    ([GOOD[0], position("c", y=36, rotate="180")], "rotate must be 0 or 180", True),
    ([GOOD[0], position("c", y=36, rotate=True)], "rotate must be 0 or 180", True),
    ([GOOD[0], position("a", "Bottom", y=36)], "two positions have the id", False),
    ([GOOD[0], position("", y=36)], "id must be 1 to 40", True),
    ([GOOD[0], position(7, y=36)], "id must be 1 to 40", True),
    ([GOOD[0], position("c" * 41, y=36)], "id must be 1 to 40", True),
    ([GOOD[0], position("c", "", y=36)], "name must be 1 to 40", True),
    ([GOOD[0], position("c", "   ", y=36)], "name must be 1 to 40", True),
    ([GOOD[0], position("c", "N" * 41, y=36)], "name must be 1 to 40", True),
    ([GOOD[0], position("c", None, y=36)], "name must be 1 to 40", True),
    ([GOOD[0], position("c", y=37)], "reaches outside the hoop", False),
    ([GOOD[0], position("c", x=0.2, y=36)], "reaches outside the hoop", False),
    ([GOOD[0], position("c", y=36, w=101)], "reaches outside the hoop", False),
])
def test_positions_are_validated(positions, said, schema_says):
    with pytest.raises(profiles.ProfileError, match=re.escape(said)) as refused:
        profiles._validate(machine(positions), "mine.json")
    assert str(refused.value).startswith("mine.json: hoop multi")
    if schema_says:
        assert schema_problems(machine(positions), SCHEMA)
    # The same check is made on a hoop the app sends.
    with pytest.raises(profiles.ProfileError, match=re.escape(said)):
        profiles.check_positions(machine(positions)["hoops"][0])


def test_good_positions_get_their_turn_filled_in():
    for positions in (GOOD, [GOOD[0], position("c", "Bottom", y=36, rotate=180.0)],
                      [position("a", x=0, y=-36), position("c", "N" * 40, y=36)]):
        got = profiles._validate(machine(positions), "mine.json")["hoops"][0]["positions"]
        assert [p["rotate"] for p in got] == [int(p.get("rotate", 0)) for p in positions]
        assert not schema_problems(machine(positions), SCHEMA)
    # Hoops without positions are left exactly as they were.
    plain = profiles._validate({"id": "p", "name": "P", "formats": ["pes"], "cuts": "trim",
                                "hoops": [{"id": "h", "width_mm": 100, "height_mm": 100}]}, "p.json")
    assert "positions" not in plain["hoops"][0]


def test_a_profile_with_broken_positions_leaves_the_others_standing():
    folder = data_dir() / "machines"
    folder.mkdir(parents=True)
    bad = machine([position(rotate=45), GOOD[1]])
    (folder / "bad.json").write_text(json.dumps({**bad, "id": "bad"}), encoding="utf-8")
    (folder / "good.json").write_text(json.dumps({**machine(GOOD), "id": "good"}), encoding="utf-8")
    ids = [m["id"] for m in profiles.list_machines()]
    assert "good" in ids and "bad" not in ids and "brother-pe550d" in ids


def test_the_schema_accepts_the_built_in_profiles():
    assert [m["id"] for m in profiles.BUILTIN_MACHINES][0] == "brother-pe550d"
    for m in profiles.BUILTIN_MACHINES:
        assert schema_problems(copy.deepcopy(m), SCHEMA) == [], m["id"]
    for m in profiles.list_machines():
        assert schema_problems(m, SCHEMA) == [], m["id"]
    assert any(h.get("positions") for m in profiles.BUILTIN_MACHINES for h in m["hoops"])
    # The checker does see what's wrong, so passing means something.
    assert schema_problems(machine([position(rotate=90), GOOD[1]]), SCHEMA)
    assert schema_problems({**profiles.BUILTIN_MACHINES[0], "cuts": "never"}, SCHEMA)
