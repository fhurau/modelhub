"""Synthetic recipe-recommendation dataset.

Fully synthetic: user behaviour features + candidate recipe features, with a
relevance score derived from a noisy nonlinear ground-truth function. The
`shift` parameter shifts the user-feature distributions and is used to
simulate input drift in demos and tests.
"""

import argparse
import csv
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

from modelhub.features import FEATURE_NAMES


def generate_dataset(
    n_samples: int = 20_000, seed: int = 42, shift: float = 0.0
) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    """Return (X, y): feature matrix in FEATURE_NAMES order and relevance scores in [0, 1]."""
    rng = np.random.default_rng(seed)

    user_avg_session_min = rng.gamma(shape=4.0, scale=5.0, size=n_samples) + shift * 10.0
    user_recipes_per_week = rng.poisson(lam=6.0, size=n_samples).astype(np.float64) + shift * 4.0
    user_cuisine_match = np.clip(rng.beta(2.5, 2.5, size=n_samples) + shift * 0.3, 0.0, 1.0)

    recipe_num_ingredients = rng.integers(3, 25, size=n_samples).astype(np.float64)
    recipe_prep_minutes = rng.gamma(shape=3.0, scale=12.0, size=n_samples)
    recipe_popularity = rng.beta(2.0, 5.0, size=n_samples)

    X = np.column_stack(
        [
            user_avg_session_min,
            user_recipes_per_week,
            user_cuisine_match,
            recipe_num_ingredients,
            recipe_prep_minutes,
            recipe_popularity,
        ]
    )

    # Ground truth: engaged users who match the cuisine like popular, quick recipes.
    logit = (
        0.04 * user_avg_session_min
        + 0.10 * user_recipes_per_week
        + 2.0 * user_cuisine_match
        + 3.0 * recipe_popularity
        - 0.015 * recipe_prep_minutes
        - 0.03 * recipe_num_ingredients
        + 1.5 * user_cuisine_match * recipe_popularity  # interaction term
        - 2.0
        + rng.normal(0.0, 0.35, size=n_samples)
    )
    y = 1.0 / (1.0 + np.exp(-logit))
    return X, y


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--n-samples", type=int, default=20_000)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--shift", type=float, default=0.0)
    parser.add_argument("--out", type=Path, default=Path("data/synthetic_recipes.csv"))
    args = parser.parse_args()

    X, y = generate_dataset(args.n_samples, args.seed, args.shift)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow([*FEATURE_NAMES, "relevance"])
        for row, target in zip(X, y, strict=True):
            writer.writerow([*row.tolist(), target])
    print(f"wrote {args.n_samples} rows to {args.out}")


if __name__ == "__main__":
    main()
