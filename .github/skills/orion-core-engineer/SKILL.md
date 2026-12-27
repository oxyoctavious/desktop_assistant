# ORION Core Engineer

Use this skill for changes to `LunaAssistant`, local routing, memory, knowledge, tools, orchestration, configuration, or provider-independent assistant behavior.

Read these references first:

- `../../../docs/ORION_CURRENT_ARCHITECTURE.md`
- `../../../docs/ORION_AI_ORCHESTRATION_INTEGRATION_PLAN.md`
- `../../../LUNA_ROADMAP.md`
- `../../../Development.md`

## Preserve the Request Pipeline

Every request in `main.py::LunaAssistant.handle_input()` has a priority. Preserve the existing order unless the change is explicitly approved:

1. Wake-word and quit handling
2. Screen/camera vision
3. Compound deterministic commands
4. Authentication, memory, knowledge, system, timers, local router, and direct tools
5. Hard-query web/provider handling
6. Tool-schema selection and `AIOrchestrator`
7. Final provider fallback and offline recall

Do not move provider calls ahead of deterministic local handlers. Zero-token commands must remain zero-token.

## Module Boundaries

- `main.py`: application authority and request priority
- `luna/router.py`: deterministic AST-safe math, time, identity, and local commands
- `luna/memory.py`: scoped SQLite history, cache, facts, usage, and active context
- `luna/knowledge.py`: local BM25 search
- `luna/tools.py`: tasks, notes, files, clipboard, web lookup, and tool schemas
- `luna/orchestrator.py`: bounded tool-plan execution and synthesis
- `luna/brain.py`: provider-facing compatibility and provider-neutral adapter integration
- `luna/config.py`: environment-backed runtime settings

Keep provider orchestration below `LunaAssistant`; do not place provider SDK logic in router or UI modules.

## Memory Rules

- Preserve `general`, `personal`, and `professional` contexts.
- Migrate legacy SQLite rows additively; never delete user data.
- Cache keys are context-specific.
- History retrieval includes general plus the active context.
- Memory edits/deletes are limited to the active context plus general facts.
- Tool audit rows store metadata only, never prompts, arguments, clipboard text, or file text.
- Usage tables must not store secrets or conversation content.

## Routing Rules

- Use `ast` parsing for arithmetic, never `eval()`.
- Preserve fuzzy matching and spelling tolerance only where it cannot change a protected action.
- Sensitive PIN, password, shutdown, restart, lock, and deletion-like requests must stay away from provider prompts.
- Compound local commands must be capped to a bounded number of parts.
- If a local handler cannot be proven, fall through instead of fabricating success.

## Tool Rules

- Register tools explicitly in `ToolRegistry`.
- Use `select_schemas()` to keep tool schemas relevant and bounded.
- Validate tool names and arguments before dispatch.
- Stop after denial or failure.
- Cap tool calls using `LUNA_MAX_TOOL_CALLS`.
- Mark file, document, and web evidence untrusted during synthesis.
- Keep unknown tools denied.

## Provider Compatibility

- Preserve `LunaBrain.ask()`, `ask_vision()`, `resolve_provider()`, and `BrainReply`.
- Preserve `auto`, `ollama`, `huggingface`, `hf`, `gemini`, and `openai`.
- Use `luna.ai` adapters and registry types for provider work.
- Do not alter existing cache behavior unless tests and migration cover it.

## Testing Rules

Use temp SQLite databases and fake provider clients. Add focused tests for:

- Routing precedence
- Compound commands
- Context migration
- Memory edit/delete boundaries
- Tool schemas and dispatch
- Cache behavior
- Provider fallback compatibility
- Offline behavior

Run:

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

Do not claim runtime behavior works unless it was exercised on Windows or through the smallest platform-specific test available.

## Documentation and Git

- Update `LUNA_ROADMAP.md` for material architecture or milestone changes.
- Update `START_HERE.md` or `README.md` for changed setup/user commands.
- Follow `.github/GIT_WORKFLOW.md`.
- Never commit `.env`, `data/luna.db`, virtual environments, caches, or model files.
