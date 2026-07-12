"""Single source of truth for the model's input feature vector.

Training and serving both import from here so the feature order can never
silently diverge between the two.
"""

USER_FEATURES: tuple[str, ...] = (
    "user_avg_session_min",
    "user_recipes_per_week",
    "user_cuisine_match",
)

RECIPE_FEATURES: tuple[str, ...] = (
    "recipe_num_ingredients",
    "recipe_prep_minutes",
    "recipe_popularity",
)

FEATURE_NAMES: tuple[str, ...] = USER_FEATURES + RECIPE_FEATURES


def assemble_feature_vector(features: dict[str, float]) -> list[float]:
    """Order a feature dict into the model's input vector; reject missing features."""
    from modelhub.core.exceptions import InvalidFeaturesError

    missing = [name for name in FEATURE_NAMES if name not in features]
    if missing:
        raise InvalidFeaturesError(f"missing required features: {', '.join(missing)}")
    return [float(features[name]) for name in FEATURE_NAMES]
