"""Focused tests for provider usage budgets and reporting."""

from luna.brain import LunaBrain
from luna.config import LunaConfig
from luna.memory import MemoryStore


def test_budget_status_tracks_session_and_daily_usage(tmp_path):
    cfg = LunaConfig(
        llm_provider="openai",
        openai_api_key="test-key",
        session_token_budget=10,
        daily_token_budget=20,
        db_path=tmp_path / "luna.db",
    )
    memory = MemoryStore(db_path=cfg.db_path)

    memory.record_usage("openai", "gpt-4o-mini", 6, 4, cached_hit=False)
    status = memory.get_budget_status(
        session_limit=10,
        daily_limit=20,
    )

    assert status.session_tokens == 10
    assert status.daily_tokens == 10
    assert not status.allowed
    assert "Session token budget reached" in status.reason


def test_brain_blocks_provider_when_session_budget_reached(tmp_path):
    cfg = LunaConfig(
        llm_provider="openai",
        openai_api_key="test-key",
        session_token_budget=5,
        db_path=tmp_path / "luna.db",
    )
    memory = MemoryStore(db_path=cfg.db_path)
    memory.record_usage("openai", "gpt-4o-mini", 3, 2, cached_hit=False)

    calls = []

    def fake_factory(*_args):
        calls.append("provider-call")
        raise AssertionError("provider should be blocked")

    brain = LunaBrain(
        config=cfg,
        memory=memory,
        client_factory=fake_factory,
    )

    reply = brain.ask("This call should be blocked")

    assert reply.provider == "offline"
    assert "Session token budget reached" in reply.text
    assert calls == []


def test_cache_hit_does_not_consume_budget(tmp_path):
    cfg = LunaConfig(
        llm_provider="openai",
        openai_api_key="test-key",
        session_token_budget=1,
        db_path=tmp_path / "luna.db",
    )
    memory = MemoryStore(db_path=cfg.db_path)
    memory.record_usage("openai", "gpt-4o-mini", 10, 10, cached_hit=False)
    memory.record_usage("cache", "local", 0, 0, cached_hit=True)
    memory.cache_response("cached question", "cached answer")

    brain = LunaBrain(config=cfg, memory=memory)
    reply = brain.ask("cached question")

    assert reply.cached
    assert reply.tokens_used == 0


def test_usage_command_reports_budget(tmp_path):
    from main import LunaAssistant

    cfg = LunaConfig(
        llm_provider="auto",
        session_token_budget=100,
        daily_token_budget=500,
        db_path=tmp_path / "luna.db",
    )
    assistant = LunaAssistant(config=cfg)

    response = assistant.handle_input("usage")

    assert "Session:" in response.text
    assert "daily:" in response.text
    assert "Estimated cost" in response.text


def test_config_reads_usage_budget_settings(tmp_path, monkeypatch):
    monkeypatch.delenv("LUNA_SESSION_TOKEN_BUDGET", raising=False)
    monkeypatch.delenv("LUNA_DAILY_TOKEN_BUDGET", raising=False)
    env_file = tmp_path / ".env"
    env_file.write_text(
        "LUNA_SESSION_TOKEN_BUDGET=250\n"
        "LUNA_DAILY_TOKEN_BUDGET=1000\n",
        encoding="utf-8",
    )

    cfg = LunaConfig.from_env(env_path=env_file)

    assert cfg.session_token_budget == 250
    assert cfg.daily_token_budget == 1000
