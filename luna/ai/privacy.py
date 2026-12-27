"""Privacy and provider enablement policy for O.R.I.O.N."""

from dataclasses import dataclass
from typing import Iterable, Mapping


LOCAL_PROVIDERS = {"ollama", "none", "offline", "cache"}
CLOUD_PROVIDERS = {"huggingface", "gemini", "openai", "nvidia", "groq"}


@dataclass(frozen=True)
class PrivacyDecision:
    allowed: bool
    provider: str
    reason: str


class PrivacyPolicy:
    """Apply privacy mode and per-provider enablement before provider calls."""

    def __init__(
        self,
        mode: str = "balanced",
        disabled_providers: Iterable[str] = (),
    ) -> None:
        clean = mode.strip().lower()
        self.mode = clean if clean in ("local-only", "balanced", "cloud") else "balanced"
        self.disabled_providers = {
            provider.strip().lower()
            for provider in disabled_providers
            if provider.strip()
        }

    def evaluate(self, provider: str) -> PrivacyDecision:
        clean = provider.strip().lower()
        if clean in self.disabled_providers:
            return PrivacyDecision(
                False,
                clean,
                f"Provider '{provider}' is disabled.",
            )
        if self.mode == "local-only" and clean in CLOUD_PROVIDERS:
            return PrivacyDecision(
                False,
                clean,
                "Local-only privacy mode blocks cloud providers.",
            )
        return PrivacyDecision(
            True,
            clean,
            "Provider is allowed by privacy policy.",
        )
