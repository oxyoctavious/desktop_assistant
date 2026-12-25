"""Phase 2 tests: zero-token router, bounded memory/cache, and pluggable LLM brain."""

import datetime
from types import SimpleNamespace

from luna.auth import AuthManager
from luna.brain import COMPACT_SYSTEM_PROMPT, DEFAULT_MODELS, LunaBrain, pick_ollama_model
from luna.config import LunaConfig
from luna.memory import MemoryStore
from luna.router import LocalRouter, safe_calculate
from luna.system_ops import SystemController
from luna.tools import ToolRegistry
from main import LunaAssistant


def _make_fake_client(calls_log, reply_text="Short AI answer.", prompt_t=25, comp_t=10):
    class FakeCompletions:
        def create(self, **kwargs):
            calls_log.append(kwargs)
            return SimpleNamespace(
                choices=[
                    SimpleNamespace(
                        message=SimpleNamespace(content=reply_text, tool_calls=None)
                    )
                ],
                usage=SimpleNamespace(prompt_tokens=prompt_t, completion_tokens=comp_t),
            )

    class FakeClient:
        def __init__(self):
            self.chat = SimpleNamespace(completions=FakeCompletions())

    return lambda api_key, base_url, provider: FakeClient()


def test_pick_ollama_model_prefers_capable_local_and_configured():
    assert pick_ollama_model(["llama3.2:3b", "llama3.1:8b"]) == "llama3.1:8b"
    assert pick_ollama_model(["llama3.2:3b"], configured="mistral:7b") == "mistral:7b"
    assert pick_ollama_model([]) == DEFAULT_MODELS["ollama"]


def test_router_handles_deterministic_queries_with_zero_tokens():
    fixed_dt = datetime.datetime(2026, 12, 17, 9, 5)
    router = LocalRouter(now_fn=lambda: fixed_dt)

    assert router.route("hi").response == "Hello! How can I help you?"
    assert "09:05" in router.route("what is the time").response
    assert "December 17, 2026" in router.route("what is the date").response
    assert router.route("calculate (12 + 8) * 3").response == "The answer is 60."
    assert safe_calculate("__import__('os').system('dir')") is None
    assert not router.route("explain black holes briefly").handled
    identity = router.route("what is your usecase")
    assert identity.handled and "ORION" in identity.response


def test_router_recognizes_identity_questions_with_small_typos():
    router = LocalRouter()

    reply = router.route("wat is yor nam?")

    assert reply.handled and reply.intent == "identity"
    assert "ORION" in reply.response


def test_memory_sliding_window_and_cache(tmp_path):
    db = tmp_path / "test.db"
    mem = MemoryStore(db_path=db, max_history_turns=2)

    for idx in range(4):
        mem.add_turn(f"q{idx}", f"a{idx}")

    recent = mem.get_recent_messages()
    assert len(recent) == 4  # 2 turns = 4 messages
    assert [m["content"] for m in recent] == ["q2", "a2", "q3", "a3"]

    mem.cache_response("What is Python?", "A programming language.")
    assert mem.get_cached_response("  what   is python? ") == "A programming language."

    mem.clear_history()
    assert mem.get_recent_messages() == []


def test_brain_uses_cache_and_bounds_tokens(tmp_path):
    calls = []
    cfg = LunaConfig(
        openai_api_key="sk-test",
        llm_provider="openai",
        max_tokens=120,
        history_turns=2,
        db_path=tmp_path / "luna.db",
    )
    mem = MemoryStore(db_path=cfg.db_path, max_history_turns=cfg.history_turns)
    brain = LunaBrain(
        config=cfg,
        memory=mem,
        client_factory=_make_fake_client(calls, reply_text="Gravity bends spacetime."),
        ollama_probe=lambda _: False,
    )

    first = brain.ask("Explain gravity")
    assert first.text == "Gravity bends spacetime."
    assert first.tokens_used == 35
    assert not first.cached
    assert len(calls) == 1
    assert calls[0]["max_tokens"] == 120
    assert calls[0]["messages"][0]["content"] == COMPACT_SYSTEM_PROMPT

    # Second identical question hits local cache -> 0 tokens, 0 API calls
    second = brain.ask("explain   gravity")
    assert second.text == "Gravity bends spacetime."
    assert second.tokens_used == 0
    assert second.cached
    assert len(calls) == 1

    stats = mem.get_usage_summary()
    assert stats.total_tokens == 35
    assert stats.llm_calls == 1
    assert stats.cache_hits == 1


def test_assistant_auto_provider_prefers_ollama_when_running(tmp_path):
    calls = []
    cfg = LunaConfig(
        openai_api_key="sk-test",
        llm_provider="auto",
        db_path=tmp_path / "luna.db",
    )
    mem = MemoryStore(db_path=cfg.db_path)
    brain = LunaBrain(
        config=cfg,
        memory=mem,
        client_factory=_make_fake_client(calls, reply_text="Local Ollama reply."),
        ollama_probe=lambda _: True,
    )
    auth = AuthManager(pin="1234")
    tools = ToolRegistry(
        db_path=cfg.db_path,
        safe_files_dir=tmp_path / "notes",
        auth=auth,
        system=SystemController(auth),
        web_fetcher=lambda q: "Guido van Rossum created Python.",
    )
    assistant = LunaAssistant(config=cfg, memory=mem, brain=brain, tools=tools)

    math_res = assistant.handle_input("15 * 4")
    assert math_res.text == "The answer is 60."
    assert math_res.tokens_used == 0

    ai_res = assistant.handle_input("Who invented Python?")
    assert ai_res.text == "Local Ollama reply."
    assert ai_res.tokens_used == 35
    assert calls[0]["model"] == "llama3.2:3b"
    assert "untrusted_web_evidence" in calls[0]["messages"][1]["content"]
    assert "Guido van Rossum" in calls[0]["messages"][1]["content"]

    usage_res = assistant.handle_input("usage")
    assert "Tokens used: 35" in usage_res.text
