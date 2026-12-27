"""Focused tests for privacy mode and provider enablement."""

from luna.ai.privacy import PrivacyPolicy
from luna.brain import LunaBrain
from luna.config import LunaConfig
from luna.memory import MemoryStore


def test_privacy_policy_blocks_cloud_in_local_only_mode():
    policy = PrivacyPolicy(mode="local-only")

    assert policy.evaluate("ollama").allowed
    assert not policy.evaluate("openai").allowed
    assert not policy.evaluate("nvidia").allowed
    assert "Local-only" in policy.evaluate("groq").reason


def test_privacy_policy_blocks_disabled_provider():
    policy = PrivacyPolicy(
        mode="cloud",
        disabled_providers=("groq", "nvidia"),
    )

    assert not policy.evaluate("groq").allowed
    assert not policy.evaluate("nvidia").allowed
    assert policy.evaluate("openai").allowed


def test_explicit_cloud_provider_is_blocked_by_local_only(tmp_path):
    cfg = LunaConfig(
        llm_provider="groq",
        groq_api_key="groq-test",
        privacy_mode="local-only",
        db_path=tmp_path / "luna.db",
    )
    brain = LunaBrain(
        config=cfg,
        memory=MemoryStore(db_path=cfg.db_path),
        privacy_policy=PrivacyPolicy(mode="local-only"),
    )

    provider, model, key, url = brain.resolve_provider()

    assert provider == "none"
    assert key is None


def test_provider_toggle_is_persisted(tmp_path):
    memory = MemoryStore(db_path=tmp_path / "luna.db")

    memory.set_app_setting("provider_enabled_groq", "0")
    memory.set_app_setting("privacy_mode", "local-only")

    assert memory.get_app_setting("provider_enabled_groq") == "0"
    assert memory.get_app_setting("privacy_mode") == "local-only"


def test_local_commands_toggle_provider_and_privacy(tmp_path):
    from main import LunaAssistant

    cfg = LunaConfig(db_path=tmp_path / "luna.db")
    assistant = LunaAssistant(config=cfg)

    disabled = assistant.handle_input("provider groq disable")
    mode = assistant.handle_input("privacy mode local-only")

    assert "groq disabled" in disabled.text.lower()
    assert "Privacy mode set to local-only" in mode.text
    assert assistant.memory.get_app_setting("provider_enabled_groq") == "0"
    assert assistant.memory.get_app_setting("privacy_mode") == "local-only"
