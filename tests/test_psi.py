"""Unit tests for the PSI helpers (no Spark needed)."""

import math

import pytest

from guardrails.checks.mix_shift import classify
from guardrails.psi import average_mix, biggest_movers, psi


def test_identical_mixes_have_zero_psi():
    mix = {"A": 0.5, "B": 0.3, "C": 0.2}
    assert psi(mix, mix) == pytest.approx(0.0)


def test_psi_matches_hand_calculation():
    expected = {"A": 0.5, "B": 0.5}
    actual = {"A": 0.6, "B": 0.4}
    by_hand = (0.6 - 0.5) * math.log(0.6 / 0.5) + (0.4 - 0.5) * math.log(0.4 / 0.5)
    assert psi(expected, actual) == pytest.approx(by_hand)


def test_vanished_category_produces_finite_large_psi():
    value = psi({"A": 0.7, "B": 0.3}, {"A": 1.0})
    assert math.isfinite(value) and value > 1.0


def test_average_mix_and_movers():
    baseline = average_mix([{"A": 0.4, "B": 0.6}, {"A": 0.6, "B": 0.4}])
    assert baseline == pytest.approx({"A": 0.5, "B": 0.5})
    assert biggest_movers({"A": 0.5, "B": 0.5}, {"A": 0.9, "B": 0.1}, top=1)[0][0] in {"A", "B"}


@pytest.mark.parametrize("value,expected", [(0.05, "PASS"), (0.15, "WARN"), (0.30, "BLOCK")])
def test_two_tier_classification(value, expected):
    assert classify(value, warn_threshold=0.10, block_threshold=0.25, severity="BLOCK") == expected
