"""Provider-neutral request and response contracts."""

from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple


@dataclass(frozen=True)
class ProviderRequest:
    provider: str
    model: str
    api_key: str
    base_url: Optional[str]
    messages: List[Dict[str, object]]
    max_tokens: int
    temperature: float = 0.4
    tools: Optional[Tuple[Dict[str, object], ...]] = None


@dataclass(frozen=True)
class ProviderResponse:
    text: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    tool_calls: Tuple[Dict[str, object], ...] = ()

    @property
    def total_tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens


class ProviderAdapter:
    """Minimal provider contract used by future orchestration components."""

    def chat(self, request: ProviderRequest) -> ProviderResponse:
        raise NotImplementedError
