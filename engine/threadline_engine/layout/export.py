"""Saving a layout for a machine, the export preview and splitting across hoopings."""

from __future__ import annotations

import unicodedata
from pathlib import Path
from typing import Any

import pyembroidery as pe

from .. import design, fabrics, profiles, quality, split
from ..prepare import Options, prepare, write_settings
from .model import LayoutError
from .render import _names, render


# ---------------------------------------------------------------- splitting across hoopings

MAX_LABEL = profiles.MAX_POSITION_TEXT  # a position's name in a file name
_UNSAFE = set('\\/:*?"<>|')  # not allowed in file names on some computer


def _positions(hoop: dict[str, Any]) -> list[dict[str, Any]] | None:
    """The positions of the hoop the app sent (checked again here), or None."""
    if not isinstance(hoop, dict) or hoop.get("positions") is None:
        return None
    try:
        return profiles.check_positions(hoop)
    except profiles.ProfileError as exc:
        raise split.SplitError(str(exc)) from exc


def _plan(layout: dict[str, Any], hoop: dict[str, Any], overlap_mm: float):
    positions = _positions(hoop)
    return split.plan(render(layout).pattern, float(hoop["width_mm"]), float(hoop["height_mm"]), overlap_mm, positions)


def split_plan(layout: dict[str, Any], hoop: dict[str, Any], overlap_mm: float = 10.0) -> dict[str, Any]:
    """How a design too big for the hoop would be split: the hoopings and their alignment marks,
    or, for a hoop with positions, the part each position sews and its file's label."""
    return _summary(*_plan(layout, hoop, overlap_mm))


def _summary(blocks, sections, grid, bounds) -> dict[str, Any]:
    out = split.summary(blocks, sections, grid, bounds)
    if out.get("positions"):
        for entry, label in zip(out["sections"], _position_labels([s.name for s in sections])):
            entry["label"] = label
    return out


def _position_labels(names: list[str]) -> list[str]:
    """Position names as parts of file names. A name comes from a profile, which anyone can edit,
    so: no folder separators, characters a computer refuses or hidden control characters; no
    leading or trailing dots or spaces; never a Windows device name; at most MAX_LABEL long; and
    names that come out the same (capitals don't count on every computer) get a number."""
    out: list[str] = []
    taken: set[str] = set()
    for k, name in enumerate(names, 1):
        label = "".join("_" if c in _UNSAFE or unicodedata.category(c)[0] == "C" else c for c in name)
        label = " ".join(label.split()).strip(". ")[:MAX_LABEL].rstrip(". ") or f"Position {k}"
        if label.split(".")[0].strip().upper() in design.RESERVED_NAMES:
            label = f"_{label}"
        base, n = label, 1
        while unicodedata.normalize("NFC", label).casefold() in taken:
            n += 1
            label = f"{base} {n}"
        taken.add(unicodedata.normalize("NFC", label).casefold())
        out.append(label)
    return out


def export_split(layout: dict[str, Any], dest: str, hoop: dict[str, Any], overlap_mm: float = 10.0,
                 options: dict[str, Any] | None = None) -> dict[str, Any]:
    """Save one file per hooping: "name 1 of 4.pes", "name 2 of 4.pes", …; for a hoop with
    positions, one per position: "name (Top).pes", …, each framed to keep its place
    (split.keep_place)."""
    d = Path(dest).resolve()
    ext = design._ext(d)
    blocks, sections, grid, bounds = _plan(layout, hoop, overlap_mm)
    positions = any(s.reach is not None for s in sections)
    opts = Options.from_dict(options)
    stops = 0
    n = len(sections)
    sources = {Path(it["path"]).resolve() for it in layout.get("items") or [] if it.get("path")}
    labels = _position_labels([s.name for s in sections]) if positions else []

    def names(stem: str) -> list[Path]:
        if positions:
            return [d.with_name(f"{stem} ({label}){d.suffix}") for label in labels]
        return [d.with_name(f"{stem} {sec.index + 1} of {n}{d.suffix}") for sec in sections]

    # Never replace files from an earlier split: "name (1) 1 of 3.pes" etc. instead.
    stem, k = d.stem, 0
    while any(p.exists() for p in names(stem)):
        k += 1
        stem = f"{d.stem} ({k})"
    files = names(stem)
    if sources.intersection(files):
        raise LayoutError("Choose a different file name: saving over an original design isn't allowed")
    # Every part is made, and a position's checked, before any file is written.
    made = []
    for sec in sections:
        # A position's part stays inside its field: lock stitches added for cutting turn inward there.
        pattern, report = prepare(split.section_pattern(blocks, sec), opts, ext, keep_within=sec.reach)
        if positions:
            split.keep_place(pattern, sec, ext)
        made.append(pattern)
        stops += report.get("stops_added", 0)
    for pattern, out in zip(made, files):
        design.write(pattern, out, write_settings(opts), keep_outline=positions)
    return {"paths": [str(p) for p in files], "stops_added": stops, **_summary(blocks, sections, grid, bounds)}


def _one_file_checks(pattern: pe.EmbPattern, opts: Options, warnings: list[dict]) -> list[dict]:
    """The export warnings for one file in a hoop with positions: a design bigger than every
    position can't be sewn from one file, so say so first (and not "turn it on the machine")."""
    if not opts.machine or any(w["code"] == "hoop_too_big" for w in warnings):
        return warnings
    hoop = profiles.get_hoop(profiles.get_machine(opts.machine), opts.hoop)
    if not hoop.get("positions"):
        return warnings
    info = design.summarize(pattern)["info"]  # the size the app judges by, to 0.1 mm
    w, h = info["width_mm"], info["height_mm"]
    fits = any((w <= p["width_mm"] + 1e-6 and h <= p["height_mm"] + 1e-6)
               or (h <= p["width_mm"] + 1e-6 and w <= p["height_mm"] + 1e-6) for p in hoop["positions"])
    if fits:
        return warnings
    message = (f"This design is {w:.1f} × {h:.1f} mm, bigger than any one position of the {hoop['name']} hoop, so "
               "one file can't sew all of it. Save it with Save for machine, which saves one file for each position, "
               "or make it smaller.")
    return [{"level": "warning", "code": "hoop_positions", "message": message},
            *(x for x in warnings if x["code"] != "hoop_rotate")]


def preview_export(layout: dict[str, Any], options: dict[str, Any] | None, ext: str | None) -> dict[str, Any]:
    r = render(layout)
    opts = Options.from_dict(options)
    pattern, report = prepare(r.pattern, opts, ext)
    report["warnings"] = _one_file_checks(pattern, opts, report["warnings"])
    # The quality checks belong in the last look before saving for the machine.
    report["warnings"] = report["warnings"] + quality.check(r.pattern, r.item_of, _names(r))["checks"]
    report["fabric_advice"] = fabrics.advice(layout.get("fabric"))
    return {**report, **design.summarize(pattern)}


def export(layout: dict[str, Any], dest: str, options: dict[str, Any] | None = None, keep_existing: bool = False) -> dict[str, Any]:
    """Save the design for a machine. `keep_existing`: never replace a file already there (save as
    "name (1).pes" instead), for batches such as one file per name."""
    d = Path(dest).resolve()
    if keep_existing:
        d = design._free_name(d)
    for it in layout.get("items") or []:
        if it.get("path") and Path(it["path"]).resolve() == d:
            raise LayoutError("Choose a different file name: saving over an original design isn't allowed")
    opts = Options.from_dict(options)
    pattern, report = prepare(render(layout).pattern, opts, design._ext(d))
    report["warnings"] = _one_file_checks(pattern, opts, report["warnings"])
    design.write(pattern, d, write_settings(opts))
    return {"path": str(d), **report}
