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
    message = "The model is answering another question. Try again in a few minutes."


class RunQuota(AppError):
    status_code = 429
    code = "run_quota_reached"
    message = "You have used this hour's questions. Try again later."

    def __init__(self, retry_after: int):
        self.retry_after = retry_after
        minutes = max(1, -(-retry_after // 60))
        self.message = f"You have used this hour's questions. Try again in {minutes} minute{'s' * (minutes > 1)}."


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


class KnowledgeError(AppError):
    """Document and memory failures. The message stays generic; the code says what went wrong."""

    MESSAGES = {
        "knowledge_disabled": (503, "Documents are off. Set ORCHIRAA_EMBED_MODEL to turn them on."),
        "embedding_model_missing": (503, "The configured embedding model is not installed."),
        "document_unreadable": (422, "The document could not be read as UTF-8 text or a text PDF."),
        "document_empty": (422, "The document contains no text."),
        "document_too_long": (422, "The document has more text than one upload allows."),
        "knowledge_capacity_reached": (409, "The document store is full. Delete documents first."),
        "document_not_found": (404, "No document has this ID."),
    }

    def __init__(self, code: str):
        self.code = code
        self.status_code, self.message = self.MESSAGES[code]


class AuthError(AppError):
    MESSAGES = {
        "forbidden": (403, "Your role does not allow this action."),
        "invalid_credentials": (401, "The email or password is not correct."),
        "username_taken": (409, "Another account already uses this email address."),
        "user_not_found": (404, "No account has this ID."),
        "weak_password": (422, "Use a password of 12 to 256 characters that differs from the email address."),
    }

    def __init__(self, code: str):
        self.code = code
        self.status_code, self.message = self.MESSAGES[code]


class StudioError(AppError):
    """Templates, agent guidance, approvals and self sign-up."""

    MESSAGES = {
        "template_not_found": (404, "No workflow template has this ID."),
        "template_name_taken": (409, "Another workflow template already uses this name."),
        "template_tools_invalid": (422, "A workflow template names a tool this backend does not have."),
        "agent_not_found": (404, "No agent has this name."),
        "tool_not_found": (404, "No research tool has this name."),
        "approval_not_found": (404, "No approval request has this ID."),
        "approval_not_pending": (409, "This approval request was already decided."),
        "approval_rejected": (409, "An operator rejected the run's tool calls."),
        "approval_expired": (408, "No operator decided on the run's tool calls in time."),
        "no_tools_available": (409, "Every research tool is off or needs setup. Turn one on in the Tool registry."),
        "registration_disabled": (403, "Self sign-up is off. Ask an administrator for an account."),
    }

    def __init__(self, code: str):
        self.code = code
        self.status_code, self.message = self.MESSAGES[code]


class ProviderFailure(AppError):
    status_code = 502
    code = "provider_failure"
    message = "The model provider returned an invalid or unsuccessful response."
