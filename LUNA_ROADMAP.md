# LUNA — Product and Upgrade Roadmap

This file is the persistent project brief for making LUNA a useful daily work and learning assistant. Update it whenever scope, architecture, or implementation status changes so work can resume from a reliable record.

## Product goal

Make LUNA a dependable desktop companion for everyday work and learning, with a clean 3D robotic interface, natural voice and text interaction, useful work and study flows, and integrations the user can individually turn on or off.

## Current verified baseline

- **Backend:** Python `LunaAssistant` in `main.py` coordinates authentication, deterministic local commands, SQLite-backed memory, tasks and notes, timers, telemetry, local knowledge search, tools, and AI-provider calls.
- **Providers:** `LunaBrain` supports Ollama, Hugging Face, Gemini, optional OpenAI, and an offline fallback. Auto mode prefers Ollama, then Hugging Face, then Gemini.
- **Voice:** `luna/voice.py` provides microphone capture through SpeechRecognition/Google recognition and queued speech through Windows SAPI with a `pyttsx3` fallback. Recognition uses ambient-noise calibration and a 12-second phrase limit.
- **3D interface:** `renderer/` uses Three.js; `renderer_app.py` starts Vite and the Python service. A local WebSocket bridge carries UI events and commands. The browser UI supports typed queries and microphone requests.
- **Particle orb interface:** `renderer/src/particle_orb.js` renders a GPU-animated particle cloud inspired by the product reference. The entrance animation gathers particles into the orb; speaking, thinking, listening, pointer movement, and assistant replies each affect its motion and color. Thinking uses a faster internal swirl and a moving violet pulse to distinguish it from idle. A compact message bar and unobtrusive text response keep chat readable without large response cards or shortcut menus. Reduced-motion preferences skip the entrance and soften movement.
- **Legacy UI:** `Gui.py` remains as a Tkinter fallback. The browser-based Three.js UI is the intended primary interface.
- **Persistence and sources:** SQLite stores chat/memory/tasks/notes; local knowledge search indexes files in the configured notes folder. Existing web lookup uses DuckDuckGo Instant Answer.
- **Question routing:** Deterministic identity and system-info requests accept minor spelling errors. Short, typoed factual questions can reach web lookup; open-ended answers still require a configured AI provider or useful web results.
- **Known limits:** The 3D renderer is a browser surface rather than a native embedded window. Some dependency and platform behavior is environment-dependent. Do not claim an integration or runtime behavior works until exercised end to end.

## Agreed product direction

1. **Balanced work and learning:** Prioritize both daily productivity and skill-building.
2. **Work tools:** Improve document and clipboard assistance; make task capture, notes, and daily planning easy to use.
3. **Learning mode:** Explain topics, answer follow-up questions, quiz the user, generate flashcards, and retain study progress locally.
4. **Source choice:** Use local files/notes and use web search when helpful. Make the source of retrieved information visible.
5. **Integrations:** Keep integrations in scope and provide a separate on/off toggle for each. Do not hard-code “always connected.” The exact service list and authentication approach remain to be selected before implementation.
6. **Data and accounts:** Keep learning progress and app data local by default. External account connections such as calendar, mail, and cloud drives are candidates, not yet approved service-specific decisions.
7. **Interface:** Keep the 3D assistant as the primary experience; use focused Work, Study, and Quick Ask entry points instead of requiring command memorization. Preserve voice access and provide readable text responses.

## Implementation milestones

### 0. Stabilize the primary 3D application

- Make the browser UI the normal launch path and retain Tkinter as a fallback during transition.
- Verify app startup, backend connection, text request/response, microphone capture, TTS, timer alerts, particle-orb rendering, and graceful shutdown together.
- Improve startup/dependency errors so missing Python or Node packages produce actionable messages.
- Keep the user-provided GLB local unless repository publication is explicitly approved; avoid accidental model changes or duplicate large copies.

### 1. Daily work workflows

- Add a Work home view with a daily plan, pending tasks, quick note capture, and timers.
- Polish document and clipboard flows: preview the selected content, summarize/explain/rewrite on request, and identify the source in the response.
- Preserve existing task/note tables and command behavior; use additive SQLite migrations if persistence changes are needed.

### 2. Learning workflows

- Add a Study view for topic explanations, guided follow-up questions, quizzes, and flashcards.
- Save study topics, answers, and progress in local SQLite so sessions can resume after restart.
- Keep LLM calls bounded and retain offline behavior for local commands; clearly indicate when a study feature needs an AI provider.

### 3. Integration framework and controls

- Add an Integrations settings view with an independent enabled/disabled control for each configured connector.
- Store non-secret enablement preferences locally; keep credentials in the OS credential store or environment configuration, never in the UI bundle or committed files.
- Show connection state and failure reasons; turning a connector off must stop its use without breaking local features.
- Confirm the exact services, permissions, and data flows with the user before connecting accounts.

### 4. Polish, accessibility, and release readiness

- Refine layout, keyboard navigation, microphone/TTS feedback, loading states, error recovery, and small-window behavior.
- Keep the avatar/rendering layer decoupled from assistant routing and integration logic.
- Document install, launch, configuration, model asset handling, backup, and troubleshooting.

## Architecture constraints

- Treat Python `LunaAssistant` as the authority for command handling, provider selection, memory, and system tools.
- Keep the renderer as a presentation and input layer connected through a narrow, versioned local IPC contract.
- Keep integration adapters modular and gated by their own setting; no connector may be required for core local operation.
- Preserve existing SQLite data and protected OS action checks. Use migrations for schema changes; never delete user data as part of an upgrade.
- Do not add dependencies without recording their purpose, platform requirements, and fallback behavior here and in the dependency manifest.
- Do not commit secrets, local databases, caches, virtual environments, or model assets without explicit authorization.

## Acceptance and verification checklist

- Existing tests pass; new work has focused tests for backend behavior, persistence/migrations, renderer event handling, and integration enable/disable behavior.
- Smoke-test clean startup and shutdown on Windows, with and without the GLB, microphone, TTS, and AI-provider credentials available.
- Confirm Work and Study data survives restart and remains local unless a selected integration explicitly sends data elsewhere.
- Confirm every integration can be disabled independently and local assistant features still work while all integrations are off.
- Verify source labels for local-file and web-derived answers and verify errors are readable rather than silent.
- Manually check keyboard-only interaction, text scaling/layout, and visible listening/thinking/speaking states.

## Current project status

- **Complete in code:** Existing Python assistant features; Three.js particle-orb renderer; Python/browser WebSocket bridge; basic text and microphone controls; local TTS/voice recognition foundations.
- **Milestone 0 in progress:** Added a Windows start guide and tightened startup diagnostics. The current inspected virtual environment has Vite; microphone/TTS and full query flow are not yet verified end to end.
- **Needs end-to-end verification:** Install project requirements in the launch environment; start primary launcher; verify text query round trip, voice/TTS on the target PC, animated particle-orb states, and clean shutdown.
- **Milestone 1 in progress:** Added compact 3D work shortcuts for daily plan, tasks, notes, and clipboard summary. Added natural “daily plan” aliases that reuse the existing briefing handler.
- **Phase 1 in progress:** Added explicit READ/PREPARE/EXECUTE/RESTRICTED permission types and a deny-by-default model-tool dispatch policy. Known task/note writes are tagged EXECUTE; unknown and restricted tool names are blocked. Model-tool attempts are logged to SQLite by tool name, permission level, outcome, and timestamp; arguments/content are not stored.
- **Phase 1 limit:** This first policy covers `ToolRegistry` direct matches and model tool dispatch; existing `SystemController` actions still use their current PIN checks and are not yet represented in the new permission/audit interface. There is not yet a UI confirmation flow for future sensitive integrations.
- **Phase 1 orchestration:** Extracted provider/tool coordination into `luna/orchestrator.py`. Tool arguments are validated before dispatch, tool calls remain capped at two, and a denied or failed tool stops the current plan. Results needing interpretation are synthesized in a bounded follow-up call.
- **Phase 2 in progress:** Memory now has persisted `general`, `personal`, and `professional` contexts. Explicit context commands scope saved facts, recent conversation turns, retrieval, and response cache; legacy facts/cache rows are migrated into `general` without deletion.
- **Phase 2 limit:** Local document search is still shared across contexts; only conversational facts, history, and cached responses are currently separated. Use `context personal`, `context work`, or `context general` to switch; `remember in personal ...` can explicitly choose a scope.
- **Phase 2 memory controls:** Added scoped memory search and review output with stable IDs, context and source metadata. Users can edit or delete an individual memory by ID; deletion is limited to the active context plus general memories.
- **Phase 3 in progress:** Added `ComputerAgent` as a dedicated allowlisted local application launcher. `SystemController` delegates application starts to it; a structured permissioned `open_application` tool exposes only known app names. Arbitrary executable paths and shell commands are rejected.
- **Phase 4 in progress:** Added bounded, read-only extraction for `.xlsx` and `.docx` files placed under the configured safe files folder. XLSX returns worksheet names and a small cell preview; DOCX returns bounded paragraph text. Standard-library ZIP/XML parsing avoids new dependencies; document output is marked untrusted before LLM synthesis.
- **Phase 4 limit:** This slice does not create or edit Office files, invoke Microsoft Office COM, read legacy `.doc`/`.xls`, or access files outside `safe_files_dir`. Creation/editing requires separate PREPARE/EXECUTE permission design.
- **AI orchestration Phase A complete:** Added a provider-neutral adapter contract and OpenAI-compatible adapter, while preserving `LunaBrain.ask()`, `LunaBrain.ask_vision()`, existing provider selection, caching, and fake-client test compatibility.
- **AI orchestration Phase B complete:** Added a backward-compatible model registry and capability metadata layer; known aliases resolve to provider model IDs while custom model IDs remain supported.
- **AI orchestration Phase C complete:** Added deterministic task classification and a capability-aware routing policy. `LunaBrain` exposes classified provider routes and blocks known registry models missing tool or vision capabilities; custom model IDs remain backward-compatible.
- **AI orchestration Phase D complete:** Added explicit NVIDIA NIM and Groq provider configuration, the `nim` alias, NVIDIA/Groq base-URL overrides, model defaults, and compatibility tests.
- **AI orchestration Phase E complete:** Added bounded retryable provider retries and ordered auto-mode fallback while preserving explicit-provider behavior.
- **AI orchestration Phase F complete:** Added additive usage/budget state, session/daily token limits, usage command reporting, and provider-neutral usage/budget fields on the existing renderer system event while preserving cache and legacy usage summaries.
- **AI orchestration Phase G complete:** Added local-only/balanced/cloud privacy modes and persisted provider enable/disable settings that are enforced before provider calls.
- **Copilot skill coverage complete:** Added repository-specific skills for core assistant engineering, desktop/voice/renderer work, Windows safety/testing, task routing, provider resilience, and budget/privacy/usage UI work.
- **Not implemented yet:** Study flows and progress storage, integration settings/toggles, service-specific connectors, source badges, polished onboarding and settings.
- **Current branch at document creation:** `dev`.

## Decision and progress log

| Date | Decision or progress |
|---|---|
| 2026-12-18 | Agreed to make LUNA useful for both daily work and learning. |
| 2026-12-18 | Learning should include explanations, quizzes/flashcards, and tracked progress. |
| 2026-12-18 | Use local files plus web search when useful. |
| 2026-12-18 | Integrations are in scope and must be individually switchable; exact services remain open. |
| 2026-12-18 | Create and maintain this roadmap as the project continuity record. |
| 2026-12-18 | Added `START_HERE.md`; launcher now checks Node/Vite prerequisites and waits for the Python bridge before opening the UI. |
| 2026-12-18 | Added first daily-work shortcuts in the 3D UI and aliases for the existing daily briefing. |
| 2026-12-18 | Started Phase 1 with typed tool permissions, deny-by-default unknown-tool handling, and metadata-only audit rows. Full suite: 26 passed; one legacy test could not initialize the default ignored app database because this checkout is read-only in the current environment. |
| 2026-12-18 | Extracted bounded AI tool orchestration from `main.py`, including argument validation, stop-on-denial/failure, and focused orchestration tests. |
| 2026-12-18 | Added explicit personal/professional/general memory contexts, context-aware history/cache/fact retrieval, and additive migration of existing records. |
| 2026-12-18 | Added context-aware memory search, provenance display, and edit/delete-by-ID commands. |
| 2026-12-18 | Verified scoped memory, migration, orchestration, permissions, and existing tool tests: 23 passed. |
| 2026-12-18 | Started the local Computer Agent with fixed application allowlisting and structured, permissioned launch calls. |
| 2026-12-18 | Started Office automation with safe-folder read-only `.xlsx`/`.docx` extraction using Python standard library only. |
| 2026-12-21 | Replaced the browser avatar scene with a continuously rotating, assistant-state-reactive word-cloud sphere; retained the existing text, microphone, and backend bridge. |
| 2026-12-23 | Replaced the labeled sphere with a clean GPU particle orb and an entrance animation; assistant states and pointer movement drive distinct particle motion. |
| 2026-12-23 | Improved question handling for minor typos, short factual questions, identity, and system-info requests; open-ended answers still depend on an AI provider or web results. |
| 2026-12-23 | Made assistant reply text visible in the orb interface without restoring the large response card. |
| 2026-12-23 | Made the orb's thinking state easier to distinguish using a faster particle swirl and animated violet pulse. |

When continuing work, update the milestone status, append material decisions to this log, and revise the baseline if implementation changes the verified behavior.
