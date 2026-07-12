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
