"""Offline evaluation metrics for a trained relevance model."""

import argparse
from pathlib import Path

import joblib
import numpy as np
from numpy.typing import NDArray
from scipy import stats
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score

from generate_synthetic_data import generate_dataset


def evaluate_model(
    model: object, X: NDArray[np.float64], y: NDArray[np.float64]
) -> dict[str, float]:
    """RMSE / MAE / R2 plus Spearman rank correlation (this is a ranking model)."""
    y_pred = model.predict(X)  # type: ignore[attr-defined]
    spearman = stats.spearmanr(y, y_pred).statistic
    return {
        "rmse": float(np.sqrt(mean_squared_error(y, y_pred))),
        "mae": float(mean_absolute_error(y, y_pred)),
        "r2": float(r2_score(y, y_pred)),
        "spearman_rank_corr": float(spearman),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("artifact", type=Path, help="path to a .joblib model artifact")
    parser.add_argument("--n-samples", type=int, default=5_000)
    parser.add_argument("--seed", type=int, default=7)
    args = parser.parse_args()

    model = joblib.load(args.artifact)
    X, y = generate_dataset(args.n_samples, seed=args.seed)
    metrics = evaluate_model(model, X, y)
    for key, value in metrics.items():
        print(f"{key}: {value:.4f}")


if __name__ == "__main__":
    main()
