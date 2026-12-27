"""Focused tests for provider model alias and capability registry."""

from luna.ai import ModelMetadata, ModelRegistry
from luna.brain import LunaBrain
from luna.config import LunaConfig
from luna.memory import MemoryStore


def test_default_registry_resolves_known_aliases():
    registry = ModelRegistry.default()

    assert registry.resolve("ollama", "ollama-default") == "llama3.2:3b"
    assert registry.resolve("huggingface", "qwen-hf") == "Qwen/Qwen2.5-7B-Instruct"
    assert registry.resolve("gemini", "gemini-flash-lite") == "gemini-2.5-flash-lite"
    assert registry.resolve("openai", "openai-mini") == "gpt-4o-mini"


def test_registry_preserves_custom_models_and_cross_provider_aliases():
    registry = ModelRegistry.default()

    assert registry.resolve("ollama", "qwen2.5:14b") == "qwen2.5:14b"
    assert registry.resolve("ollama", "qwen-hf") == "qwen-hf"


def test_registry_reports_capabilities_and_disabled_models():
    registry = ModelRegistry(
        (
            ModelMetadata(
                alias="vision-model",
                provider="ollama",
                model_id="llava:latest",
                capabilities=("chat", "vision"),
            ),
            ModelMetadata(
                alias="disabled-model",
                provider="openai",
                model_id="disabled:1",
                enabled=False,
            ),
        )
    )

    metadata = registry.get_by_alias("vision-model")
    assert metadata is not None
    assert metadata.supports("vision")
    assert not metadata.supports("tools")
    assert registry.resolve("openai", "disabled-model") == ""


def test_brain_uses_registry_alias_without_changing_model_selection(tmp_path):
    registry = ModelRegistry(
        (
            ModelMetadata(
                alias="fast-chat",
                provider="ollama",
                model_id="qwen2.5:7b",
                capabilities=("chat",),
            ),
        )
    )
    cfg = LunaConfig(
        llm_provider="ollama",
        llm_model="fast-chat",
        db_path=tmp_path / "luna.db",
    )
    brain = LunaBrain(
        config=cfg,
        memory=MemoryStore(db_path=cfg.db_path),
        ollama_probe=lambda _: True,
        model_registry=registry,
    )

    provider, model, key, url = brain.resolve_provider()

    assert provider == "ollama"
    assert model == "qwen2.5:7b"
    assert key == "ollama"


def test_brain_returns_none_for_disabled_configured_alias(tmp_path):
    registry = ModelRegistry(
        (
            ModelMetadata(
                alias="disabled-model",
                provider="openai",
                model_id="disabled:1",
                enabled=False,
            ),
        )
    )
    cfg = LunaConfig(
        openai_api_key="test-key",
        llm_provider="openai",
        llm_model="disabled-model",
        db_path=tmp_path / "luna.db",
    )
    brain = LunaBrain(
        config=cfg,
        memory=MemoryStore(db_path=cfg.db_path),
        model_registry=registry,
    )

    assert brain.resolve_provider() == ("none", "none", None, None)
