# ORION Provider Resilience Engineer

Use this skill for provider adapter additions, NVIDIA NIM, Groq, provider retry, fallback, health checks, and structured provider failures.

Read these references first:

- `../../../docs/ORION_AI_ORCHESTRATION_INTEGRATION_PLAN.md`
- `../../../docs/ORION_AI_ORCHESTRATION_DEVELOPMENT_GUIDE.md`
- `../../skills/orion-ai-orchestration-engineer/SKILL.md`
- `../../skills/orion-windows-safety-and-tests/SKILL.md`

## Provider Adapter Rules

Each provider adapter is responsible for:

- Authentication
- Base URL resolution
- Request translation
- Response normalization
- Tool-call normalization
- Usage normalization
- Structured error translation
- Optional health check

Provider-specific code must remain outside `LunaAssistant`, `main.py`, renderer code, and UI files.

## Existing Compatibility

Preserve:

- `LunaBrain.ask()`
- `LunaBrain.ask_vision()`
- `ProviderRequest`
- `ProviderResponse`
- `ModelRegistry`
- Existing cache and usage behavior
- `LUNA_*` environment names

## NVIDIA NIM and Groq

Add these providers only after confirming:

- Authentication variable
- Base URL
- OpenAI compatibility or required transformation
- Tool-call format
- Vision format
- Usage fields
- Model list behavior
- Rate-limit behavior

Do not assume NVIDIA Nemotron Ultra is locally runnable or that every Nemotron deployment supports tools or vision.

## Retry Rules

- Retry only timeout, temporary network, rate-limit, and explicitly retryable provider errors.
- Use bounded exponential backoff.
- Never retry denied or executed tool calls.
- Never retry malformed provider response code paths indefinitely.
- Never retry into a provider that violates privacy policy.

## Fallback Rules

Provider fallback is not automatic provider hopping. It requires:

- Ordered fallback metadata
- Capability compatibility
- Privacy compatibility
- Context compatibility
- Budget compatibility
- Tool/vision compatibility

Fallback behavior must stop after a bounded count and return a structured offline/error result.

## Structured Errors

Provider failures should distinguish:

- Not configured
- Provider unreachable
- Authentication failure
- Model unavailable
- Rate limited
- Timeout
- Invalid response
- Capability mismatch
- Privacy denied
- Budget denied

Do not return only a text string that begins with `AI request failed`.

## Usage Tracking

Normalize provider usage to:

- Prompt tokens
- Completion tokens
- Total tokens
- Cache hit status
- Provider
- Model
- Retry count
- Fallback count
- Latency
- Success/failure

Do not log secrets, prompts, tool arguments, file text, or clipboard content.

## Testing

Mock provider clients and test:

- Missing credentials
- Timeout
- Provider unavailable
- 429/rate limit
- Invalid model
- Invalid response
- Tool-call parsing
- Vision payload parsing
- Compatible fallback
- Privacy-denied fallback
- Tool/vision capability mismatch
- Retry exhaustion

Run:

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

## Acceptance

A provider/resilience change is complete when:

- Existing provider behavior remains compatible.
- Failures are structured.
- Retry and fallback counts are bounded.
- Privacy and capability rules are enforced.
- Usage data contains no secrets or prompt content.
- Focused tests pass.
- A provider PR to `dev` is ready immediately.

