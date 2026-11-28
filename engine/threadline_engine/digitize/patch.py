"""Make a patch: a base and its edge, as ordinary shapes (P8-B5)."""

from __future__ import annotations

from typing import Any

from .stitches import DigitizeError


def build(shape: str = "circle", width_mm: float = 60.0, height_mm: float = 60.0, border_mm: float = 3.5,
          base: str = "fabric", outline: list | None = None) -> dict[str, Any]:
    """The patch's shapes in sewing order, and warnings: {objects, warnings}."""
    raise DigitizeError("not built yet")
