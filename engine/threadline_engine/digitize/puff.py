"""3D puff satin: a satin sewn over craft foam (P8-A3).

stitches.py hands a satin with `puff` here: spacing() says how far apart its pairs are laid, and
satin() sews them.
"""

from __future__ import annotations

from typing import Sequence

from .paths import Point
from .stitches import DigitizeError, Rec, SatinParams


def spacing(params: SatinParams) -> float:
    """How far apart a puff satin's top stitches are, mm."""
    raise DigitizeError("not built yet")


def satin(pairs: Sequence[tuple[Point, Point]], params: SatinParams) -> tuple[list[Rec], list[str]]:
    """A puff satin's stitches and warnings, given matching points on its two edges."""
    raise DigitizeError("not built yet")
