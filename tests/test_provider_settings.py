"""Provider settings sidebar overlay: save, reset, privacy, and no secrets."""

import pytest

from luna.api_keys import ApiKeyVault, MemorySecretBackend
from luna.config import LunaConfig
from luna.memory import MemoryStore
from luna.provider_settings import ProviderSettingsError
from main import LunaAssistant


def _assistant(tmp_path, **cfg):
    vault = ApiKeyVault(tmp_path / "api_key_index.json", MemorySecretBackend())
    config = LunaConfig(
        llm_provider=cfg.get("llm_provider", "auto"),
        groq_api_key=cfg.get("groq_api_key", "gsk-test"),
        openai_api_key=cfg.get("openai_api_key"),
        privacy_mode=cfg.get("privacy_mode", "balanced"),
        session_token_budget=cfg.get("session_token_budget", 0),
        daily_token_budget=cfg.get("daily_token_budget", 0),
        provider_max_attempts=cfg.get("provider_max_attempts", 2),
        provider_retry_backoff=cfg.get("provider_retry_backoff", 0.25),
        online_fallback=cfg.get("online_fallback", True),
        db_path=tmp_path / "luna.db",
    )
    return LunaAssistant(config=config, key_vault=vault)


def test_snapshot_has_providers_and_no_secrets(tmp_path):
    assistant = _assistant(tmp_path)
    assistant.key_vault.add("openai", "sk-secret-value", "primary")

    snapshot = assistant.provider_settings_snapshot()

    assert "sk-secret-value" not in str(snapshot)
    ids = {item["id"] for item in snapshot["providers"]}
    assert ids == {"ollama", "huggingface", "gemini", "openai", "nvidia", "groq"}
    assert snapshot["privacy_mode"] == "balanced"
    assert "usage" in snapshot
    assert "resolved" in snapshot
    assert "integrations" in snapshot
    assert {item["id"] for item in snapshot["integrations"]} >= {"calendar", "mail", "cloud_drive"}


def test_apply_disables_provider_and_blocks_selection(tmp_path):
    assistant = _assistant(tmp_path, groq_api_key="gsk-live")

    snapshot = assistant.apply_provider_settings(
        {
            "active_provider": "groq",
            "privacy_mode": "cloud",
            "providers": {"groq": False},
        }
    )
    groq = next(item for item in snapshot["providers"] if item["id"] == "groq")

    assert groq["enabled"] is False
    assert groq["status"] == "disabled"
    assert assistant.memory.get_app_setting("provider_enabled_groq") == "0"
    provider, _model, key, _url = assistant.brain.resolve_provider()
    assert provider == "none"
    assert key is None


def test_local_only_mode_still_allows_ollama(tmp_path):
    assistant = _assistant(tmp_path)

    assistant.apply_provider_settings(
        {
            "privacy_mode": "local-only",
            "active_provider": "auto",
            "providers": {"ollama": True, "openai": True},
        }
    )

    assert assistant.brain.privacy_policy.evaluate("ollama").allowed
    assert not assistant.brain.privacy_policy.evaluate("openai").allowed
    assert assistant.brain.runtime_privacy_mode() == "local-only"


def test_invalid_payload_is_rejected(tmp_path):
    assistant = _assistant(tmp_path)

    with pytest.raises(ProviderSettingsError, match="Privacy mode"):
        assistant.apply_provider_settings({"privacy_mode": "open"})
    with pytest.raises(ProviderSettingsError, match="credential"):
        assistant.apply_provider_settings({"secret": "sk-should-not-store"})
    with pytest.raises(ProviderSettingsError, match="Retry attempts"):
        assistant.apply_provider_settings({"provider_max_attempts": 0})

    assert assistant.memory.get_app_setting("privacy_mode") is None
    assert assistant.memory.get_app_setting("secret") is None


def test_reset_restores_config_defaults(tmp_path):
    assistant = _assistant(tmp_path, privacy_mode="balanced", provider_max_attempts=2)

    assistant.apply_provider_settings(
        {
            "privacy_mode": "local-only",
            "active_provider": "groq",
            "session_token_budget": 12,
            "provider_max_attempts": 4,
            "online_fallback": False,
            "providers": {"ollama": False},
        }
    )
    snapshot = assistant.reset_provider_settings()

    assert assistant.memory.get_app_setting("privacy_mode") is None
    assert snapshot["privacy_mode"] == "balanced"
    assert snapshot["active_provider"] == "auto"
    assert snapshot["session_token_budget"] == 0
    assert snapshot["provider_max_attempts"] == 2
    assert snapshot["online_fallback"] is True
    ollama = next(item for item in snapshot["providers"] if item["id"] == "ollama")
    assert ollama["enabled"] is True


def test_runtime_budget_overlay_blocks_provider(tmp_path):
    assistant = _assistant(tmp_path, openai_api_key="test-key", session_token_budget=0)
    assistant.memory.record_usage("openai", "gpt-4o-mini", 3, 2, cached_hit=False)
    assistant.apply_provider_settings({"session_token_budget": 5})

    calls = []

    def fake_factory(*_args):
        calls.append("provider-call")
        raise AssertionError("provider should be blocked")

    assistant.brain._client_factory = fake_factory
    reply = assistant.brain.ask("This call should be blocked")

    assert reply.provider == "offline"
    assert "Session token budget reached" in reply.text
    assert calls == []


def test_retry_overlay_reloads_policy(tmp_path):
    assistant = _assistant(tmp_path)
    assistant.apply_provider_settings(
        {"provider_max_attempts": 5, "provider_retry_backoff": 1.5}
    )

    assert assistant.brain.retry_policy.max_attempts == 5
    assert assistant.brain.retry_policy.backoff_seconds == 1.5
