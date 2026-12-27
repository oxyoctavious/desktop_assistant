"""Tests for the provider-neutral adapter introduced in Phase A."""

from types import SimpleNamespace

from luna.ai import OpenAICompatibleProviderAdapter, ProviderRequest
from luna.brain import LunaBrain
from luna.config import LunaConfig
from luna.memory import MemoryStore


def test_openai_compatible_adapter_normalizes_reply_usage_and_tools():
    calls = []

    class FakeCompletions:
        def create(self, **kwargs):
            calls.append(kwargs)
            return SimpleNamespace(
                choices=[
                    SimpleNamespace(
                        message=SimpleNamespace(
                            content="Provider reply",
                            tool_calls=[
                                SimpleNamespace(
                                    id="call-1",
                                    function=SimpleNamespace(
                                        name="list_tasks",
                                        arguments="{}",
                                    ),
                                )
                            ],
                        )
                    )
                ],
                usage=SimpleNamespace(prompt_tokens=12, completion_tokens=7),
            )

    fake_client = SimpleNamespace(
        chat=SimpleNamespace(completions=FakeCompletions())
    )
    adapter = OpenAICompatibleProviderAdapter(
        lambda api_key, base_url, provider: fake_client
    )

    tool = {
        "type": "function",
        "function": {"name": "list_tasks", "parameters": {"type": "object"}},
    }
    response = adapter.chat(
        ProviderRequest(
            provider="ollama",
            model="llama3.2:3b",
            api_key="ollama",
            base_url="http://localhost:11434/v1",
            messages=[{"role": "user", "content": "list tasks"}],
            max_tokens=420,
            tools=(tool,),
        )
    )

    assert response.text == "Provider reply"
    assert response.total_tokens == 19
    assert response.tool_calls[0]["name"] == "list_tasks"
    assert calls[0]["tools"] == [tool]


def test_brain_keeps_existing_adapter_factory_and_cache_behavior(tmp_path):
    calls = []

    class FakeCompletions:
        def create(self, **kwargs):
            calls.append(kwargs)
            return SimpleNamespace(
                choices=[
                    SimpleNamespace(
                        message=SimpleNamespace(content="Compatible reply", tool_calls=None)
                    )
                ],
                usage=SimpleNamespace(prompt_tokens=5, completion_tokens=3),
            )

    fake_client = SimpleNamespace(
        chat=SimpleNamespace(completions=FakeCompletions())
    )
    cfg = LunaConfig(
        llm_provider="ollama",
        llm_model="llama3.2:3b",
        db_path=tmp_path / "luna.db",
    )
    brain = LunaBrain(
        config=cfg,
        memory=MemoryStore(db_path=cfg.db_path),
        client_factory=lambda *_: fake_client,
        ollama_probe=lambda _: True,
    )

    first = brain.ask("Hello ORION")
    second = brain.ask("hello orion")

    assert first.text == "Compatible reply"
    assert first.tokens_used == 8
    assert second.cached
    assert second.tokens_used == 0
    assert len(calls) == 1
