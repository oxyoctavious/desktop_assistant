"""Deterministic task classification and provider capability routing."""

from dataclasses import dataclass
from enum import Enum
from typing import Iterable, Optional, Tuple

from luna.ai.registry import ModelRegistry


class TaskType(str, Enum):
    CHAT = "chat"
    CODING = "coding"
    MATH = "math"
    SUMMARY = "summary"
    TOOL_USE = "tool_use"
    VISION = "vision"
    RESEARCH = "research"


@dataclass(frozen=True)
class TaskClassification:
    task_type: TaskType
    complexity: str
    capabilities: Tuple[str, ...]
    reason: str


@dataclass(frozen=True)
class RouteDecision:
    provider: str
    model: str
    api_key: Optional[str]
    base_url: Optional[str]
    task: TaskClassification
    allowed: bool
    reason: str


class TaskClassifier:
    """Small deterministic classifier; no ML or embedding dependency."""

    def classify(
        self,
        query: str,
        *,
        has_tools: bool = False,
        has_vision: bool = False,
    ) -> TaskClassification:
        lower = query.lower()

        if has_vision:
            task_type = TaskType.VISION
            capabilities = ("chat", "vision")
            reason = "Prompt includes an image and requires vision capability."
        elif has_tools:
            task_type = TaskType.TOOL_USE
            capabilities = ("chat", "tools")
            reason = "Prompt includes registered tools and requires tool capability."
        elif any(word in lower for word in ("code", "python", "javascript", "debug", "refactor", "compile")):
            task_type = TaskType.CODING
            capabilities = ("chat",)
            reason = "Prompt asks for coding or debugging assistance."
        elif any(word in lower for word in ("calculate", "math", "solve", "equation", "formula")):
            task_type = TaskType.MATH
            capabilities = ("chat",)
            reason = "Prompt asks for mathematical reasoning."
        elif any(word in lower for word in ("summarize", "summary", "tldr", "brief")):
            task_type = TaskType.SUMMARY
            capabilities = ("chat",)
            reason = "Prompt asks for summarization."
        elif any(word in lower for word in ("latest", "news", "who is", "search", "look up", "current")):
            task_type = TaskType.RESEARCH
            capabilities = ("chat",)
            reason = "Prompt appears to request current or factual research."
        else:
            task_type = TaskType.CHAT
            capabilities = ("chat",)
            reason = "No specialized capability was detected."

        words = len(lower.split())
        if words >= 35 or task_type in (TaskType.CODING, TaskType.RESEARCH):
            complexity = "complex"
        elif words >= 12:
            complexity = "medium"
        else:
            complexity = "simple"

        return TaskClassification(
            task_type=task_type,
            complexity=complexity,
            capabilities=tuple(capabilities),
            reason=reason,
        )


class RoutingPolicy:
    """Apply model capability metadata to an already resolved provider."""

    def __init__(self, registry: ModelRegistry) -> None:
        self.registry = registry

    def route(
        self,
        provider: str,
        model: str,
        api_key: Optional[str],
        base_url: Optional[str],
        classification: TaskClassification,
    ) -> RouteDecision:
        if provider in ("none", "offline") or not api_key:
            return RouteDecision(
                provider,
                model,
                api_key,
                base_url,
                classification,
                False,
                "No live provider or credentials are available.",
            )

        metadata = self.registry.get(provider, model)
        if metadata is None:
            return RouteDecision(
                provider,
                model,
                api_key,
                base_url,
                classification,
                True,
                "Custom model ID has no registry metadata; capability matching is deferred.",
            )
        if not metadata.enabled:
            return RouteDecision(
                provider,
                model,
                api_key,
                base_url,
                classification,
                False,
                f"Model '{model}' is disabled in the registry.",
            )

        missing = [cap for cap in classification.capabilities if not metadata.supports(cap)]
        if missing:
            return RouteDecision(
                provider,
                model,
                api_key,
                base_url,
                classification,
                False,
                f"Model '{model}' lacks required capability: {', '.join(missing)}.",
            )

        return RouteDecision(
            provider,
            model,
            api_key,
            base_url,
            classification,
            True,
            "Provider and model satisfy the classified task.",
        )
