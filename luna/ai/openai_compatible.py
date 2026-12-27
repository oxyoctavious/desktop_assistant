"""OpenAI-compatible provider adapter backed by the existing OpenAI client factory."""

import json
from typing import Callable, Optional, Any

from luna.ai.base import ProviderAdapter, ProviderRequest, ProviderResponse


class OpenAICompatibleProviderAdapter(ProviderAdapter):
    def __init__(
        self,
        client_factory: Callable[[str, Optional[str], Optional[str]], Any],
    ) -> None:
        self._client_factory = client_factory

    def chat(self, request: ProviderRequest) -> ProviderResponse:
        client = self._client_factory(request.api_key, request.base_url, request.provider)
        params = {
            "model": request.model,
            "messages": request.messages,
            "max_tokens": request.max_tokens,
            "temperature": request.temperature,
        }
        if request.tools:
            params["tools"] = [dict(tool) for tool in request.tools]

        response = client.chat.completions.create(**params)
        choice = response.choices[0].message
        text = (choice.content or "").strip()

        usage = getattr(response, "usage", None)
        prompt_t = int(getattr(usage, "prompt_tokens", 0) or 0)
        comp_t = int(getattr(usage, "completion_tokens", 0) or 0)

        parsed_tools = []
        raw_calls = getattr(choice, "tool_calls", None) or []
        for call in raw_calls:
            fn = getattr(call, "function", None)
            if fn:
                try:
                    arguments = json.loads(fn.arguments or "{}")
                except json.JSONDecodeError:
                    arguments = {}
                parsed_tools.append(
                    {
                        "id": getattr(call, "id", ""),
                        "name": fn.name,
                        "arguments": arguments,
                    }
                )

        return ProviderResponse(
            text=text,
            prompt_tokens=prompt_t,
            completion_tokens=comp_t,
            tool_calls=tuple(parsed_tools),
        )
