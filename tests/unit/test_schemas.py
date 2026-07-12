"""Request schema validation and feature-vector assembly."""

import pytest
from pydantic import ValidationError

from modelhub.core.exceptions import InvalidFeaturesError
from modelhub.features import FEATURE_NAMES, assemble_feature_vector
from modelhub.schemas.predict import PredictRequest


def full_features() -> dict[str, float]:
    return {name: 1.0 for name in FEATURE_NAMES}


def test_request_accepts_entity_ids() -> None:
    req = PredictRequest(user_id="u1", recipe_id="r1")
    assert req.user_features is None


def test_request_accepts_inline_features() -> None:
    features = full_features()
    req = PredictRequest(user_features=features, recipe_features=features)
    assert req.user_id is None


def test_request_rejects_missing_user_source() -> None:
    with pytest.raises(ValidationError, match="user_id or user_features"):
        PredictRequest(recipe_id="r1")


def test_request_rejects_missing_recipe_source() -> None:
    with pytest.raises(ValidationError, match="recipe_id or recipe_features"):
        PredictRequest(user_id="u1")


def test_assemble_vector_orders_features_canonically() -> None:
    features = {name: float(i) for i, name in enumerate(FEATURE_NAMES)}
    shuffled = dict(reversed(list(features.items())))
    assert assemble_feature_vector(shuffled) == [float(i) for i in range(len(FEATURE_NAMES))]


def test_assemble_vector_rejects_missing_features() -> None:
    features = full_features()
    features.pop(FEATURE_NAMES[0])
    with pytest.raises(InvalidFeaturesError, match=FEATURE_NAMES[0]):
        assemble_feature_vector(features)
