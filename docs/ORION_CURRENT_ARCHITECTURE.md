# O.R.I.O.N Current Architecture

## Audit Scope and Confidence

This document describes the repository as it existed on `dev` at the time of audit. It is based on source inspection, test execution, and Git history. A `Verified` statement means the behavior is present in source and/or covered by tests. An `Assumed` or `Not Verified` statement means it was not exercised end to end.

- Audit branch: `dev`
- Baseline tests: `84 passed`
- Working-tree condition: `.env` is the only observed local modification; secrets were not inspected or changed.
- Repository/package name: the product-facing name is O.R.I.O.N, while Python modules, database paths, environment names, and some UI identifiers still use `Luna` or `luna`.

## Executive Summary

O.R.I.O.N is a Windows-oriented desktop assistant built around a Python coordinator, a local SQLite memory store, a deterministic local command router, an OpenAI-compatible provider client, bounded tool orchestration, and a Three.js renderer connected through a loopback WebSocket bridge.

Verified capabilities include local tasks and notes, contextual facts, local document search, web lookup, timers and reminders, telemetry, PIN protection, allowlisted application launches, bounded Office document reading, screen/camera vision capture, voice recognition, neural and fallback TTS, and native or browser HUD launch.

The current AI layer is not yet a multi-provider orchestration framework. `LunaBrain` provides one selected provider per request and has support for Ollama, Hugging Face, Gemini, and OpenAI-compatible APIs. `AIOrchestrator` coordinates tool calls, but it has no model registry, task-classification engine, cost model, privacy policy engine, provider budget, or automatic provider fallback chain.

## Actual Project Structure

```text
desktop_assistant/
├── main.py                    # LunaAssistant coordinator and CLI entry point
├── renderer_app.py            # Primary O.R.I.O.N browser/WebView2 launcher
├── Gui.py                     # Tkinter legacy/fallback GUI
├── luna/
│   ├── auth.py                # PIN session and lockout
│   ├── brain.py               # Provider resolution and LLM calls
│   ├── briefing.py            # Scheduled local morning digest
│   ├── brand.py               # ORION/Luna branding helpers
│   ├── config.py              # Environment-backed configuration
│   ├── computer_agent.py      # Allowlisted application launcher
│   ├── desktop_window.py      # Native WebView2/window launcher
│   ├── knowledge.py           # BM25 local knowledge search
│   ├── memory.py              # SQLite turns, facts, cache, usage
│   ├── notify.py              # Windows notifications
│   ├── office.py              # Read-only XLSX/DOCX extraction
│   ├── orchestrator.py        # Bounded tool-call plan execution
│   ├── permissions.py         # Tool permission policy
│   ├── renderer_bridge.py     # Loopback WebSocket event bridge
│   ├── router.py              # Deterministic zero-token routing
│   ├── system_ops.py          # Local OS/app actions
│   ├── telemetry.py           # CPU/RAM/disk/battery/network
│   ├── timers.py              # Timers, reminders, Pomodoro
│   ├── tools.py               # Tasks, notes, files, web, tool schemas
│   ├── vision.py              # Screen and camera capture
│   └── voice.py               # Microphone recognition and TTS
├── renderer/
│   ├── index.html
│   ├── package.json
│   └── src/
│       ├── main.js
│       ├── neuralOrb.ts
│       ├── neuralSphere.ts
│       └── orbStates.ts
├── tests/                     # 19 test modules, 84 passing baseline tests
├── data/luna.db               # Runtime SQLite database
└── .github/
    ├── GIT_WORKFLOW.md
    ├── copilot-instructions.md
    └── skills/git-workflow/SKILL.md
```

Generated folders, virtual environments, caches, and dependencies were excluded from architectural recommendations.

## Technology Stack

| Area | Technology |
|---|---|
| Backend | Python 3, dataclasses, standard library |
| LLM API | OpenAI Python client using OpenAI-compatible endpoints |
| Local LLM | Ollama OpenAI-compatible `/v1` API |
| Cloud providers | Hugging Face Router, Gemini OpenAI-compatible endpoint, OpenAI |
| Persistence | SQLite |
| Voice recognition | `SpeechRecognition`, Google recognition service, PyAudio |
| Text-to-speech | Edge TTS, Windows SAPI, pyttsx3 |
| Desktop window | Edge WebView2 through pywebview |
| Renderer | Three.js, Vite, WebGL2 |
| IPC | WebSocket on `127.0.0.1:8765` |
| Desktop automation | `pyautogui`, allowlisted `subprocess.Popen` |
| Tests | pytest, fakes/mocks/temp databases |

## Application Entry Points

### Primary Launcher

`renderer_app.py` is the current primary desktop experience. It:

1. Checks Node/Vite availability.
2. Starts or uses the loopback WebSocket bridge.
3. Starts `LunaAssistant(require_wake_word=True)`.
4. Starts the Vite server when needed.
5. Opens WebView2 or a browser window.
6. Runs continuous wake-word listening and normal text query handling.

### Text and Voice CLI

`main.py` provides `LunaAssistant`, `run_text_cli()`, and `run_voice_cli()`. It also accepts `--voice`.

### Legacy GUI

`Gui.py` is a Tkinter fallback with text, voice, quick actions, and TTS. It is not the primary documented launch path.

## Core Request Execution Flow

```mermaid
flowchart TD
  U[Text or voice input] --> W{Wake word required?}
  W -->|Inactive| Z[Ignore]
  W -->|Active| V[Vision request?]
  V -->|Screen/camera| BV[Capture and ask vision provider]
  V -->|No| C[Compound local router]
  C -->|Matched| R[Return local response]
  C -->|No| S[Auth / memory / knowledge / system / timers / router / direct tools]
  S -->|Matched| R
  S -->|No| H{Hard query and web search enabled?}
  H -->|Yes| K[Local knowledge / DuckDuckGo evidence]
  K --> O[Provider call or evidence fallback]
  H -->|No| D[Tool schema selection]
  D --> A[AIOrchestrator]
  A --> M[LunaBrain.ask]
  M --> P[Selected provider]
  P --> T{Tool calls returned?}
  T -->|Yes| E[Permission and ToolRegistry execution]
  E --> F[Optional synthesis call]
  T -->|No| R
  F --> R
```

Routing priority is significant: local and deterministic handlers run before provider calls, preserving zero-token behavior for supported commands.

## Module Relationships

```mermaid
flowchart LR
  Entry[renderer_app.py / main.py / Gui.py] --> Assistant[LunaAssistant]
  Assistant --> Router[LocalRouter]
  Assistant --> Memory[MemoryStore]
  Assistant --> Knowledge[LocalKnowledgeBase]
  Assistant --> Tools[ToolRegistry]
  Assistant --> System[SystemController]
  Assistant --> Timers[TimerManager]
  Assistant --> Voice[VoiceIO]
  Assistant --> Vision[VisionCapture]
  Assistant --> Brain[LunaBrain]
  Assistant --> Orch[AIOrchestrator]
  Orch --> Brain
  Orch --> Tools
  Tools --> Office[OfficeDocumentReader]
  Tools --> Permissions[PermissionPolicy]
  Tools --> System
  System --> Computer[ComputerAgent]
  Entry --> Bridge[RendererBridge]
  Bridge --> Web[Three.js/Vite UI]
  Entry --> Window[Desktop WebView2 or browser]
```

## Provider and AI Architecture

`LunaBrain` is the central provider adapter. It exposes one provider selection result:

```text
(provider, model, api_key, base_url)
```

Supported provider resolution:

- `ollama`: OpenAI-compatible Ollama `/v1` endpoint; probes `/api/tags` and optionally auto-selects a preferred installed model.
- `huggingface`: Hugging Face Router, requiring `HF_TOKEN`.
- `gemini`: Gemini OpenAI-compatible endpoint, requiring `GEMINI_API_KEY`.
- `openai`: OpenAI-compatible endpoint, requiring `OPENAI_API_KEY`.
- `none/offline`: local fallback response or deterministic handlers.
- `auto`: Ollama first, then Hugging Face, Gemini, and optional OpenAI when online fallback is requested.

The provider uses one OpenAI-compatible client factory and a shared `BrainReply` dataclass. Text and vision calls are implemented separately. Tool schemas are selected from the user query and passed to `AIOrchestrator`.

Provider limitations:

- `LunaBrain` does not implement NVIDIA NIM or Groq provider adapters.
- NVIDIA Nemotron Ultra cannot be selected as a provider unless an Ollama/OpenAI-compatible endpoint happens to expose it with suitable client compatibility.
- Provider fallback is limited to provider selection, and is not retry-based.
- An individual request failure does not automatically try another provider.
- There is no model capability registry or complexity classifier.
- Vision capability is not verified per model.

## Tool Architecture

`ToolRegistry` combines direct deterministic tool handling with on-demand OpenAI tool schemas.

Verified direct tools include tasks, notes, clipboard, safe-file reading, Office reading, and web lookup. The on-demand schema set also includes application launch.

`AIOrchestrator`:

- Calls `LunaBrain.ask()` with selected schemas.
- Limits tool calls to `LUNA_MAX_TOOL_CALLS`.
- Validates call dictionaries.
- Dispatches through `ToolRegistry`.
- Stops after denial or failure.
- Performs one bounded synthesis call for tool output that needs interpretation.

`PermissionPolicy` has READ, PREPARE, EXECUTE, and RESTRICTED levels. Direct matches and model tool dispatch are registered. Existing `SystemController` actions remain governed by their separate PIN/auth behavior and are not fully represented in the permission/audit interface.

## Memory and Persistence

SQLite is the primary persistence layer. `MemoryStore` manages:

- Scoped conversation history
- Scoped response cache
- Long-term facts in `general`, `personal`, and `professional` contexts
- Prompt/completion token usage
- Cache-hit and LLM-call counts
- Active context setting

Additive migrations preserve legacy rows and migrate them to `general`.

The database path defaults to `data/luna.db`. `ToolRegistry` shares this database for tasks, notes, and tool-audit metadata. `TimerManager` and `MorningDigest` also use SQLite tables on this database. Tool audit writes contain action, permission, outcome, and time only; arguments and content are not persisted.

```mermaid
erDiagram
  MESSAGES {
    int id PK
    text role
    text content
    text context
    real created_at
  }
  RESPONSE_CACHE {
    text query_hash PK
    text normalized_query
    text response_text
    real created_at
    text context PK
  }
  USAGE_STATS {
    int id PK
    text provider
    text model
    int prompt_tokens
    int completion_tokens
    int cached_hit
    real created_at
  }
  FACTS {
    int id PK
    text fact_text
    text keywords
    real updated_at
    text context
    text source
  }
  TASKS {
    int id PK
    text title
    int done
    real created_at
  }
  NOTES {
    text title PK
    text content
    real updated_at
  }
  TOOL_AUDIT {
    int id PK
    text action
    text permission
    text outcome
    real created_at
  }
  APP_SETTINGS {
    text setting_key PK
    text setting_value
  }
```

## Data Flow

```mermaid
sequenceDiagram
  participant U as User
  participant R as Renderer
  participant B as Python Bridge
  participant A as LunaAssistant
  participant M as MemoryStore
  participant L as LunaBrain
  participant P as AI Provider

  U->>R: Submit text or microphone
  R->>B: WebSocket event
  B->>A: handle_event/query
  A->>M: Recall context and history
  A->>A: Zero-token routing
  alt Provider needed
    A->>L: ask()
    L->>M: Cache/context lookup
    L->>P: OpenAI-compatible request
    P-->>L: Reply/tool calls/usage
    L->>M: Cache and usage
  end
  A-->>B: AssistantResponse
  B-->>R: response/state/events
  R-->>U: Transcript, speech state, and orb
```

The sequence shows intended/implemented flow. End-to-end microphone, TTS, native WebView2, and provider behavior require runtime verification on the target Windows PC.

## External Integrations

### Verified integrations

- Ollama local HTTP/OpenAI-compatible API
- Hugging Face Inference Router
- Gemini OpenAI-compatible API
- OpenAI-compatible API
- DuckDuckGo Instant Answer API
- Edge TTS network service
- Google speech recognition
- Windows notifications and SAPI

### Local OS integrations

- Volume keys
- Workstation lock
- Shutdown/restart commands
- Allowlisted app launch
- Clipboard
- Screen/camera capture
- XLSX/DOCX read-only extraction

### Not implemented

- Study database and quiz/flashcard flows
- Integration settings UI
- Calendar, mail, cloud-drive connectors
- Groq
- NVIDIA NIM
- NVIDIA Nemotron-specific provider metadata
- Provider model capability registry
- Source badges for web/local answers

## Security Mechanisms

- `.env` and runtime databases are intended to remain outside Git; `.env` is locally modified and was not included in this audit.
- API keys and PIN are environment-backed.
- PIN authentication uses `hmac.compare_digest`.
- Session timeout and failed-attempt lockout are implemented.
- Destructive system actions require authentication.
- Safe-file reads enforce a resolved path beneath `safe_files_dir`.
- Office archives are size/entry bounded and only read known XLSX/DOCX structures.
- Local app launch is allowlisted.
- Web and file content is labeled untrusted in provider synthesis prompts.
- Tool arguments and document content are excluded from tool-audit database writes.
- Local WebSocket and Vite services bind to loopback addresses.

## Identified Technical Debt

1. Mixed naming: `luna/*`, `luna.db`, `LUNA_*`, and some wake phrases coexist with O.R.I.O.N branding.
2. `LunaBrain` combines provider resolution, API calls, caching, message construction, and usage recording.
3. Provider failures are not retried or failed over automatically.
4. Usage tracks token counts but not provider cost or budget.
5. Provider configuration is mostly single-model environment configuration rather than a registry.
6. The UI has no provider/model selection or usage/dashboard surface.
7. Tool permissions cover a subset of local system actions.
8. `AIOrchestrator` is provider-specific enough to require a future abstraction boundary.
9. Multiple entry points duplicate assistant setup and some TTS/UI behavior.
10. Some documentation still describes the prior LUNA architecture and may overstate verified end-to-end behavior.
11. Vision request model capability is not constrained in configuration.
12. `LocalKnowledgeBase` remains shared across memory contexts.

## Architectural Risks

- An API key or provider config could accidentally change routing because `auto` resolution is implicit.
- Provider-specific response schemas can differ even through OpenAI-compatible endpoints.
- Provider availability checks do not guarantee model availability or tool support.
- Tool synthesis can spend extra tokens after a tool call.
- Long context and 1M-token models require a separate context-budget and privacy policy.
- Mixed test/base-code naming could cause compatibility mistakes during provider work.
- Native desktop and microphone behavior depends on Windows runtime components and may not be reproducible in CI.

## Git Evolution Findings

Git history supports these current-state conclusions:

- `dev` is the active development branch.
- The recent branch history is dominated by the ORION rebrand, the Three.js/OpenUltron-inspired HUD, WebView2 launcher, vision capture, and wake-word work.
- The old LUNA branding remains in implementation names; this is incremental evolution, not a complete rename.
- The provider, memory, tool, permission, and orchestration foundation was added before the ORION UI evolution.
- `main` remains the release branch and `dev` is the integration branch according to repository policy.

Only uncommitted `.env` modification was observed, and it was left untouched.
