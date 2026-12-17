"""Tests for Hugging Face Inference Router and HF_TOKEN env configuration."""

from types import SimpleNamespace

from luna.brain import LunaBrain
from luna.config import LunaConfig
from luna.memory import MemoryStore


def test_config_reads_hf_token_aliases(tmp_path, monkeypatch):
    monkeypatch.delenv("HF_TOKEN", raising=False)
    monkeypatch.delenv("HUGGINGFACEHUB_API_TOKEN", raising=False)

    env_file = tmp_path / ".env"
    env_file.write_text("HUGGINGFACEHUB_API_TOKEN=hf_alias_123\n", encoding="utf-8")

    cfg = LunaConfig.from_env(env_path=env_file)
    assert cfg.hf_token == "hf_alias_123"
    assert cfg.hf_base_url == "https://router.huggingface.co/v1"


def test_brain_resolves_and_calls_huggingface_with_cache(tmp_path):
    calls = []
    client_args = []

    class FakeCompletions:
        def create(self, **kwargs):
            calls.append(kwargs)
            return SimpleNamespace(
                choices=[
                    SimpleNamespace(
                        message=SimpleNamespace(content="Open-source HF reply.", tool_calls=None)
                    )
                ],
                usage=SimpleNamespace(prompt_tokens=20, completion_tokens=8),
            )

    class FakeClient:
        def __init__(self):
            self.chat = SimpleNamespace(completions=FakeCompletions())

    def fake_factory(api_key, base_url, provider):
        client_args.append((api_key, base_url, provider))
        return FakeClient()

    cfg = LunaConfig(
        hf_token="hf_test_token",
        llm_provider="auto",
        db_path=tmp_path / "luna.db",
    )
    mem = MemoryStore(db_path=cfg.db_path)
    brain = LunaBrain(
        config=cfg,
        memory=mem,
        client_factory=fake_factory,
        ollama_probe=lambda _: False,
    )

    first = brain.ask("What is open source AI?")
    assert first.text == "Open-source HF reply."
    assert first.provider == "huggingface"
    assert first.model == "Qwen/Qwen2.5-7B-Instruct"
    assert first.tokens_used == 28
    assert client_args == [("hf_test_token", "https://router.huggingface.co/v1", "huggingface")]

    # Repeat uses SQLite cache -> 0 tokens
    second = brain.ask("what is open source ai?")
    assert second.cached and second.tokens_used == 0
    assert len(calls) == 1

    # Explicit 'hf' alias + custom model
    cfg_custom = LunaConfig(
        hf_token="hf_test_token",
        llm_provider="hf",
        llm_model="meta-llama/Llama-3.2-3B-Instruct",
        db_path=tmp_path / "luna2.db",
    )
    brain_custom = LunaBrain(config=cfg_custom, memory=MemoryStore(db_path=cfg_custom.db_path))
    provider, model, key, url = brain_custom.resolve_provider()
    assert (provider, model, key, url) == (
        "huggingface",
        "meta-llama/Llama-3.2-3B-Instruct",
        "hf_test_token",
        "https://router.huggingface.co/v1",
    )
