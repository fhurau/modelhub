"""Per-request traffic split between the production model and an active canary."""

import random

from modelhub.models import Variant


class CanaryRouter:
    def __init__(self, canary_traffic_percent: float, rng: random.Random | None = None) -> None:
        if not 0.0 <= canary_traffic_percent <= 100.0:
            raise ValueError("canary_traffic_percent must be within [0, 100]")
        self._canary_fraction = canary_traffic_percent / 100.0
        self._rng = rng or random.Random()

    def choose(self, canary_available: bool) -> Variant:
        """Route to canary with the configured probability; production otherwise."""
        if canary_available and self._rng.random() < self._canary_fraction:
            return Variant.CANARY
        return Variant.PRODUCTION
