"""Tests for bounded retries and provider fallback."""

from luna.ai import ProviderRequest, ProviderResponse
from luna.ai.resilience import ProviderRetryPolicy
from luna.brain import LunaBrain
from luna.config import LunaConfig
from luna.memory import MemoryStore


class StatusError(Exception):
    def __init__(self, status_code: int):
        super().__init__(f"provider error {status_code}")
        self.status_code = status_code


class SequenceProviderAdapter:
    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.calls = []
        self.sleeps = []

    def chat(self, request: ProviderRequest) -> ProviderResponse:
        self.calls.append(request)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def test_retry_policy_identifies_retryable_errors():
    policy = ProviderRetryPolicy(max_attempts=3, backoff_seconds=0.25)

    assert policy.is_retryable(StatusError(429))
    assert policy.is_retryable(StatusError(503))
    assert policy.is_retryable(TimeoutError("timed out"))
    assert not policy.is_retryable(StatusError(400))
    assert policy.delay_for_attempt(2) == 0.25
    assert policy.delay_for_attempt(3) == 0.5


def test_config_reads_retry_settings(tmp_path, monkeypatch):
    monkeypatch.delenv("LUNA_PROVIDER_MAX_ATTEMPTS", raising=False)
    monkeypatch.delenv("LUNA_PROVIDER_RETRY_BACKOFF", raising=False)
    env_file = tmp_path / ".env"
    env_file.write_text(
        "LUNA_PROVIDER_MAX_ATTEMPTS=4\n"
        "LUNA_PROVIDER_RETRY_BACKOFF=0.1\n",
        encoding="utf-8",
    )

    cfg = LunaConfig.from_env(env_path=env_file)

    assert cfg.provider_max_attempts == 4
    assert cfg.provider_retry_backoff == 0.1


def test_brain_retries_retryable_provider_error(tmp_path):
    cfg = LunaConfig(
        llm_provider="nvidia",
        llm_model="nvidia/nemotron-3-ultra-550b-a55b",
        nvidia_api_key="nvidia-test",
        provider_max_attempts=2,
        provider_retry_backoff=0.1,
        db_path=tmp_path / "luna.db",
    )
    adapter = SequenceProviderAdapter(
        [
            StatusError(503),
            ProviderResponse(text="Recovered reply", prompt_tokens=4, completion_tokens=3),
        ]
    )
    sleeps = []

    def record_sleep(delay):
        sleeps.append(delay)

    brain = LunaBrain(
        config=cfg,
        memory=MemoryStore(db_path=cfg.db_path),
        provider_adapter=adapter,
        sleep_fn=record_sleep,
    )

    reply = brain.ask("Explain retry behavior")

    assert reply.text == "Recovered reply"
    assert reply.provider == "nvidia"
    assert len(adapter.calls) == 2
    assert sleeps == [0.1]


def test_brain_falls_back_to_next_auto_provider(tmp_path):
    cfg = LunaConfig(
        llm_provider="auto",
        hf_token="hf-test",
        provider_max_attempts=1,
        db_path=tmp_path / "luna.db",
    )
    adapter = SequenceProviderAdapter(
        [
            StatusError(503),
            ProviderResponse(text="HF fallback reply", prompt_tokens=6, completion_tokens=2),
        ]
    )
    brain = LunaBrain(
        config=cfg,
        memory=MemoryStore(db_path=cfg.db_path),
        provider_adapter=adapter,
        ollama_probe=lambda _: True,
    )

    reply = brain.ask("Use the fallback provider")

    assert reply.text == "HF fallback reply"
    assert reply.provider == "huggingface"
    assert [call.provider for call in adapter.calls] == ["ollama", "huggingface"]


def test_explicit_provider_does_not_fall_back(tmp_path):
    cfg = LunaConfig(
        llm_provider="groq",
        groq_api_key="groq-test",
        provider_max_attempts=1,
        db_path=tmp_path / "luna.db",
    )
    adapter = SequenceProviderAdapter([StatusError(503)])
    brain = LunaBrain(
        config=cfg,
        memory=MemoryStore(db_path=cfg.db_path),
        provider_adapter=adapter,
        ollama_probe=lambda _: True,
    )

    reply = brain.ask("Groq should be the only provider")

    assert reply.provider == "groq"
    assert "503" in reply.text
    assert len(adapter.calls) == 1
