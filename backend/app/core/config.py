from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import AnyHttpUrl, SecretStr, model_validator, Field, StringConstraints, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def local_destination(url: AnyHttpUrl) -> bool:
    """Model servers must run on this machine. host.docker.internal is the container runtime's name for it."""
    return (url.host in {"localhost", "127.0.0.1", "[::1]", "host.docker.internal"}
            and not (url.username or url.password or url.query or url.fragment))


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="ORCHIRAA_", env_file=".env", env_file_encoding="utf-8",
        dotenv_filtering="match_prefix", extra="forbid", hide_input_in_errors=True,
    )

    provider: Literal["ollama", "openai_compatible"] = "ollama"
    model: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    ollama_url: AnyHttpUrl = AnyHttpUrl("http://127.0.0.1:11434")
    # A local server with the OpenAI chat completions API, such as LM Studio, llama.cpp or vLLM.
    openai_url: AnyHttpUrl = AnyHttpUrl("http://127.0.0.1:1234/v1")
    openai_api_key: SecretStr | None = None
    timeout_seconds: float = Field(default=120, gt=0, le=600)
    max_generation_tokens: int = Field(default=1024, ge=1, le=32768)
    thinking_mode: Literal["auto", "on", "off"] = "auto"
    upload_timeout_seconds: float = Field(default=10, gt=0, le=60)
    max_body_bytes: int = Field(default=32768, ge=64, le=1048576)
    cors_origins: list[str] = Field(default_factory=list)
    supervisor_max_tasks: int = Field(default=3, ge=1, le=8)
    supervisor_max_model_calls: int = Field(default=27, ge=1, le=128)
    supervisor_max_steps: int = Field(default=32, ge=1, le=129)
    supervisor_max_revisions_per_task: int = Field(default=1, ge=0, le=3)
    supervisor_timeout_seconds: float = Field(default=600, gt=0, le=1800)
    supervisor_max_context_chars: int = Field(default=16000, ge=2048, le=64000)
    workflow_max_tasks: int = Field(default=5, ge=1, le=16)
    workflow_max_model_calls: int = Field(default=6, ge=2, le=17)
    workflow_timeout_seconds: float = Field(default=300, gt=0, le=1800)
    workflow_max_context_chars: int = Field(default=12000, ge=2048, le=32000)

    research_max_tasks: int = Field(default=2, ge=1, le=4)
    research_max_model_calls: int = Field(default=24, ge=1, le=64)
    research_max_tool_calls: int = Field(default=6, ge=1, le=24)
    research_max_tool_calls_per_task: int = Field(default=3, ge=1, le=3)
    research_max_steps: int = Field(default=48, ge=1, le=96)
    research_timeout_seconds: float = Field(default=600, gt=0, le=1800)
    research_tool_timeout_seconds: float = Field(default=15, gt=0, le=60)
    research_max_evidence_records: int = Field(default=12, ge=1, le=24)
    research_max_context_chars: int = Field(default=24000, ge=4096, le=64000)
    research_max_revisions: int = Field(default=1, ge=0, le=2)
    # The final report is the longest answer a run writes, so its model call gets its own limit. The run's
    # deadline still applies. If the call fails, the run publishes its checked findings as the report instead.
    research_report_timeout_seconds: float = Field(default=300, gt=0, le=1800)
    # A research objective that is only arithmetic, such as "what is 2 + 3", goes straight to the calculator
    # with no model calls. Off: every objective runs the full workflow.
    research_quick_answers: bool = True
    search_provider: Literal["disabled", "brave"] = "disabled"
    brave_api_key: SecretStr | None = None

    api_token: SecretStr | None = None
    session_hours: int = Field(default=12, ge=1, le=168)
    rate_limit_per_minute: int = Field(default=120, ge=10, le=10000)
    sign_in_attempts: int = Field(default=5, ge=1, le=100)
    sign_in_window_minutes: int = Field(default=15, ge=1, le=1440)
    allowed_hosts: list[str] = Field(default_factory=lambda: ["127.0.0.1", "localhost", "::1"])
    # development serves the API docs to anyone who can reach the port. production hides them by default.
    environment: Literal["development", "production"] = "development"
    # public, admin (signed-in administrators only) or off. Unset follows the environment.
    api_docs: Literal["public", "admin", "off"] | None = None
    audit_max_events: int = Field(default=10000, ge=100, le=1000000)
    # On: anyone who can reach the API may create an account with an email address. The first account becomes
    # an administrator; later ones get registration_role. Off: only administrators create accounts.
    self_registration: bool = True
    registration_role: Literal["viewer", "operator"] = "operator"
    # Runs, direct model calls and uploads each non-admin account may start in a rolling hour. 0 means no limit.
    # Counted in memory, so a restart resets it. Set it for a public demo, where visitors share one local model.
    visitor_runs_per_hour: int = Field(default=0, ge=0, le=1000)
    # How long a run waits for an operator to approve its tool calls. The wait holds the run's model slot.
    approval_timeout_seconds: float = Field(default=900, gt=0, le=86400)

    # OTLP over HTTP, for example http://127.0.0.1:4318. Unset means no telemetry leaves the process.
    otel_endpoint: AnyHttpUrl | None = None

    # An embedding model on the same provider, such as nomic-embed-text. Unset turns documents and run memory off.
    embed_model: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)] | None = None
    knowledge_max_upload_bytes: int = Field(default=2097152, ge=1024, le=8388608)
    knowledge_max_documents: int = Field(default=200, ge=1, le=2000)
    knowledge_max_chunks: int = Field(default=4000, ge=1, le=20000)
    knowledge_min_score: float = Field(default=0.3, ge=0, le=1)
    memory_enabled: bool = True

    database_path: Path = Path("data/orchiraa.db")
    model_max_active: int = Field(default=1, ge=1, le=4)
    runs_max_saved: int = Field(default=100, ge=1, le=1000)

    @model_validator(mode="after")
    def research_capacity(self):
        n = self.research_max_tasks
        calls = 2 + n * (5 + 2 * self.research_max_revisions)
        if (self.research_max_model_calls < calls or self.research_max_steps < calls + n + 1
                or min(self.research_max_tool_calls, self.research_max_evidence_records) < n):
            raise ValueError("Research limits must cover mandatory work and permitted revisions")
        return self

    @field_validator("api_token")
    @classmethod
    def strong_token(cls, value: SecretStr | None) -> SecretStr | None:
        token = value.get_secret_value() if value else ""
        if value is not None and not (32 <= len(token) <= 256 and token.isascii() and token.isprintable()
                                      and " " not in token):
            raise ValueError("Use an API token of 32 to 256 printable ASCII characters without spaces")
        return value

    @field_validator("allowed_hosts")
    @classmethod
    def host_names(cls, values: list[str]) -> list[str]:
        names = [value.strip().lower().strip("[]") for value in values]
        if not names or any(not name or "*" in name or "/" in name for name in names):
            raise ValueError("List exact host names without ports or wildcards")
        return names

    @field_validator("ollama_url")
    @classmethod
    def local_server(cls, value: AnyHttpUrl) -> AnyHttpUrl:
        if not local_destination(value) or value.path not in {None, "/"}:
            raise ValueError("Use a loopback or host.docker.internal Ollama origin")
        return value

    @field_validator("openai_url")
    @classmethod
    def local_compatible_server(cls, value: AnyHttpUrl) -> AnyHttpUrl:
        # A path is allowed, because these servers serve the API under /v1.
        if not local_destination(value):
            raise ValueError("Use a loopback or host.docker.internal URL for the OpenAI-compatible server")
        return value

    @field_validator("otel_endpoint", "embed_model", "api_docs", mode="before")
    @classmethod
    def empty_means_off(cls, value):
        # Compose passes an unset variable as an empty string.
        return None if value == "" else value

    @field_validator("otel_endpoint")
    @classmethod
    def local_collector(cls, value: AnyHttpUrl | None) -> AnyHttpUrl | None:
        # Traces stay on this machine: a local collector, or the compose service named jaeger.
        if value is not None and (value.path not in {None, "/"} or not (
                local_destination(value) or (value.host == "jaeger" and not (value.username or value.password
                                                                              or value.query or value.fragment)))):
            raise ValueError("Use a loopback, host.docker.internal or jaeger origin for the OTLP endpoint")
        return value

    @property
    def docs_mode(self) -> str:
        if self.api_docs is not None:
            return self.api_docs
        return "public" if self.environment == "development" else "off"

    @model_validator(mode="after")
    def production_docs_are_private(self):
        if self.environment == "production" and self.api_docs == "public":
            raise ValueError("ORCHIRAA_API_DOCS=public is refused in production. Use admin or off")
        return self

    @model_validator(mode="after")
    def thinking_needs_ollama(self):
        # The OpenAI API can only turn thinking off (reasoning_effort none). Refuse "on" rather than ignore it.
        if self.provider != "ollama" and self.thinking_mode == "on":
            raise ValueError("ORCHIRAA_THINKING_MODE=on requires the ollama provider")
        return self

    @field_validator("cors_origins")
    @classmethod
    def exact_origins(cls, values: list[str]) -> list[str]:
        for origin in values:
            try:
                url = urlsplit(origin)
                _ = url.port
            except ValueError:
                raise ValueError("Invalid CORS origin or port") from None
            if (
                url.scheme not in {"http", "https"} or not url.hostname or "*" in origin
                or url.username is not None or url.password is not None
                or origin != f"{url.scheme}://{url.netloc}"
            ):
                raise ValueError("CORS entries must be exact HTTP(S) origins")
        return values
