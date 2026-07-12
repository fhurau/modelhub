"""Statistical assertion that the observed traffic split matches the configured ratio."""

import random

import pytest

from modelhub.models import Variant
from modelhub.serving.canary_router import CanaryRouter

N = 100_000


def observed_canary_fraction(router: CanaryRouter, canary_available: bool = True) -> float:
    hits = sum(router.choose(canary_available) is Variant.CANARY for _ in range(N))
    return hits / N


@pytest.mark.parametrize("percent", [1.0, 10.0, 50.0, 90.0])
def test_split_matches_configured_ratio(percent: float) -> None:
    router = CanaryRouter(percent, rng=random.Random(1234))
    observed = observed_canary_fraction(router)
    expected = percent / 100.0
    # ~6 sigma tolerance for a binomial(N, p): far beyond any plausible flake,
    # tight enough to catch an inverted or off-by-10x split.
    sigma = (expected * (1 - expected) / N) ** 0.5
    assert abs(observed - expected) < 6 * sigma


def test_no_canary_means_all_production() -> None:
    router = CanaryRouter(50.0, rng=random.Random(1))
    assert observed_canary_fraction(router, canary_available=False) == 0.0


def test_zero_percent_never_routes_to_canary() -> None:
    router = CanaryRouter(0.0, rng=random.Random(2))
    assert observed_canary_fraction(router) == 0.0


def test_hundred_percent_always_routes_to_canary() -> None:
    router = CanaryRouter(100.0, rng=random.Random(3))
    assert observed_canary_fraction(router) == 1.0


@pytest.mark.parametrize("bad", [-0.1, 100.1])
def test_out_of_range_percent_rejected(bad: float) -> None:
    with pytest.raises(ValueError):
        CanaryRouter(bad)
