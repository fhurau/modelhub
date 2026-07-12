"""Application exceptions, mapped to the API's `{detail, error_code}` error format."""


class ModelHubError(Exception):
    status_code = 500
    error_code = "internal_error"

    def __init__(self, detail: str) -> None:
        super().__init__(detail)
        self.detail = detail


class ModelNotFoundError(ModelHubError):
    status_code = 404
    error_code = "model_not_found"


class FeaturesNotFoundError(ModelHubError):
    status_code = 404
    error_code = "features_not_found"


class NoActiveModelError(ModelHubError):
    status_code = 503
    error_code = "no_active_model"


class InvalidTransitionError(ModelHubError):
    status_code = 409
    error_code = "invalid_transition"


class InvalidFeaturesError(ModelHubError):
    status_code = 422
    error_code = "invalid_features"


class UnauthorizedError(ModelHubError):
    status_code = 401
    error_code = "unauthorized"
