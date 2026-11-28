"""The faux-merrow patch edge: a satin sewn to look overlocked (P8-B4).

stitches.py hands a satin with `merrow` here: spacing() says how far apart its pairs are laid, and
satin() sews them.
"""

from __future__ import annotations

from typing import Sequence

from .paths import Point
from .stitches import DigitizeError, Rec, SatinParams


def spacing(params: SatinParams) -> float:
    """How far apart the patch edge's top stitches are, mm."""
    raise DigitizeError("not built yet")


def satin(pairs: Sequence[tuple[Point, Point]], params: SatinParams) -> tuple[list[Rec], list[str]]:
    """The patch edge's stitches and warnings, given matching points on its two edges."""
    raise DigitizeError("not built yet")
