# O.R.I.O.N AI Orchestration Integration Plan

## Purpose

This plan assesses how to add multi-provider AI orchestration to the architecture discovered in `ORION_CURRENT_ARCHITECTURE.md`. It does not implement that system.

The intended providers are Ollama, OpenAI, NVIDIA API/NIM, Google Gemini, Groq, and future providers.

## Existing Components to Reuse

| Existing component | Reuse |
|---|---|
| `luna/brain.py::LunaBrain` | Replace/provider-wrap its provider call logic rather than replacing the public assistant-facing call path in one phase. |
| `luna/brain.py::BrainReply` | Extend with provider/model usage metadata, but preserve existing fields for compatibility. |
| `luna/config.py::LunaConfig` | Add optional orchestration settings while retaining `LUNA_PROVIDER`, `LUNA_MODEL`, and existing API variables. |
| `luna/orchestrator.py::AIOrchestrator` | Keep as the tool-plan coordinator; delegate model selection and provider calls to a new AI router. |
| `luna/memory.py::MemoryStore` | Extend usage tables for cost and route metadata; preserve all existing tables and migrations. |
| `luna/tools.py::ToolRegistry` | Preserve tool registry and permissions; provider-neutral tool schemas should remain here. |
| `luna/permissions.py::PermissionPolicy` | Reuse for provider-triggered tool actions and privacy decisions. |
| `luna/router.py::LocalRouter` | Preserve deterministic local routing before orchestration. |
| `luna/knowledge.py::LocalKnowledgeBase` | Continue to provide local evidence; record source provenance in routed answers. |
| `luna/vision.py` and `BrainReply` | Adapt as one provider capability use case rather than creating a parallel vision orchestrator. |

## Components That Need Modification

### 1. `luna/brain.py`

Split the class responsibilities over phases:

- Keep `ask()` and `ask_vision()` compatibility temporarily.
- Move provider resolution and client construction behind a provider abstraction.
- Introduce provider-neutral request/result types.
- Preserve `COMPACT_SYSTEM_PROMPT`, caching, and memory behavior.
- Return errors as structured results instead of text-prefixed exceptions.

Do not remove the existing public methods until tests and callers are migrated.

### 2. `luna/config.py`

Add optional configuration for:

- Enabled providers
- Default provider/model
- Per-provider API base URL
- Per-provider API key environment variable
- Model aliases
- Budget and rate limits
- Fallback order
- Privacy mode
- Retry policy

Keep existing environment variables as compatibility inputs.

### 3. `luna/orchestrator.py`

It should continue to own tool-plan execution, but provider selection should become injectable.

Recommended boundary:

```text
LunaAssistant
  -> AIOrchestrator
       -> TaskRouter
       -> ProviderRegistry
       -> ToolRegistry
       -> UsageStore
```

### 4. `luna/memory.py`

Additive usage records should cover:

- Provider
- Model
- Route reason
- Prompt/completion/total tokens
- Cost estimate or reported cost
- Latency
- Retry count
- Fallback count
- Privacy classification
- Cache hit
- Timestamp

Do not replace existing `usage_stats` semantics. Add an additive table or columns only after migration tests.

### 5. Renderer and UI

The renderer currently displays provider/model text only. A later usage dashboard phase should reuse the WebSocket bridge and add provider-neutral events rather than embedding provider SDK logic in JavaScript.

## New Components Genuinely Required

| Component | Responsibility |
|---|---|
| `ProviderAdapter` | Provider-neutral HTTP/client contract |
| `ProviderRegistry` | Discover and configure enabled providers |
| `ModelRegistry` | Model metadata, capability, context, cost, and privacy properties |
| `TaskClassifier` | Classify complexity, capability, speed, and privacy requirements |
| `RoutingPolicy` | Select model/provider from task and policy constraints |
| `FallbackPolicy` | Retry and provider fallback with bounded attempts |
| `UsageLedger` | Atomic token/cost/latency persistence |
| `BudgetPolicy` | Session/daily/provider budget enforcement |
| `PrivacyPolicy` | Decide whether local-only, prompt redaction, or cloud providers are allowed |
| `RetryPolicy` | Backoff, timeout, and retryable-error rules |

The exact Python packages and module names should remain implementation decisions for the approved roadmap phase. These components are not needed for a provider adapter-only first slice.

## Provider Abstraction

```mermaid
classDiagram
  class ProviderAdapter {
    <<interface>>
    +resolve_model(alias)
    +chat(request)
    +health_check()
  }
  class OllamaAdapter
  class OpenAIAdapter
  class GeminiAdapter
  class HuggingFaceAdapter
  class NvidiaNimAdapter
  class GroqAdapter

  ProviderAdapter <|-- OllamaAdapter
  ProviderAdapter <|-- OpenAIAdapter
  ProviderAdapter <|-- GeminiAdapter
  ProviderAdapter <|-- HuggingFaceAdapter
  ProviderAdapter <|-- NvidiaNimAdapter
  ProviderAdapter <|-- GroqAdapter
```

The existing OpenAI-compatible clients can minimize early work for Ollama, Gemini, Hugging Face, OpenAI, NVIDIA NIM, and Groq if their endpoints and schemas remain compatible. Provider-specific transformations must still be isolated rather than embedded in `LunaBrain`.

## Model Registry

The registry should store metadata instead of hard-coding provider preferences throughout the code.

Minimum model fields:

- Stable alias
- Provider ID
- Provider model ID
- Supported capabilities
- Context limit
- Output limit
- Tool-call support
- Vision support
- Thinking/reasoning support
- Local/cloud classification
- Relative speed and quality tiers
- Input/output cost
- Enabled state

Model registry entries should be configuration-driven and validated at startup.

## Intelligent Routing

Routing should happen after deterministic local routing and hard-query handling. It should classify a request before provider selection.

Recommended routing inputs:

- Task type: chat, coding, math, summarization, tool use, vision, research
- Complexity: simple, medium, complex
- Sensitivity: local-only, general, public, credential-bearing
- Capability needs: tools, vision, long context, structured output
- Latency preference
- Cost/budget preference

Routing outputs:

- Primary model/provider
- Ordered fallbacks
- Requested token limit
- Privacy decision
- Classification reason

The initial implementation should be deterministic and explainable. ML or embeddings can be added only after deterministic routing proves insufficient.

## Provider Fallback and Retry

Use an explicit chain:

```text
validate policy
  -> select primary
  -> call provider
  -> retry retryable errors within same provider
  -> try next compatible fallback
  -> return structured exhaustion/offline result
```

Fallback compatibility rules:

- Do not send a tool schema to a model that does not support tools.
- Do not send images to a model that does not support vision.
- Do not send context above the model limit.
- Do not fall back across privacy boundaries.
- Do not retry unsafe tool calls; tool execution remains separate and capped.

## Cost, Token, and Budget Controls

Existing token metrics are reusable but incomplete.

Recommended hierarchy:

- Request token estimate
- Provider/model reported usage
- Session totals
- Daily totals
- Provider totals
- Optional model/route budgets
- Hard or soft budget behavior

Cost calculation requires provider/model pricing entries or provider-reported values. Never use hard-coded generic cost estimates for billing decisions. Initial UI can display estimated cost separately from confirmed usage.

## Privacy Controls

Provider routing must not weaken existing sensitive-query handling.

Minimum controls:

- Local-only mode
- Cloud fallback disabled
- Explicit provider consent
- Secrets excluded from provider prompts
- Personal memory restricted by active context
- Tool/file content marked untrusted
- PIN and authentication content blocked
- Optional redaction hook before cloud calls

The orchestrator must expose whether data was sent to local or external providers.

## Integration Points

```mermaid
flowchart TD
  A[LunaAssistant] --> B[Deterministic route]
  B --> C[Task classifier]
  C --> D[Privacy policy]
  D --> E[Capability/cost router]
  E --> F[Provider registry]
  F --> G[Provider adapter]
  G --> H[Token/usage ledger]
  G --> I[Fallback/retry policy]
  A --> J[Tool orchestrator]
  J --> K[Permission policy]
  K --> L[Tool registry]
  J --> G
```

## Compatibility Issues

1. Environment names remain `LUNA_*`, but the UI and product name use O.R.I.O.N.
2. `LunaBrain.resolve_provider()` currently assumes a single provider and model.
3. OpenAI response usage fields may differ by provider.
4. Tool-call schemas and function result formats vary by provider.
5. Vision message schemas vary.
6. Ollama model IDs differ from cloud model IDs.
7. Hugging Face and provider availability can change without application deployment.
8. SQLite schema migrations must preserve existing cache/fact/history data.
9. Existing tests construct `LunaBrain` directly and will need compatibility updates.
10. The Tkinter GUI and renderer both consume `LunaAssistant`; provider changes should remain behind the Python boundary.

## Security Implications

- API keys must remain in environment variables or OS credential storage, never in model registry data or renderer code.
- Provider responses can contain prompt-injection text; existing untrusted evidence handling must remain.
- Tool calls must remain deny-by-default until explicitly registered.
- Provider fallback must not bypass privacy or permission policy.
- Usage logs must not store prompts or secrets.
- Provider/model metadata must be locally editable but not executable.
- Health-check/network calls must be bounded and not log credentials.

## Recommended Implementation Sequence

1. Introduce provider-neutral request/result types and adapter interfaces while retaining `LunaBrain.ask()` compatibility.
2. Extract existing Ollama, Hugging Face, Gemini, and OpenAI calls into adapters.
3. Add model metadata registry and explicit enable/configuration.
4. Add NVIDIA NIM and Groq adapters as provider-specific focused phases.
5. Add deterministic task classification and routing.
6. Add provider fallback/retry and structured failures.
7. Add usage/cost/budget persistence and dashboard events.
8. Add privacy controls and per-provider consent.
9. Integrate vision, tool calls, and streaming after core routing tests pass.

## Recommended Folder Evolution

Do not create a new parallel assistant package. Extend `luna/` unless a phase proves package boundaries are required.

Suggested future shape:

```text
luna/
  ai/
    adapters/
    registry.py
    router.py
    classifier.py
    policies.py
    usage.py
```

This folder structure is a recommendation, not an instruction to create it before adapter extraction is complete.
