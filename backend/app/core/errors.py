class AppError(Exception):
    status_code = 500
    code = "internal_error"
    message = "The request could not be completed."


class ProviderUnavailable(AppError):
    status_code = 503
    code = "provider_unavailable"
    message = "The model provider is unavailable."


class ModelMissing(AppError):
    status_code = 503
    code = "model_missing"
    message = "The configured model is not installed."


class ProviderTimeout(AppError):
    status_code = 504
    code = "provider_timeout"
    message = "The model provider exceeded the time limit."


class ProviderFailure(AppError):
    status_code = 502
    code = "provider_failure"
    message = "The model provider returned an invalid or unsuccessful response."
