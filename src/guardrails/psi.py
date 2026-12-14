"""Population Stability Index (PSI) and small helpers for comparing category mixes."""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping

# A share of exactly zero would make log() undefined. Flooring at a small value
# keeps PSI finite while still producing a large contribution for a vanished category.
SHARE_FLOOR = 1e-4


def psi(expected: Mapping[str, float], actual: Mapping[str, float], floor: float = SHARE_FLOOR) -> float:
    """Population Stability Index between two category mixes.

    PSI = sum over categories of (actual - expected) * ln(actual / expected).
    It is 0 for identical mixes and grows as the mixes diverge.

    Args:
        expected: Baseline share per category (values sum to ~1).
        actual: Current share per category (values sum to ~1).
        floor: Minimum share used for categories missing from either side.
    """
    total = 0.0
    for category in set(expected) | set(actual):
        e = max(expected.get(category, 0.0), floor)
        a = max(actual.get(category, 0.0), floor)
        total += (a - e) * math.log(a / e)
    return total


def average_mix(mixes: Iterable[Mapping[str, float]]) -> dict[str, float]:
    """Average several category mixes into one baseline mix."""
    mixes = list(mixes)
    if not mixes:
        return {}
    categories = set().union(*mixes)
    return {c: sum(m.get(c, 0.0) for m in mixes) / len(mixes) for c in categories}


def biggest_movers(expected: Mapping[str, float], actual: Mapping[str, float], top: int = 2) -> list[tuple[str, float, float]]:
    """Return the categories whose share moved the most, as (category, before, after)."""
    categories = set(expected) | set(actual)
    moves = [(c, expected.get(c, 0.0), actual.get(c, 0.0)) for c in categories]
    moves.sort(key=lambda m: abs(m[2] - m[1]), reverse=True)
    return moves[:top]
