"""Population Stability Index (PSI).

PSI measures how much a live distribution has shifted from a reference
(training-time) distribution. Standard interpretation thresholds:

- PSI < 0.1        : no significant change
- 0.1 <= PSI <= 0.25 : moderate shift, worth watching
- PSI > 0.25       : significant drift

PSI = sum_i (actual_i - expected_i) * ln(actual_i / expected_i)

which equals KL(actual || expected) + KL(expected || actual), hence PSI >= 0
with equality iff the distributions are identical.
"""

from collections.abc import Mapping, Sequence
from typing import Any

import numpy as np
from numpy.typing import NDArray

PSI_MODERATE_THRESHOLD = 0.1
PSI_DRIFT_THRESHOLD = 0.25

# Smoothing floor for empty bins so ln() never sees zero.
_EPSILON = 1e-4


def build_reference(values: NDArray[np.float64], n_bins: int = 10) -> dict[str, list[float]]:
    """Summarize a training feature column as quantile bin edges + proportions.

    Stored on the model row at training time; the drift job later bins live
    values into the same edges and compares proportions.
    """
    values = np.asarray(values, dtype=np.float64)
    if values.size == 0:
        raise ValueError("cannot build a reference distribution from no values")
    quantiles = np.linspace(0.0, 1.0, n_bins + 1)
    edges = np.unique(np.quantile(values, quantiles))
    if edges.size < 2:  # constant feature: one degenerate bin
        edges = np.array([edges[0] - 0.5, edges[0] + 0.5])
    counts, _ = np.histogram(values, bins=edges)
    proportions = counts / counts.sum()
    return {"bin_edges": edges.tolist(), "proportions": proportions.tolist()}


def psi_from_proportions(
    expected: Sequence[float] | NDArray[np.float64],
    actual: Sequence[float] | NDArray[np.float64],
) -> float:
    """PSI between two proportion vectors over the same bins."""
    e = np.asarray(expected, dtype=np.float64)
    a = np.asarray(actual, dtype=np.float64)
    if e.shape != a.shape:
        raise ValueError(f"proportion vectors differ in shape: {e.shape} vs {a.shape}")
    e = np.clip(e, _EPSILON, None)
    a = np.clip(a, _EPSILON, None)
    e = e / e.sum()
    a = a / a.sum()
    return float(np.sum((a - e) * np.log(a / e)))


def compute_feature_psi(reference: Mapping[str, Any], live_values: NDArray[np.float64]) -> float:
    """PSI of live feature values against a stored reference distribution.

    Live values outside the reference range are clipped into the edge bins —
    mass moving past the edges still shows up as drift in the outermost bin.
    """
    edges = np.asarray(reference["bin_edges"], dtype=np.float64)
    expected = np.asarray(reference["proportions"], dtype=np.float64)
    values = np.asarray(live_values, dtype=np.float64)
    if values.size == 0:
        raise ValueError("cannot compute PSI on no live values")
    clipped = np.clip(values, edges[0], edges[-1])
    counts, _ = np.histogram(clipped, bins=edges)
    return psi_from_proportions(expected, counts / counts.sum())


def is_drifted(psi_score: float, threshold: float = PSI_DRIFT_THRESHOLD) -> bool:
    return psi_score > threshold
