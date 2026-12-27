"""Static model registry and capability metadata for O.R.I.O.N."""

from dataclasses import dataclass
from typing import Iterable, Optional, Tuple


@dataclass(frozen=True)
class ModelMetadata:
    alias: str
    provider: str
    model_id: str
    capabilities: Tuple[str, ...] = ("chat",)
    context_tokens: Optional[int] = None
    output_tokens: Optional[int] = None
    enabled: bool = True

    def supports(self, capability: str) -> bool:
        return capability in self.capabilities


class ModelRegistry:
    """Resolve stable aliases while preserving provider-custom model IDs."""

    def __init__(self, models: Iterable[ModelMetadata] = ()) -> None:
        self._models = tuple(models)
        self._by_alias = {
            model.alias.lower(): model
            for model in self._models
        }
        self._by_provider_model = {
            (model.provider, model.model_id.lower()): model
            for model in self._models
        }

    @classmethod
    def default(cls) -> "ModelRegistry":
        return cls(
            (
                ModelMetadata(
                    alias="ollama-default",
                    provider="ollama",
                    model_id="llama3.2:3b",
                    capabilities=("chat", "tools"),
                ),
                ModelMetadata(
                    alias="qwen-hf",
                    provider="huggingface",
                    model_id="Qwen/Qwen2.5-7B-Instruct",
                    capabilities=("chat", "tools"),
                    context_tokens=32768,
                ),
                ModelMetadata(
                    alias="gemini-flash-lite",
                    provider="gemini",
                    model_id="gemini-2.5-flash-lite",
                    capabilities=("chat", "tools", "vision"),
                    context_tokens=1000000,
                ),
                ModelMetadata(
                    alias="openai-mini",
                    provider="openai",
                    model_id="gpt-4o-mini",
                    capabilities=("chat", "tools", "vision"),
                    context_tokens=128000,
                ),
                ModelMetadata(
                    alias="groq-llama",
                    provider="groq",
                    model_id="llama-3.3-70b-versatile",
                    capabilities=("chat", "tools"),
                    context_tokens=128000,
                ),
            )
        )

    def resolve(self, provider: str, requested: str = "") -> str:
        provider = provider.strip().lower()
        alias_or_model = requested.strip()
        if not alias_or_model:
            return ""

        by_alias = self._by_alias.get(alias_or_model.lower())
        if by_alias is not None:
            if by_alias.provider != provider:
                return alias_or_model
            if not by_alias.enabled:
                return ""
            return by_alias.model_id

        known = self._by_provider_model.get((provider, alias_or_model.lower()))
        if known is not None and known.enabled:
            return known.model_id

        return alias_or_model

    def get(self, provider: str, model_id: str) -> Optional[ModelMetadata]:
        key = (provider.strip().lower(), model_id.strip().lower())
        return self._by_provider_model.get(key)

    def get_by_alias(self, alias: str) -> Optional[ModelMetadata]:
        return self._by_alias.get(alias.strip().lower())
