import httpx
import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.main import create_app


def test_environment_overrides_dotenv(tmp_path, clean_environment, monkeypatch):
    env = tmp_path / ".env"
    env.write_text("ORCHIRAA_MODEL=file-model\n", encoding="utf-8")
    assert Settings(_env_file=env).model == "file-model"
    monkeypatch.setenv("ORCHIRAA_MODEL", "process-model")
    assert Settings(_env_file=env).model == "process-model"


def test_model_required(clean_environment, monkeypatch):
    with pytest.raises(ValidationError, match="model"):
        Settings(_env_file=None)
    monkeypatch.setenv("ORCHIRAA_MODEL", "   ")
    with pytest.raises(ValidationError, match="model"):
        Settings(_env_file=None)


@pytest.mark.anyio
async def test_shared_dotenv_lifespan_and_client_cleanup(tmp_path, monkeypatch, clean_environment, capfd):
    monkeypatch.chdir(tmp_path)
    marker = "unrelated-test-value"
    (tmp_path / ".env").write_text(
        f"OTHER_APP_TOKEN={marker}\nMODEL=unrelated\nORCHIRAA_MODEL=fixture:latest\n"
        "ORCHIRAA_OLLAMA_URL=http://127.0.0.1:11435\nORCHIRAA_TIMEOUT_SECONDS=19\n"
        "ORCHIRAA_MAX_GENERATION_TOKENS=87\nORCHIRAA_THINKING_MODE=on\n",
        encoding="utf-8",
    )
    app = create_app()
    settings = app.state.settings
    assert (settings.model, settings.max_generation_tokens, settings.thinking_mode) == ("fixture:latest", 87, "on")
    assert marker not in settings.model_dump_json()
    assert not hasattr(app.state, "provider")
    async with app.router.lifespan_context(app):
        upstream = app.state.provider.client
        assert not upstream.is_closed and not upstream.trust_env
        assert str(upstream.base_url) == "http://127.0.0.1:11435/"
        assert upstream.timeout.read == 19
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            response = await client.get("/health")
            assert response.status_code == 200
            assert marker not in response.text
    assert upstream.is_closed
    assert marker not in "".join(capfd.readouterr())


def test_invalid_supported_dotenv_setting_is_sanitized(tmp_path, clean_environment):
    marker = "invalid-sensitive-test-value"
    env = tmp_path / ".env"
    env.write_text(f"ORCHIRAA_MODEL=test\nORCHIRAA_TIMEOUT_SECONDS={marker}\nOTHER_KEY={marker}\n")
    with pytest.raises(ValidationError) as caught:
        Settings(_env_file=env)
    assert [error["loc"] for error in caught.value.errors(include_input=False)] == [("timeout_seconds",)]
    assert marker not in str(caught.value)


def test_container_host_ollama_origin_is_accepted(clean_environment):
    settings = Settings(_env_file=None, model="test", ollama_url="http://host.docker.internal:11434")
    assert str(settings.ollama_url) == "http://host.docker.internal:11434/"


@pytest.mark.parametrize("overrides", [
    {"provider": "unknown"}, {"ollama_url": "http://example.com"},
    {"ollama_url": "http://host.docker.internal.example.com:11434"},
    {"ollama_url": "http://docker.internal:11434"},
    {"ollama_url": "http://user:pass@host.docker.internal:11434"},
    {"timeout_seconds": 0}, {"cors_origins": ["*"]},
    {"max_generation_tokens": 0}, {"max_generation_tokens": 32769},
    {"thinking_mode": "surprise"},
])
def test_invalid_configuration_fails_startup(clean_environment, overrides):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, model="test", **overrides)
