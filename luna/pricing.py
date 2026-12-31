"""List-price estimates for provider usage. Not billing confirmations."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Mapping, Optional


CURRENCY = "USD"
COST_KIND = "estimated"
DISCLAIMER = "Estimated from published list prices. Not a billing confirmation."


@dataclass(frozen=True)
class ModelRate:
    provider: str
    model: str
    input_usd_per_million: float
    output_usd_per_million: float
    local: bool = False


# Update this table to change estimates. Routing code does not import these rates.
PRICE_TABLE: tuple[ModelRate, ...] = (
    ModelRate("cache", "*", 0.0, 0.0, local=True),
    ModelRate("offline", "*", 0.0, 0.0, local=True),
    ModelRate("none", "*", 0.0, 0.0, local=True),
    ModelRate("ollama", "*", 0.0, 0.0, local=True),
    ModelRate("openai", "gpt-4o-mini", 0.15, 0.60),
    ModelRate("openai", "gpt-4o", 2.50, 10.00),
    ModelRate("openai", "*", 0.15, 0.60),
    ModelRate("gemini", "gemini-2.5-flash-lite", 0.10, 0.40),
    ModelRate("gemini", "gemini-2.5-flash", 0.30, 2.50),
    ModelRate("gemini", "*", 0.10, 0.40),
    ModelRate("groq", "llama-3.3-70b-versatile", 0.59, 0.79),
    ModelRate("groq", "*", 0.59, 0.79),
)


@dataclass(frozen=True)
class CostEstimate:
    currency: str
    estimated_usd: Optional[float]
    pricing_known: bool
    local: bool
    provider: str
    model: str


@dataclass(frozen=True)
class CostBudgetStatus:
    session_usd: float
    session_limit: float
    daily_usd: float
    daily_limit: float
    allowed: bool
    reason: str


def lookup_rate(provider: str, model: str = "") -> Optional[ModelRate]:
    name = (provider or "").strip().lower()
    model_id = (model or "").strip().lower()
    if not name:
        return None
    exact = None
    wildcard = None
    for rate in PRICE_TABLE:
        if rate.provider != name:
            continue
        if rate.model == "*":
            wildcard = rate
            continue
        if model_id == rate.model or model_id.startswith(rate.model):
            exact = rate
            break
    return exact or wildcard


def tokens_to_usd(tokens: int, usd_per_million: float) -> float:
    return (max(0, int(tokens)) * float(usd_per_million)) / 1_000_000.0


def estimate_call(
    provider: str,
    model: str,
    prompt_tokens: int,
    completion_tokens: int,
    *,
    cached_hit: bool = False,
) -> CostEstimate:
    if cached_hit:
        return CostEstimate(CURRENCY, 0.0, True, True, "cache", "local")
    rate = lookup_rate(provider, model)
    if rate is None:
        return CostEstimate(CURRENCY, None, False, False, provider, model)
    amount = tokens_to_usd(prompt_tokens, rate.input_usd_per_million) + tokens_to_usd(
        completion_tokens, rate.output_usd_per_million
    )
    return CostEstimate(CURRENCY, amount, True, rate.local, provider, model)


def format_usd(amount: Optional[float]) -> str:
    if amount is None:
        return "USD n/a est."
    if amount <= 0:
        return "USD 0.00 est."
    if amount < 0.01:
        return f"USD {amount:.6f} est."
    return f"USD {amount:.4f} est."


def summarize_rows(rows: Iterable[Mapping]) -> dict:
    estimated = 0.0
    unknown = 0
    cache_hits = 0
    local_calls = 0
    billed_calls = 0
    by_provider: dict[str, dict] = {}
    for raw in rows:
        provider = str(raw.get("provider") or "none")
        model = str(raw.get("model") or "")
        prompt = int(raw.get("prompt_tokens") or 0)
        completion = int(raw.get("completion_tokens") or 0)
        cached = bool(raw.get("cached_hit"))
        estimate = estimate_call(provider, model, prompt, completion, cached_hit=cached)
        if cached:
            cache_hits += 1
            continue
        bucket = by_provider.setdefault(
            provider,
            {
                "provider": provider,
                "estimated_usd": 0.0,
                "pricing_known": True,
                "calls": 0,
            },
        )
        bucket["calls"] += 1
        if estimate.local:
            local_calls += 1
        if not estimate.pricing_known:
            unknown += 1
            bucket["pricing_known"] = False
            continue
        estimated += float(estimate.estimated_usd or 0.0)
        bucket["estimated_usd"] = round(bucket["estimated_usd"] + float(estimate.estimated_usd or 0.0), 8)
        if not estimate.local:
            billed_calls += 1
    providers = tuple(
        {
            **item,
            "estimated_usd": round(item["estimated_usd"], 8),
            "display": format_usd(item["estimated_usd"] if item["pricing_known"] else None),
        }
        for item in by_provider.values()
    )
    return {
        "currency": CURRENCY,
        "cost_kind": COST_KIND,
        "estimated_usd": round(estimated, 8),
        "unknown_rate_calls": unknown,
        "cache_hits": cache_hits,
        "local_calls": local_calls,
        "provider_calls": billed_calls,
        "by_provider": providers,
        "display": format_usd(estimated),
    }


def cost_budget_status(
    session_usd: float,
    daily_usd: float,
    session_limit: float,
    daily_limit: float,
) -> CostBudgetStatus:
    session_limit = max(0.0, float(session_limit or 0.0))
    daily_limit = max(0.0, float(daily_limit or 0.0))
    if session_limit > 0 and session_usd >= session_limit:
        return CostBudgetStatus(
            session_usd,
            session_limit,
            daily_usd,
            daily_limit,
            False,
            "Session cost budget reached.",
        )
    if daily_limit > 0 and daily_usd >= daily_limit:
        return CostBudgetStatus(
            session_usd,
            session_limit,
            daily_usd,
            daily_limit,
            False,
            "Daily cost budget reached.",
        )
    return CostBudgetStatus(
        session_usd,
        session_limit,
        daily_usd,
        daily_limit,
        True,
        "Cost budgets allow provider calls.",
    )


def public_cost_snapshot(
    memory,
    *,
    session_limit_usd: float = 0.0,
    daily_limit_usd: float = 0.0,
    now_fn=None,
) -> dict:
    import time

    clock = now_fn or time.time
    session_rows = memory.usage_rows(since=memory.session_started_at)
    daily_rows = memory.usage_rows(since=memory.day_started_at(now_fn=clock))
    total_rows = memory.usage_rows()
    session = summarize_rows(session_rows)
    daily = summarize_rows(daily_rows)
    total = summarize_rows(total_rows)
    budget = cost_budget_status(
        session["estimated_usd"],
        daily["estimated_usd"],
        session_limit_usd,
        daily_limit_usd,
    )
    return {
        "currency": CURRENCY,
        "cost_kind": COST_KIND,
        "disclaimer": DISCLAIMER,
        "session_estimated_usd": session["estimated_usd"],
        "daily_estimated_usd": daily["estimated_usd"],
        "total_estimated_usd": total["estimated_usd"],
        "session_display": session["display"],
        "daily_display": daily["display"],
        "total_display": total["display"],
        "session_cost_limit_usd": budget.session_limit,
        "daily_cost_limit_usd": budget.daily_limit,
        "cost_budget_allowed": budget.allowed,
        "cost_budget_reason": budget.reason,
        "by_provider": list(total["by_provider"]),
        "cache_hits": total["cache_hits"],
        "unknown_rate_calls": total["unknown_rate_calls"],
        "display": session["display"],
    }
