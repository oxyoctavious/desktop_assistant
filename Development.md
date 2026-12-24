# Luna AI — Technical & Development Guide

This document describes Luna's internal architecture, request routing pipeline, SQLite schema, security guarantees, token-saving strategies, and Git workflow.

---

## 1. Request Execution Pipeline

Every text or voice query passes through `LunaAssistant.handle_input()` in [main.py](file:///c:/Users/dell/Desktop/IMP/LUNA/desktop_assistant/main.py) in strict priority order so deterministic work finishes before any LLM call:

```text
User Query
  ├── Exit check ("quit", "exit", "luna quit")
  ├── Wake-word check (if --voice mode: "hey luna")
  ├── 1. AuthManager.handle_query()      [0 tokens]
  ├── 2. SystemController.execute()      [0 tokens, auth-gated for shutdown/restart/lock]
  ├── 3. F.R.I.D.A.Y. Commands           [0 tokens: timers, telemetry, briefing, coding mode; bounded clipboard AI]
  ├── 4. LocalRouter.route()             [0 tokens: time, date, math, greetings, help, usage, reset]
  ├── 5. ToolRegistry.try_direct()       [0 tokens: tasks, notes, direct web search, read clipboard]
  └── 6. LunaBrain.ask()                 [SQLite cache -> Ollama -> HF -> Gemini -> Offline fallback]
           └── Optional Tool Call -> ToolRegistry.execute_tool_call()
```

---

## 2. Module Responsibilities

| Module | Responsibility |
| :--- | :--- |
| [luna/config.py](file:///c:/Users/dell/Desktop/IMP/LUNA/desktop_assistant/luna/config.py) | `LunaConfig.from_env()` loads `.env` safely with defaults (`max_tokens=180`, `history_turns=6`, `auth_timeout_seconds=300`). |
| [luna/auth.py](file:///c:/Users/dell/Desktop/IMP/LUNA/desktop_assistant/luna/auth.py) | `AuthManager` verifies PINs with `hmac.compare_digest`, tracks session expiry, and enforces a 60s lockout after 3 failed attempts. |
| [luna/system_ops.py](file:///c:/Users/dell/Desktop/IMP/LUNA/desktop_assistant/luna/system_ops.py) | `SystemController` runs case-insensitive app/URL/volume actions and blocks destructive actions unless `AuthManager.is_authenticated` is `True`. Uses injectable hooks for safe unit testing. |
| [luna/router.py](file:///c:/Users/dell/Desktop/IMP/LUNA/desktop_assistant/luna/router.py) | `LocalRouter` handles deterministic intents, `safe_calculate()` (AST-parsed arithmetic without `eval()`), and `suggest_command()` via `difflib`. |
| [luna/knowledge.py](file:///c:/Users/dell/Desktop/IMP/LUNA/desktop_assistant/luna/knowledge.py) | `LocalKnowledgeBase` performs pure-Python BM25 retrieval over local notes/code in `safe_files_dir` with zero external embedding cost. |
| [luna/memory.py](file:///c:/Users/dell/Desktop/IMP/LUNA/desktop_assistant/luna/memory.py) | `MemoryStore` persists bounded turns, normalized query response cache, token usage metrics, and long-term `facts` in SQLite. |
| [luna/brain.py](file:///c:/Users/dell/Desktop/IMP/LUNA/desktop_assistant/luna/brain.py) | `LunaBrain` resolves the active backend (`auto` -> Ollama -> Hugging Face -> Gemini -> offline fallback) using an OpenAI-compatible client interface and compact system prompt. |
| [luna/tools.py](file:///c:/Users/dell/Desktop/IMP/LUNA/desktop_assistant/luna/tools.py) | `ToolRegistry` provides tasks/notes CRUD, path-traversal-safe `read_safe_file()`, DuckDuckGo JSON `web_lookup`, and on-demand tool schema filtering (`select_schemas`). |
| [luna/telemetry.py](file:///c:/Users/dell/Desktop/IMP/LUNA/desktop_assistant/luna/telemetry.py) | `SystemTelemetry` reads live CPU, RAM, disk, battery, network, and uptime via Windows `ctypes` and stdlib with zero external dependencies. |
| [luna/timers.py](file:///c:/Users/dell/Desktop/IMP/LUNA/desktop_assistant/luna/timers.py) | `TimerManager` schedules non-blocking daemon timers, Pomodoro sessions, and reminders with HUD/TTS alert callbacks. |
| [luna/voice.py](file:///c:/Users/dell/Desktop/IMP/LUNA/desktop_assistant/luna/voice.py) | `VoiceIO` uses native Windows `SAPI.SpVoice` with `CoInitialize()` (plus `pyttsx3` fallback) and `speech_recognition` microphone capture. |
| [Gui.py](file:///c:/Users/dell/Desktop/IMP/LUNA/desktop_assistant/Gui.py) | F.R.I.D.A.Y. HUD with rotating tactical arcs (`AnimatedFace`), live telemetry strip, quick chips, output subtitle beneath face, and `Face Only <-> Text Mode` toggle. |

---

## 3. SQLite Database Schema (`data/luna.db`)

Managed automatically by `MemoryStore` and `ToolRegistry`:

- `messages (id, role, content, created_at)`: Pruned automatically to `2 * history_turns` most recent messages.
- `response_cache (query_hash, normalized_query, response_text, created_at)`: SHA-256 keyed cache for repeated queries.
- `usage_stats (id, provider, model, prompt_tokens, completion_tokens, cached_hit, created_at)`: Cumulative token and cache-hit audit log.
- `tasks (id, title, done, created_at)`: Persistent to-do list.
- `notes (title, content, updated_at)`: Persistent key-value notes.

---

## 4. Security & Safety Controls

- **Secrets:** `.env` is ignored in `.gitignore`; PINs and API tokens are never hardcoded.
- **PIN Protection:** Constant-time comparison (`hmac.compare_digest`), automatic session expiry (`AUTH_TIMEOUT_SECONDS`), and attempt lockout (`MAX_AUTH_ATTEMPTS`).
- **Path Traversal Guard:** `ToolRegistry.read_safe_file()` resolves paths and enforces `candidate.relative_to(self.safe_files_dir)` before reading.
- **Voice Deletion Disabled:** Destructive file deletion over voice is blocked in `SystemController`.

---

## 5. Testing & Branch Workflow

The complete repository policy is in [`.github/GIT_WORKFLOW.md`](.github/GIT_WORKFLOW.md). The `git-workflow` skill at [`.github/skills/git-workflow/SKILL.md`](.github/skills/git-workflow/SKILL.md) is the reusable checklist for all future branch and PR operations.

Immediately after a feature is created and verified, raise or update its pull request to `dev`. Immediately after a bug is fixed and verified, raise or update its pull request to `dev`, unless a direct-main production fix was explicitly approved. PR creation must not wait for later work.

All tests live in `tests/` and use mocked OS hooks, fake clocks, temp SQLite databases, and mocked LLM clients so the suite runs offline in seconds with **0 API token cost**:

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

### Stability Gate Rules
1. Feature branches must use `feature/<name>` from `dev`; bug-fix branches must use `bugfix/<name>` from `dev`.
2. Run `pytest -v` and verify all relevant builds/tests pass with zero regressions.
3. Merge feature and bug-fix branches into `dev` through pull requests.
4. Merge `dev` into `main` through a pull request and add exactly one release label: `release:major`, `release:minor`, `release:patch`, or `release:none`.
5. Direct bug-fix pull requests to `main` are allowed only for explicitly approved production fixes; always bring the fix back into `dev` afterward and label the PR `release:patch`.
6. A push to `main` runs `.github/workflows/release-tag.yml`. The workflow runs the test suite first and only creates a tag if tests pass.
7. Use Conventional Commit subjects for release-worthy changes: `feat:` increments the minor version; `fix:` or `perf:` increments the patch version; `!` after the type/scope or `BREAKING CHANGE:` increments the major version. `docs:` and `chore:` changes do not trigger a release tag.
8. If no `vMAJOR.MINOR.PATCH` tag exists, the first automated release is `v0.1.0`; otherwise, increment from the latest existing SemVer tag. Tags are annotated and point to the tested `main` commit.
9. Never rewrite or remove `v0.1-legacy` (`c77f02a`), which preserves the original prototype.
