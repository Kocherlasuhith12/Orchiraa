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


class PlanInvalid(AppError):
    status_code = 502
    code = "plan_invalid"
    message = "The planner returned an invalid plan."


class SupervisorInvalid(AppError):
    status_code = 502
    code = "supervisor_decision_invalid"
    message = "The supervisor returned an invalid decision."


class VerificationInvalid(AppError):
    status_code = 502
    code = "verification_output_invalid"
    message = "The verification assessment was invalid."


class ReportInvalid(AppError):
    status_code = 502
    code = "report_output_invalid"
    message = "The report failed validation."


class TransitionInvalid(AppError):
    status_code = 502
    code = "workflow_transition_invalid"
    message = "The proposed workflow transition is unavailable."


class RevisionExhausted(AppError):
    status_code = 422
    code = "workflow_revision_exhausted"
    message = "A task still requires revision after its allowance was used."


class AnalystInvalid(AppError):
    status_code = 502
    code = "analyst_output_invalid"
    message = "The analyst returned an invalid finding."


class BudgetExceeded(AppError):
    status_code = 422
    code = "workflow_budget_exceeded"
    message = "The requested workflow exceeds its execution budget."


class ContextLimit(AppError):
    status_code = 422
    code = "workflow_context_exceeded"
    message = "Required context exceeds the workflow input limit."


class WorkflowTimeout(AppError):
    status_code = 504
    code = "workflow_timeout"
    message = "The workflow exceeded its total deadline."


class InvalidState(AppError):
    code = "workflow_state_invalid"
    message = "The workflow state failed consistency checks."


class Incomplete(AppError):
    status_code = 422
    code = "workflow_incomplete"
    message = "The analyst reported unmet completion criteria."


class RunNotFound(AppError):
    status_code = 404
    code = "run_not_found"
    message = "No saved run has this ID."


class RunLimit(AppError):
    status_code = 409
    code = "run_limit_reached"
    message = "Another run is still using the model."


class RunInterrupted(AppError):
    code = "run_interrupted"
    message = "The backend stopped before this run finished."


class TooManyAttempts(AppError):
    status_code = 429
    code = "too_many_attempts"
    message = "Too many wrong tokens. Wait before trying again."

    def __init__(self, retry_after: int):
        self.retry_after = retry_after


class InvalidToken(AppError):
    status_code = 401
    code = "invalid_token"
    message = "The access token is not correct."


class ProviderFailure(AppError):
    status_code = 502
    code = "provider_failure"
    message = "The model provider returned an invalid or unsuccessful response."
