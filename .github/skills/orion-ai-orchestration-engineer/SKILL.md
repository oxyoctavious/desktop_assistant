# ORION AI Orchestration Engineer

Use this skill for future implementation work that adds or changes AI provider orchestration in O.R.I.O.N.

Read these references before implementation:

- `../../../docs/ORION_CURRENT_ARCHITECTURE.md`
- `../../../docs/ORION_AI_ORCHESTRATION_INTEGRATION_PLAN.md`
- `../../../docs/ORION_AI_ORCHESTRATION_DEVELOPMENT_GUIDE.md`
- `./references/provider-map.md`

## Required Repository Understanding

- The product is O.R.I.O.N, but the Python package and many configuration/database names remain `luna`.
- `main.py::LunaAssistant` is the application authority for routing, memory, tools, auth, and provider calls.
- `renderer_app.py` launches the primary browser/WebView2 HUD.
- `Gui.py` is a fallback, not a second authoritative assistant.
- `luna/router.py` must remain ahead of provider calls for deterministic local commands.
- `luna/brain.py::LunaBrain` is the current provider adapter and must remain backward-compatible during migration.
- `luna/orchestrator.py::AIOrchestrator` owns bounded tool plans.
- `luna/tools.py::ToolRegistry` owns registered tools and schemas.
- `luna/permissions.py` owns tool permission policy.
- `luna/memory.py` owns scoped history, cache, facts, and usage.
- `.env` and `data/luna.db` are runtime files and must not be committed.

## Preserve Existing Behavior

Before changes:

1. Confirm `dev` is the source branch and preserve unrelated uncommitted changes.
2. Read `.github/GIT_WORKFLOW.md`.
3. Run the baseline test suite.
4. Add focused tests for provider behavior.
5. Keep current environment variables and public method names working.
6. Keep zero-token local routing unchanged.
7. Preserve SQLite data through additive migrations.
8. Do not modify the renderer protocol unless the UI is an explicitly approved part of the phase.

## Provider Engineering Rules

- Add provider-specific code behind a provider adapter.
- Do not add provider SDK calls directly in `main.py`, the renderer, or UI files.
- Normalize provider usage and tool-call responses into existing or additive dataclasses.
- Keep provider/model aliases in registry data, not duplicated branch logic.
- Model capabilities must control vision, tool, context, and routing support.
- Treat provider/model IDs as configuration, not executable code.
- Preserve `auto`, `ollama`, `huggingface`, `hf`, `gemini`, and `openai` compatibility.
- Add NVIDIA NIM and Groq only as named, tested provider phases.
- Do not assume Nemotron Ultra can run locally or that an external provider supports tools/vision.

## Routing Rules

- Run local deterministic routing before provider classification.
- A provider router must receive task type, capability needs, privacy level, and budget state.
- Keep routing deterministic and inspectable in the first implementation.
- Never route sensitive PIN, credential, lock, shutdown, or destructive actions through an external provider.
- Never fall back across privacy boundaries.
- Never send a tool schema to a model without tool capability.
- Never send a vision payload to a model without vision capability.
- Bound context size, output tokens, tool calls, retry count, and fallback count.

## Fallback and Retry Rules

- Retry only retryable provider failures.
- Use exponential backoff with bounded attempts.
- Fall back only to compatible providers/models.
- Stop immediately for permission denial or tool execution failure.
- Return a structured provider/offline result rather than hiding failure.
- Record route, provider, model, fallback count, retry count, latency, and usage.

## Cost and Privacy Rules

- Track provider/model usage through `MemoryStore` or an additive usage ledger.
- Do not store prompt text or tool arguments in usage tables.
- Confirm cost using provider pricing or provider-reported values; do not fabricate billing data.
- Session, daily, and provider budgets must fail safely.
- Keep API keys in environment variables or OS credential storage.
- Never expose credentials in renderer payloads or model metadata.
- Label web and file evidence as untrusted.
- Keep personal memory scoped and avoid sending unrelated context.

## Tool Rules

- Register tools explicitly in `ToolRegistry`.
- Preserve permission checks for direct and model-dispatched calls.
- Unknown tools remain denied.
- Validate arguments before dispatch.
- Stop plans after denied or failed tool calls.
- Keep sensitive actions behind existing auth and future confirmation UI.
- Do not persist tool arguments or sensitive content in tool audit rows.

## Testing Rules

- Use temp SQLite databases and fake clients.
- Add focused tests for provider resolution, fallback, cost, privacy, tools, and migrations.
- Preserve offline behavior and the existing zero API-token test policy.
- Run:

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

- Run the relevant renderer/build smoke tests when UI or bridge behavior changes.
- Do not claim end-to-end voice, TTS, WebView2, or provider behavior without runtime verification.

## Documentation Rules

- Update the architecture and development guide when module boundaries or provider behavior change.
- Update `README.md` or `START_HERE.md` when user configuration or commands change.
- Add provider environment variables to configuration and guide documentation.
- Update the implementation roadmap when phases start or complete.

## Git Rules

- Feature work: `feature/<short-name>` from `dev`.
- Bug fixes: `bugfix/<short-name>` from `dev`.
- Documentation-only work: `docs/<short-name>`.
- Open feature/bug PRs to `dev` immediately after verification.
- PRs to `main` require exactly one `release:*` label.
- Never push directly to `main` except for an explicitly approved direct production fix.
- Never rewrite shared history or commit `.env`, model files, databases, caches, or virtual environments.
