"""Runtime provider settings overlay for the O.R.I.O.N. HUD sidebar."""

from typing import Any, Mapping, Optional

from luna.integrations import IntegrationSettingsError

PROVIDER_CATALOG = (
    {"id": "ollama", "label": "Ollama", "kind": "local"},
    {"id": "huggingface", "label": "Hugging Face", "kind": "cloud"},
    {"id": "gemini", "label": "Gemini", "kind": "cloud"},
    {"id": "openai", "label": "OpenAI", "kind": "cloud"},
    {"id": "nvidia", "label": "NVIDIA", "kind": "cloud"},
    {"id": "groq", "label": "Groq", "kind": "cloud"},
)
PROVIDER_IDS = tuple(item["id"] for item in PROVIDER_CATALOG)
ALLOWED_PROVIDERS = {"auto", *PROVIDER_IDS}
PRIVACY_MODES = {"local-only", "balanced", "cloud"}
OVERLAY_KEYS = (
    "privacy_mode",
    "llm_provider",
    "llm_model",
    "session_token_budget",
    "daily_token_budget",
    "session_cost_budget_usd",
    "daily_cost_budget_usd",
    "provider_max_attempts",
    "provider_retry_backoff",
    "online_fallback",
    *(f"provider_enabled_{name}" for name in PROVIDER_IDS),
)
SECRET_FIELD_NAMES = {
    "secret",
    "secrets",
    "api_key",
    "api_keys",
    "token",
    "password",
    "credential",
}


class ProviderSettingsError(ValueError):
    """Raised when a settings payload cannot be applied."""


def normalize_provider_id(value: str) -> str:
    clean = (value or "").strip().lower()
    if clean == "hf":
        return "huggingface"
    if clean == "nim":
        return "nvidia"
    return clean


def overlay_value(memory, key: str, default: Optional[str] = None) -> Optional[str]:
    raw = memory.get_app_setting(key)
    if raw is None or raw == "":
        return default
    return raw


def disabled_providers(memory) -> list[str]:
    return [
        name
        for name in PROVIDER_IDS
        if memory.get_app_setting(f"provider_enabled_{name}") == "0"
    ]


def provider_enabled(memory, provider: str, default: bool = True) -> bool:
    raw = memory.get_app_setting(f"provider_enabled_{provider}")
    if raw is None or raw == "":
        return default
    return raw != "0"


def parse_bool(value: Any, default: bool) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in ("1", "true", "yes", "on")


def parse_int(
    value: Any,
    *,
    name: str,
    minimum: int = 0,
    maximum: Optional[int] = None,
) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError) as exc:
        raise ProviderSettingsError(f"{name} must be an integer.") from exc
    if parsed < minimum:
        raise ProviderSettingsError(f"{name} must be at least {minimum}.")
    if maximum is not None and parsed > maximum:
        raise ProviderSettingsError(f"{name} must be at most {maximum}.")
    return parsed


def parse_float(
    value: Any,
    *,
    name: str,
    minimum: float = 0.0,
    maximum: float = 10.0,
) -> float:
    try:
        parsed = float(value)
    except (TypeError, ValueError) as exc:
        raise ProviderSettingsError(f"{name} must be a number.") from exc
    if parsed < minimum:
        raise ProviderSettingsError(f"{name} must be at least {minimum}.")
    if parsed > maximum:
        raise ProviderSettingsError(f"{name} must be at most {maximum}.")
    return parsed


def _provider_status(assistant: Any, provider: str, enabled: bool) -> str:
    brain = assistant.brain
    privacy = brain.privacy_policy.evaluate(provider)
    if not enabled:
        return "disabled"
    if not privacy.allowed:
        return "blocked"
    if provider == "ollama":
        return "online" if brain._ollama_probe(brain.config.ollama_base_url) else "offline"
    if brain._provider_keys(provider):
        return "ready"
    return "missing-key"


def snapshot_provider_settings(assistant: Any) -> dict:
    """Return a secret-free settings payload for the HUD."""
    brain = assistant.brain
    config = assistant.config
    memory = assistant.memory
    resolved_provider, resolved_model, _key, _url = brain.resolve_provider()
    usage = memory.get_usage_summary()
    session_limit = brain.runtime_session_budget()
    daily_limit = brain.runtime_daily_budget()
    budget = memory.get_budget_status(
        session_limit=session_limit,
        daily_limit=daily_limit,
    )
    cost = brain.cost_snapshot()
    providers = []
    for item in PROVIDER_CATALOG:
        enabled = provider_enabled(memory, item["id"])
        providers.append(
            {
                "id": item["id"],
                "label": item["label"],
                "kind": item["kind"],
                "enabled": enabled,
                "status": _provider_status(assistant, item["id"], enabled),
                "has_key": bool(brain._provider_keys(item["id"])),
            }
        )
    payload = {
        "active_provider": brain.runtime_llm_provider(),
        "active_model": overlay_value(memory, "llm_model", config.llm_model) or "",
        "privacy_mode": brain.runtime_privacy_mode(),
        "session_token_budget": session_limit,
        "daily_token_budget": daily_limit,
        "session_cost_budget_usd": brain.runtime_session_cost_budget(),
        "daily_cost_budget_usd": brain.runtime_daily_cost_budget(),
        "provider_max_attempts": brain.runtime_max_attempts(),
        "provider_retry_backoff": brain.runtime_retry_backoff(),
        "online_fallback": brain.runtime_online_fallback(),
        "providers": providers,
        "integrations": assistant.integrations.snapshot(),
        "resolved": {
            "provider": resolved_provider,
            "model": resolved_model,
        },
        "usage": {
            "total_tokens": usage.total_tokens,
            "llm_calls": usage.llm_calls,
            "cache_hits": usage.cache_hits,
            "session_tokens": budget.session_tokens,
            "session_limit": budget.session_limit,
            "daily_tokens": budget.daily_tokens,
            "daily_limit": budget.daily_limit,
            "budget_allowed": budget.allowed,
            "currency": cost["currency"],
            "cost_kind": cost["cost_kind"],
            "disclaimer": cost["disclaimer"],
            "session_estimated_usd": cost["session_estimated_usd"],
            "daily_estimated_usd": cost["daily_estimated_usd"],
            "total_estimated_usd": cost["total_estimated_usd"],
            "session_cost_display": cost["session_display"],
            "daily_cost_display": cost["daily_display"],
            "total_cost_display": cost["total_display"],
            "session_cost_limit_usd": cost["session_cost_limit_usd"],
            "daily_cost_limit_usd": cost["daily_cost_limit_usd"],
            "cost_budget_allowed": cost["cost_budget_allowed"],
            "by_provider": cost["by_provider"],
            "unknown_rate_calls": cost["unknown_rate_calls"],
        },
    }
    return payload


def _validated_overlay(assistant: Any, payload: Mapping[str, Any]) -> dict[str, str]:
    if any(key in SECRET_FIELD_NAMES for key in payload):
        raise ProviderSettingsError("Settings cannot include credential fields.")
    active = normalize_provider_id(
        str(payload.get("active_provider", assistant.brain.runtime_llm_provider()))
    )
    if active not in ALLOWED_PROVIDERS:
        raise ProviderSettingsError(
            "Active provider must be auto, ollama, huggingface, gemini, openai, nvidia, or groq."
        )
    privacy = str(payload.get("privacy_mode", assistant.brain.runtime_privacy_mode())).strip().lower()
    if privacy not in PRIVACY_MODES:
        raise ProviderSettingsError("Privacy mode must be local-only, balanced, or cloud.")
    model = str(payload.get("active_model", overlay_value(assistant.memory, "llm_model", "") or "")).strip()
    if "\n" in model or "\r" in model or len(model) > 120:
        raise ProviderSettingsError("Model name is invalid.")
    session_budget = parse_int(
        payload.get("session_token_budget", assistant.brain.runtime_session_budget()),
        name="Session token budget",
        minimum=0,
    )
    daily_budget = parse_int(
        payload.get("daily_token_budget", assistant.brain.runtime_daily_budget()),
        name="Daily token budget",
        minimum=0,
    )
    session_cost = parse_float(
        payload.get("session_cost_budget_usd", assistant.brain.runtime_session_cost_budget()),
        name="Session cost budget",
        minimum=0.0,
        maximum=10000.0,
    )
    daily_cost = parse_float(
        payload.get("daily_cost_budget_usd", assistant.brain.runtime_daily_cost_budget()),
        name="Daily cost budget",
        minimum=0.0,
        maximum=10000.0,
    )
    attempts = parse_int(
        payload.get("provider_max_attempts", assistant.brain.runtime_max_attempts()),
        name="Retry attempts",
        minimum=1,
        maximum=5,
    )
    backoff = parse_float(
        payload.get("provider_retry_backoff", assistant.brain.runtime_retry_backoff()),
        name="Retry backoff",
        minimum=0.0,
        maximum=10.0,
    )
    online = parse_bool(payload.get("online_fallback"), assistant.brain.runtime_online_fallback())
    enabled_map: dict[str, bool] = {}
    raw_providers = payload.get("providers")
    if isinstance(raw_providers, Mapping):
        for name, enabled in raw_providers.items():
            provider_id = normalize_provider_id(str(name))
            if provider_id not in PROVIDER_IDS:
                raise ProviderSettingsError(f"Unknown provider '{name}'.")
            enabled_map[provider_id] = parse_bool(enabled, True)
    elif isinstance(raw_providers, list):
        for item in raw_providers:
            if not isinstance(item, Mapping):
                raise ProviderSettingsError("Provider list is invalid.")
            provider_id = normalize_provider_id(str(item.get("id") or ""))
            if provider_id not in PROVIDER_IDS:
                raise ProviderSettingsError(f"Unknown provider '{provider_id}'.")
            enabled_map[provider_id] = parse_bool(item.get("enabled"), True)
    elif raw_providers is not None:
        raise ProviderSettingsError("Provider enablement is invalid.")

    overlay = {
        "llm_provider": active,
        "privacy_mode": privacy,
        "session_token_budget": str(session_budget),
        "daily_token_budget": str(daily_budget),
        "session_cost_budget_usd": str(session_cost),
        "daily_cost_budget_usd": str(daily_cost),
        "provider_max_attempts": str(attempts),
        "provider_retry_backoff": str(backoff),
        "online_fallback": "1" if online else "0",
    }
    if model:
        overlay["llm_model"] = model
    for name in PROVIDER_IDS:
        if name in enabled_map:
            overlay[f"provider_enabled_{name}"] = "1" if enabled_map[name] else "0"
    return overlay


def apply_provider_settings(assistant: Any, payload: Mapping[str, Any]) -> dict:
    overlay = _validated_overlay(assistant, payload)
    memory = assistant.memory
    if "llm_model" not in overlay:
        memory.delete_app_setting("llm_model")
    for key, value in overlay.items():
        memory.set_app_setting(key, value)
    assistant.brain.reload_runtime_policies()
    if "integrations" in payload:
        try:
            assistant.integrations.apply(payload.get("integrations"))
        except IntegrationSettingsError as extra:
            raise ProviderSettingsError(str(extra)) from extra
    return snapshot_provider_settings(assistant)


def reset_provider_settings(assistant: Any) -> dict:
    memory = assistant.memory
    for key in OVERLAY_KEYS:
        memory.delete_app_setting(key)
    assistant.brain.reload_runtime_policies()
    assistant.integrations.reset()
    return snapshot_provider_settings(assistant)
