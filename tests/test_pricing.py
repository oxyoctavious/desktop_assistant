"""Provider list-price estimates, cost budgets, and usage dashboard payload."""

from luna.brain import LunaBrain
from luna.config import LunaConfig
from luna.memory import MemoryStore
from luna.pricing import (
    DISCLAIMER,
    PRICE_TABLE,
    estimate_call,
    format_usd,
    lookup_rate,
    public_cost_snapshot,
    tokens_to_usd,
)
from main import LunaAssistant


def test_registry_is_independent_of_routing():
    assert lookup_rate("openai", "gpt-4o-mini").input_usd_per_million == 0.15
    assert lookup_rate("ollama", "llama3.2:3b").local is True
    assert lookup_rate("huggingface", "Qwen/Qwen2.5-7B-Instruct") is None
    assert all(rate.provider != "brain" for rate in PRICE_TABLE)


def test_estimates_use_confirmed_tokens_and_skip_cache():
    billed = estimate_call("openai", "gpt-4o-mini", 1_000_000, 1_000_000)
    assert billed.pricing_known
    assert billed.estimated_usd == 0.15 + 0.60
    assert billed.currency == "USD"

    cached = estimate_call("openai", "gpt-4o-mini", 1_000_000, 1_000_000, cached_hit=True)
    assert cached.estimated_usd == 0.0
    assert cached.local

    unknown = estimate_call("huggingface", "mystery", 100, 100)
    assert unknown.pricing_known is False
    assert unknown.estimated_usd is None
    assert "est." in format_usd(0.00015)
    assert "n/a" in format_usd(None)
    assert tokens_to_usd(2_000_000, 0.15) == 0.30


def test_snapshot_separates_cache_and_labels_estimates(tmp_path):
    memory = MemoryStore(tmp_path / "luna.db")
    memory.record_usage("openai", "gpt-4o-mini", 1_000_000, 0, cached_hit=False)
    memory.record_usage("cache", "local", 0, 0, cached_hit=True)
    memory.record_usage("huggingface", "Qwen/Qwen2.5-7B-Instruct", 50, 50, cached_hit=False)

    snap = public_cost_snapshot(memory, session_limit_usd=0, daily_limit_usd=0)

    assert snap["currency"] == "USD"
    assert snap["cost_kind"] == "estimated"
    assert snap["disclaimer"] == DISCLAIMER
    assert snap["session_estimated_usd"] == 0.15
    assert snap["cache_hits"] == 1
    assert snap["unknown_rate_calls"] == 1
    assert "est." in snap["display"]
    assert "bill" not in snap["disclaimer"].lower() or "not a billing" in snap["disclaimer"].lower()
    providers = {item["provider"]: item for item in snap["by_provider"]}
    assert providers["openai"]["estimated_usd"] == 0.15
    assert providers["huggingface"]["pricing_known"] is False


def test_session_cost_budget_blocks_before_provider_call(tmp_path):
    cfg = LunaConfig(
        llm_provider="openai",
        openai_api_key="test-key",
        session_cost_budget_usd=0.10,
        db_path=tmp_path / "luna.db",
    )
    memory = MemoryStore(cfg.db_path)
    memory.record_usage("openai", "gpt-4o-mini", 1_000_000, 0, cached_hit=False)
    calls = []

    def fake_factory(*_args):
        calls.append("provider-call")
        raise AssertionError("provider should be blocked")

    brain = LunaBrain(config=cfg, memory=memory, client_factory=fake_factory)
    reply = brain.ask("This call should be blocked")

    assert reply.provider == "offline"
    assert "Session cost budget reached" in reply.text
    assert "Estimated from published list prices" in reply.text
    assert calls == []


def test_cache_hit_does_not_add_provider_cost(tmp_path):
    cfg = LunaConfig(
        llm_provider="openai",
        openai_api_key="test-key",
        session_cost_budget_usd=0.01,
        db_path=tmp_path / "luna.db",
    )
    memory = MemoryStore(cfg.db_path)
    memory.record_usage("cache", "local", 0, 0, cached_hit=True)
    memory.cache_response("cached question", "cached answer")
    brain = LunaBrain(config=cfg, memory=memory)
    reply = brain.ask("cached question")

    assert reply.cached
    assert brain.cost_snapshot()["session_estimated_usd"] == 0.0


def test_usage_command_and_settings_include_estimated_cost(tmp_path):
    cfg = LunaConfig(
        llm_provider="auto",
        session_token_budget=100,
        daily_token_budget=500,
        session_cost_budget_usd=1.25,
        db_path=tmp_path / "luna.db",
        safe_files_dir=tmp_path / "notes",
    )
    assistant = LunaAssistant(config=cfg)
    assistant.memory.record_usage("openai", "gpt-4o-mini", 1_000_000, 0, cached_hit=False)

    response = assistant.handle_input("usage")
    assert "Estimated cost" in response.text
    assert "USD" in response.text
    assert "est." in response.text
    assert "Not a billing confirmation" in response.text
    assert "bill confirmation" not in response.text.lower()

    snapshot = assistant.provider_settings_snapshot()
    assert snapshot["session_cost_budget_usd"] == 1.25
    assert snapshot["usage"]["cost_kind"] == "estimated"
    assert snapshot["usage"]["session_estimated_usd"] == 0.15
    assert "sk-" not in str(snapshot)

    assistant.apply_provider_settings({"session_cost_budget_usd": 2.5, "daily_cost_budget_usd": 9})
    assert assistant.brain.runtime_session_cost_budget() == 2.5
    reset = assistant.reset_provider_settings()
    assert reset["session_cost_budget_usd"] == 1.25


def test_config_reads_cost_budget_settings(tmp_path, monkeypatch):
    monkeypatch.delenv("LUNA_SESSION_COST_BUDGET_USD", raising=False)
    monkeypatch.delenv("LUNA_DAILY_COST_BUDGET_USD", raising=False)
    env_file = tmp_path / ".env"
    env_file.write_text(
        "LUNA_SESSION_COST_BUDGET_USD=1.5\n"
        "LUNA_DAILY_COST_BUDGET_USD=8\n",
        encoding="utf-8",
    )

    cfg = LunaConfig.from_env(env_path=env_file)

    assert cfg.session_cost_budget_usd == 1.5
    assert cfg.daily_cost_budget_usd == 8.0
