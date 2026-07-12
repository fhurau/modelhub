"""Property-based tests (Hypothesis) for the PSI implementation.

Core properties, not hand-picked examples:
- PSI of a distribution against itself is ~0
- PSI is always non-negative
- PSI is symmetric
- PSI grows as distributions diverge
"""

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from modelhub.monitoring.psi import (
    PSI_DRIFT_THRESHOLD,
    build_reference,
    compute_feature_psi,
    is_drifted,
    psi_from_proportions,
)


@st.composite
def proportion_pairs(draw: st.DrawFn) -> tuple[list[float], list[float]]:
    """Two positive weight vectors over the same bins (normalization is psi's job)."""
    n_bins = draw(st.integers(min_value=2, max_value=20))
    weights = st.lists(
        st.floats(min_value=0.0, max_value=1e6, allow_nan=False),
        min_size=n_bins,
        max_size=n_bins,
    ).filter(lambda w: sum(w) > 0)
    return draw(weights), draw(weights)


@given(proportion_pairs())
def test_psi_is_non_negative(pair: tuple[list[float], list[float]]) -> None:
    expected, actual = pair
    assert psi_from_proportions(expected, actual) >= 0.0


@given(proportion_pairs())
def test_psi_is_symmetric(pair: tuple[list[float], list[float]]) -> None:
    expected, actual = pair
    assert psi_from_proportions(expected, actual) == pytest.approx(
        psi_from_proportions(actual, expected)
    )


@given(proportion_pairs())
def test_psi_of_identical_distributions_is_zero(pair: tuple[list[float], list[float]]) -> None:
    expected, _ = pair
    assert psi_from_proportions(expected, expected) == pytest.approx(0.0, abs=1e-9)


@settings(deadline=None)
@given(st.integers(min_value=0, max_value=2**32 - 1))
def test_reference_against_its_own_samples_is_near_zero(seed: int) -> None:
    rng = np.random.default_rng(seed)
    values = rng.normal(0.0, 1.0, size=5_000)
    reference = build_reference(values)
    # Fresh draw from the SAME distribution: PSI must stay well below the alert zone.
    fresh = rng.normal(0.0, 1.0, size=5_000)
    assert compute_feature_psi(reference, fresh) < 0.1


def test_psi_increases_as_distributions_diverge() -> None:
    rng = np.random.default_rng(42)
    reference = build_reference(rng.normal(0.0, 1.0, size=20_000))
    scores = [
        compute_feature_psi(reference, rng.normal(shift, 1.0, size=20_000))
        for shift in (0.0, 0.5, 1.0, 2.0)
    ]
    assert scores == sorted(scores), f"PSI not monotone under growing shift: {scores}"
    assert scores[0] < 0.1  # no shift: no drift
    assert scores[-1] > PSI_DRIFT_THRESHOLD  # 2-sigma shift: unambiguous drift


def test_shifted_distribution_flags_drift() -> None:
    rng = np.random.default_rng(7)
    reference = build_reference(rng.gamma(4.0, 5.0, size=10_000))
    shifted = rng.gamma(4.0, 5.0, size=10_000) + 15.0
    assert is_drifted(compute_feature_psi(reference, shifted))


def test_build_reference_proportions_sum_to_one() -> None:
    rng = np.random.default_rng(1)
    ref = build_reference(rng.exponential(2.0, size=1_000))
    assert sum(ref["proportions"]) == pytest.approx(1.0)
    assert ref["bin_edges"] == sorted(ref["bin_edges"])


def test_build_reference_handles_constant_feature() -> None:
    ref = build_reference(np.full(100, 3.0))
    assert sum(ref["proportions"]) == pytest.approx(1.0)
    # a constant live stream at the same value shows no drift
    assert compute_feature_psi(ref, np.full(500, 3.0)) == pytest.approx(0.0, abs=1e-6)


def test_empty_inputs_rejected() -> None:
    with pytest.raises(ValueError):
        build_reference(np.array([]))
    ref = build_reference(np.arange(100, dtype=np.float64))
    with pytest.raises(ValueError):
        compute_feature_psi(ref, np.array([]))
    with pytest.raises(ValueError):
        psi_from_proportions([0.5, 0.5], [0.3, 0.3, 0.4])
