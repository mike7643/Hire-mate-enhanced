from pathlib import Path

import pytest
from pydantic import SecretStr, ValidationError

from hiremate_ai.config import Settings


def test_openai_profile_selects_api_settings_without_overwriting_local_settings() -> None:
    config = Settings(
        _env_file=None,
        llm_profile="openai",
        openai_api_key=SecretStr("example-key"),
        local_llm_model="qwen3.5:9b-q4_K_M",
        llm_base_url="http://host.docker.internal:11434/v1",
        poster_local_release_ollama=True,
    )
    assert config.llm_model == "gpt-6-luna"
    assert config.llm_base_url == "https://api.openai.com/v1"
    assert config.llm_api_key.get_secret_value() == "example-key"
    assert config.local_llm_model == "qwen3.5:9b-q4_K_M"
    assert config.llm_temperature is None
    assert config.llm_reasoning_effort == "none"
    assert config.llm_structured_output == "function_calling"
    assert not config.poster_local_release_ollama


def test_local_profile_preserves_openai_key_but_does_not_use_it() -> None:
    config = Settings(
        _env_file=None,
        llm_profile="local",
        local_llm_base_url="http://host.docker.internal:11434/v1",
        openai_api_key=SecretStr("example-key"),
    )
    assert config.llm_model == "qwen3.5:9b-q8_0"
    assert config.llm_base_url == "http://host.docker.internal:11434/v1"
    assert config.llm_api_key.get_secret_value() == "ollama"
    assert config.openai_api_key.get_secret_value() == "example-key"


def test_local_profile_turns_reasoning_off_when_left_blank(monkeypatch: pytest.MonkeyPatch) -> None:
    # .env.example을 그대로 복사하면 빈 값이 들어온다
    monkeypatch.setenv("LLM_REASONING_EFFORT", "")
    assert Settings(_env_file=None, llm_profile="local").llm_reasoning_effort == "none"
    assert Settings(_env_file=None, llm_profile="custom").llm_reasoning_effort is None


def test_local_profile_keeps_a_chosen_reasoning_effort() -> None:
    assert Settings(_env_file=None, llm_profile="local", llm_reasoning_effort="low").llm_reasoning_effort == "low"


def test_local_profile_rejects_non_qwen_model() -> None:
    with pytest.raises(ValidationError, match="LOCAL_LLM_MODEL.*Qwen 3.5"):
        Settings(_env_file=None, llm_profile="local", local_llm_model="gemma4:26b-a4b-it-qat")


@pytest.mark.parametrize(
    "url", ["https://model.example/v1", "http://user@localhost:11434/v1", "http://ollama/api/chat"]
)
def test_local_profile_does_not_point_qwen_at_an_external_or_incompatible_url(url: str) -> None:
    with pytest.raises(ValidationError, match="LOCAL_LLM_BASE_URL.*Ollama"):
        Settings(_env_file=None, llm_profile="local", local_llm_base_url=url)


def test_local_profile_normalizes_the_ollama_origin_for_the_shared_client() -> None:
    settings = Settings(_env_file=None, llm_profile="local", local_llm_base_url="http://ollama:11434/")
    assert settings.llm_base_url == "http://ollama:11434/v1"


def test_local_profile_does_not_enable_remote_application_batches() -> None:
    with pytest.raises(ValidationError, match="APPLICATION_BATCH_ENABLED"):
        Settings(_env_file=None, llm_profile="local", application_batch_enabled=True)


def test_custom_profile_keeps_existing_llm_settings() -> None:
    config = Settings(_env_file=None, llm_profile="custom", llm_model="existing-model")
    assert config.llm_model == "existing-model"


def test_langfuse_defaults_to_disabled_and_local(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in ("LANGFUSE_TRACING_ENABLED", "LANGFUSE_BASE_URL"):
        monkeypatch.delenv(key, raising=False)
    config = Settings(_env_file=None)

    assert not config.langfuse_tracing_enabled
    assert config.langfuse_base_url == "http://localhost:3000"


@pytest.mark.parametrize(
    ("key", "value"),
    [("LANGSMITH_TRACING", "true"), ("LANGSMITH_API_KEY", "test-only"), ("LANGSMITH_PROJECT", "old")],
)
def test_removed_tracing_settings_are_not_accepted(tmp_path: Path, key: str, value: str) -> None:
    dotenv = tmp_path / ".env"
    dotenv.write_text(f"{key}={value}\n")

    with pytest.raises(ValidationError, match="extra_forbidden"):
        Settings(_env_file=dotenv)


def test_unknown_dotenv_settings_still_fail(tmp_path: Path) -> None:
    dotenv = tmp_path / ".env"
    dotenv.write_text("LANGFUSE_TRACING_ENABELD=true\n")

    with pytest.raises(ValidationError, match="extra_forbidden"):
        Settings(_env_file=dotenv)


def test_the_env_example_copied_as_is_starts_with_defaults(tmp_path: Path) -> None:
    """ai/.env.example 을 그대로 복사해도 빈 값은 기본값으로 읽혀야 한다(설명대로)."""
    example = Path(__file__).resolve().parents[1] / ".env.example"
    env = tmp_path / ".env"
    env.write_text(example.read_text(encoding="utf-8"), encoding="utf-8")
    config = Settings(_env_file=env)
    assert config.llm_profile == "local"
    assert config.normalization_part_chars == 30000
    assert config.normalization_max_pages == 40
    assert config.worker_llm_timeout_seconds == 500
    assert config.ncs_device == "cpu"


def test_worker_concurrency_follows_the_profile_when_left_blank() -> None:
    assert Settings(_env_file=None, llm_profile="local").worker_concurrency == 1
    assert Settings(_env_file=None, llm_profile="custom").worker_concurrency == 1
    assert Settings(_env_file=None, llm_profile="openai").worker_concurrency == 4


def test_worker_concurrency_keeps_a_chosen_value() -> None:
    assert Settings(_env_file=None, llm_profile="local", worker_concurrency=3).worker_concurrency == 3
    assert Settings(_env_file=None, llm_profile="openai", worker_concurrency=1).worker_concurrency == 1


def test_llm_calls_are_kept_for_thirty_days_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LLM_CALL_RETENTION_DAYS", raising=False)
    assert Settings(_env_file=None).llm_call_retention_days == 30


def test_llm_call_retention_can_be_turned_off_but_not_negative() -> None:
    assert Settings(_env_file=None, llm_call_retention_days=0).llm_call_retention_days == 0
    with pytest.raises(ValidationError, match="llm_call_retention_days"):
        Settings(_env_file=None, llm_call_retention_days=-1)
