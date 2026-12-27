# O.R.I.O.N AI Orchestration Development Guide

## Scope

This guide defines how future implementation work should extend the verified O.R.I.O.N architecture. It does not authorize application implementation in the current phase.

## Current Architecture Summary

- `main.py` and `renderer_app.py` instantiate `LunaAssistant`.
- `LunaAssistant` owns routing, memory, tools, provider calls, timers, voice, and vision.
- `luna/router.py` handles deterministic zero-token requests.
- `luna/brain.py` currently owns provider resolution and OpenAI-compatible API calls.
- `luna/orchestrator.py` coordinates bounded tool plans.
- `luna/tools.py` and `luna/permissions.py` execute/guard tool calls.
- `luna/memory.py` persists context, cache, history, and token usage.
- The Three.js UI communicates through `luna/renderer_bridge.py`.

## Proposed Architecture

```mermaid
flowchart LR
  Assistant[LunaAssistant] --> Local[Deterministic Local Router]
  Assistant --> Route[Task Classifier and Routing Policy]
  Route --> Privacy[Privacy Policy]
  Privacy --> Registry[Provider and Model Registry]
  Registry --> Adapter[Provider Adapter]
  Adapter --> Usage[Usage Ledger]
  Assistant --> Tools[Tool Orchestrator]
  Tools --> Permission[Permission Policy]
  Tools --> Adapter
```

Keep `LunaAssistant` as the application authority. Add abstractions below it; do not add provider logic to the renderer or Tkinter UI.

## Module Responsibilities

| Module | Responsibility |
|---|---|
| `LunaAssistant` | Request priority, wake word, memory, deterministic routing, orchestration entry |
| Provider adapters | Translate provider-specific APIs to a shared request/result contract |
| Model registry | Define aliases and model capabilities |
| Routing policy | Choose provider/model/fallback chain |
| Task classifier | Add deterministic complexity and capability hints |
| Privacy policy | Prevent disallowed local/cloud routing |
| Usage ledger | Store token/cost/latency/fallback metrics |
| Budget policy | Apply session, daily, and provider limits |
| Tool orchestrator | Execute and synthesize registered tool plans |

## Integration Strategy

### Compatibility Principle

Preserve existing public behavior until replacements are covered by tests.

Examples:

- Keep `LunaBrain.ask()` and `ask_vision()`.
- Keep `LunaConfig` fields and environment names.
- Keep `BrainReply` fields.
- Keep existing SQLite tables and migration behavior.
- Keep `AIOrchestrator.respond()` behavior.

### Provider Adapter Contract

A provider adapter should accept:

- Provider/model ID
- Messages
- Token limit
- Optional tools
- Optional vision payload
- Timeout/retry settings

It should return:

- Text or structured output
- Tool calls
- Usage values
- Provider/model IDs
- Finish reason
- Structured error

### Ollama

- Continue to use the existing probe and `/api/tags` discovery.
- Preserve auto-model selection as the compatibility fallback.
- Verify tool and vision support per model.
- Keep Ollama a local/cloud classification exception.

### OpenAI

- Extract existing OpenAI-compatible chat call logic.
- Keep `OPENAI_API_KEY` and `LUNA_MODEL`.
- Support tool calling and vision separately.

### Hugging Face

- Preserve `HF_TOKEN` and `HUGGINGFACEHUB_API_TOKEN`.
- Preserve `HF_BASE_URL`.
- Validate tool support before sending schemas.

### Gemini

- Preserve `GEMINI_API_KEY`.
- Preserve the existing OpenAI-compatible base URL.
- Verify provider-specific tool schemas and usage fields.

### NVIDIA NIM

- Add an adapter only after API base URL, authentication, tool, vision, and model compatibility are verified.
- Do not assume NVIDIA Nemotron Ultra is runnable on the local Ollama environment.

### Groq

- Add `GROQ_API_KEY` and an explicit Groq base URL in a provider phase.
- Verify model and tool support in configuration.

## Folder Structure Recommendations

Prefer `luna/ai/` below the existing package:

```text
luna/
  ai/
    __init__.py
    adapters/
      __init__.py
      base.py
      ollama.py
      openai.py
      huggingface.py
      gemini.py
      nvidia_nim.py
      groq.py
    registry.py
    router.py
    classifier.py
    policies.py
    usage.py
```

Do not create this structure until the provider adapter boundary is approved. `LunaBrain` compatibility wrappers should remain during migration.

## Implementation Phases

### Phase A - Provider Abstraction Foundation

Objectives:

- Add shared request/result types.
- Add provider adapter interface.
- Wrap existing provider behavior without changing routing results.

Existing files affected:

- `luna/brain.py`
- `luna/config.py`
- `tests/test_phase2_brain.py`
- Provider-specific tests

New files required:

- Adapter interface module
- Initial adapter modules
- Registry if needed

Dependencies:

- No new provider SDK if OpenAI-compatible endpoints can be used.
- Keep `openai` dependency.

Implementation steps:

1. Define provider-neutral request/reply types.
2. Move client construction to adapter methods.
3. Add compatibility mapping into `BrainReply`.
4. Keep `resolve_provider()` behavior unchanged initially.

Tests:

- Existing Ollama, Hugging Face, Gemini, OpenAI resolution tests
- Adapter fake-client tests
- Usage and cache tests

Acceptance criteria:

- Existing suite passes.
- No provider behavior changes.
- No secret or renderer changes.

### Phase B - Model Registry

Objectives:

- Replace hard-coded provider model defaults with validated registry entries.
- Support provider/model aliases.

Existing files affected:

- `luna/brain.py`
- `luna/config.py`
- `tests/test_huggingface_provider.py`
- `tests/test_phase2_brain.py`

New files required:

- Model registry and configuration validation
- Registry-focused tests

Implementation steps:

1. Add alias resolution with backward compatibility.
2. Add capability metadata.
3. Validate context limits and enabled state.

Tests:

- Unknown alias
- Disabled provider
- Ollama model discovery
- Tool/vision capability mismatch

Acceptance criteria:

- Existing model values continue to work.
- Invalid configuration fails explicitly.

### Phase C - Task Classification and Routing

Objectives:

- Route tasks deterministically using task type and capability needs.

Existing files affected:

- `luna/orchestrator.py`
- `main.py`
- `luna/brain.py`
- `luna/router.py`

New files required:

- Task classifier
- Routing policy
- Routing tests

Implementation steps:

1. Add explicit task context objects.
2. Classify simple/medium/complex and capability requirements.
3. Select primary model and ordered fallbacks.

Tests:

- Local route bypasses classifier
- Coding/tool/vision routes
- Privacy blocks cloud route

Acceptance criteria:

- Routing decisions are logged or inspectable.
- Routing does not change deterministic local commands.

### Phase D - NVIDIA NIM and Groq

Objectives:

- Add provider adapters and configuration.

Existing files affected:

- `luna/config.py`
- `luna/brain.py`
- provider documentation/tests

New files required:

- NVIDIA NIM and Groq adapters
- Registry entries

Tests:

- API-key resolution
- Base URL override
- Structured usage
- Tool/vision capability checks
- Mock provider errors

Acceptance criteria:

- Providers can be selected explicitly.
- Unknown/missing credentials return offline/structured errors.

### Phase E - Retry and Fallback

Objectives:

- Add bounded retry and compatible provider fallback.

Existing files affected:

- `luna/orchestrator.py`
- `luna/brain.py`
- usage storage

New files required:

- Retry/fallback policy
- Fallback tests

Tests:

- Timeout
- 429/rate limit
- Provider unavailable
- Model unavailable
- Privacy violation blocked
- Tool model mismatch blocked

Acceptance criteria:

- At least one compatible fallback is attempted only when policy permits.
- Retry count and fallback count are persisted.

### Phase F - Cost and Budget Dashboard

Objectives:

- Extend usage tracking and expose provider/model statistics.

Existing files affected:

- `luna/memory.py`
- `main.py`
- `renderer_app.py`
- `luna/renderer_bridge.py`
- renderer UI

New files required:

- Usage ledger/adaptive migration
- Dashboard events/components

Tests:

- Additive SQLite migration
- Session/daily/provider totals
- Hard/soft budgets
- Cache usage

Acceptance criteria:

- Existing usage command remains compatible.
- No prompt content is logged.

### Phase G - Privacy and Provider Controls

Objectives:

- Add local-only/cloud/privacy settings and provider dashboard controls.

Existing files affected:

- `luna/config.py`
- `luna/permissions.py`
- `main.py`
- renderer UI

New files required:

- Privacy policy
- Integration settings storage

Tests:

- Local-only mode
- Sensitive prompt block
- Per-provider enable/disable
- Context and memory privacy

Acceptance criteria:

- A provider cannot be selected outside its privacy policy.
- Existing local features work with cloud providers disabled.

## Testing Strategy

Use temp SQLite databases and fake provider clients. Continue preserving the zero API-token test suite.

Required test classes:

- Provider resolution and model aliases
- Adapter response normalization
- Usage normalization
- Tool-call parsing
- Retry/fallback policy
- Budget enforcement
- Privacy policy
- Cache behavior
- Vision capability
- Migration from old SQLite data
- Renderer event handling
- Multi-provider end-to-end fake orchestration

Run:

```powershell
.\.venv\Scripts\python.exe -m pytest -v
cd renderer
npm.cmd run dev
```

The Vite command is useful for manual verification but is not a CI build until a production build script is added.

## Security Requirements

- Never commit `.env`, API keys, provider credentials, databases, or logs.
- Keep API keys in environment variables or an OS credential store.
- Do not expose API keys through WebSocket events or renderer state.
- Mark web/file evidence untrusted.
- Keep tool dispatch deny-by-default.
- Require confirmation for future sensitive or destructive tools.
- Do not persist prompts, tool arguments, file text, clipboard content, or PINs in usage rows.
- Add provider/model metadata but do not allow it to execute code.
- Bound retry count, timeout, token usage, tool calls, and context size.
- Preserve local-only routing for protected/sensitive commands.

## Acceptance Criteria

The complete orchestration system is accepted only when:

- Existing deterministic features continue to work offline.
- Existing provider behavior remains backward compatible.
- Ollama, OpenAI, Hugging Face, Gemini, NVIDIA NIM, and Groq can be configured independently.
- Model capability metadata controls tools, vision, context, and routing.
- Provider fallback occurs only inside policy-compatible routes.
- Token and cost usage are visible and persistent.
- Budget limits stop calls when configured.
- Privacy policy blocks disallowed provider routing.
- Tool permissions remain enforced across providers.
- Renderer and CLI receive provider-neutral results.
- SQLite migrations preserve existing data.
- Focused tests and full suite pass.
- Git and PR workflow is followed.

## Troubleshooting

| Symptom | Likely cause | Check |
|---|---|---|
| Provider not selected | Missing key or Ollama not running | `resolve_provider()`, `.env`, Ollama `/api/tags` |
| Ollama model missing | Model name mismatch | `/api/tags` and `LUNA_MODEL` |
| Tool call ignored | Model lacks tool support or schema mismatch | Registry capability and provider response parsing |
| Vision request fails | Model not vision-capable or provider payload mismatch | Model capability and adapter payload |
| Repeated API calls | Cache/memory keys or missing usage update | Cache table and usage table |
| Cloud call during privacy mode | Privacy policy not consulted | Routing policy integration |
| SQLite migration issue | Existing schema columns/table conflicts | Copy DB; test migration against temp copies |
| WebSocket UI offline | Bridge/port/Vite issue | Port `8765`, port `5173`, and Node availability |
| Native window fallback | WebView2/pywebview unavailable | `--browser` or `LUNA_HUD_BROWSER=1` |

## Future Extensibility

Future providers should require only:

1. A provider adapter.
2. Registry/model metadata.
3. Capability declarations.
4. Configuration entries.
5. Focused tests.
6. Privacy/cost policy entries.

Do not duplicate `LunaAssistant` or `AIOrchestrator` logic for each provider.
