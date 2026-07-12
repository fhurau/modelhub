"""Offline training entrypoint.

Trains a simple gradient-boosted relevance model on synthetic data, evaluates
it, computes the per-feature reference distribution for drift detection,
writes the artifact to the local artifact volume, and registers the version
in the model registry with status `staging`.
"""

import argparse
import asyncio
import uuid
from datetime import UTC, datetime

import joblib
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.model_selection import train_test_split
from sqlalchemy import func, select

from evaluate import evaluate_model
from generate_synthetic_data import generate_dataset
from modelhub.config import get_settings
from modelhub.db.session import dispose_engine, session_scope
from modelhub.features import FEATURE_NAMES
from modelhub.models import ModelStatus, ModelVersion
from modelhub.monitoring.psi import build_reference

MODEL_NAME = "recipe-ranker"


async def register_model(
    name: str,
    artifact_uri: str,
    metrics: dict[str, float],
    reference_distribution: dict[str, dict[str, list[float]]],
) -> tuple[uuid.UUID, str]:
    async with session_scope() as session:
        n_existing = await session.scalar(
            select(func.count()).select_from(ModelVersion).where(ModelVersion.name == name)
        )
        version = f"v{(n_existing or 0) + 1}"
        row = ModelVersion(
            name=name,
            version=version,
            status=ModelStatus.STAGING,
            artifact_uri=artifact_uri,
            metrics=metrics,
            reference_distribution=reference_distribution,
            trained_at=datetime.now(UTC),
        )
        session.add(row)
        await session.flush()
        return row.id, version


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--n-samples", type=int, default=20_000)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument(
        "--shift",
        type=float,
        default=0.0,
        help="shift the training distribution (used to produce a deliberately different candidate model)",
    )
    args = parser.parse_args()

    settings = get_settings()

    print(f"generating {args.n_samples} synthetic samples (seed={args.seed}, shift={args.shift})")
    X, y = generate_dataset(args.n_samples, seed=args.seed, shift=args.shift)
    X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2, random_state=args.seed)

    print("training HistGradientBoostingRegressor")
    model = HistGradientBoostingRegressor(random_state=args.seed)
    model.fit(X_train, y_train)

    metrics = evaluate_model(model, X_test, y_test)
    print(f"evaluation: {metrics}")

    reference_distribution = {
        feature: build_reference(X_train[:, i]) for i, feature in enumerate(FEATURE_NAMES)
    }

    settings.artifact_dir.mkdir(parents=True, exist_ok=True)
    artifact_path = settings.artifact_dir / f"{MODEL_NAME}-{uuid.uuid4().hex[:8]}.joblib"
    joblib.dump(model, artifact_path)
    print(f"artifact written to {artifact_path}")

    async def _register() -> tuple[uuid.UUID, str]:
        try:
            return await register_model(
                MODEL_NAME, str(artifact_path), metrics, reference_distribution
            )
        finally:
            await dispose_engine()

    model_id, version = asyncio.run(_register())
    print(f"registered {MODEL_NAME} {version} (id={model_id}) with status=staging")


if __name__ == "__main__":
    main()
