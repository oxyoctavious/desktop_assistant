# Start O.R.I.O.N. on Windows

**O.R.I.O.N.** is Operational Reasoning & Intelligent Operations Network. Run these commands from the `desktop_assistant` project root in PowerShell.

## One-time setup

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
cd renderer
npm.cmd install
cd ..
```

If `.venv` already exists, skip its creation. The HUD is the Open Ultron PC voice shell (transcript left, SYSTEM/NOW right, neural orb in the center, prompt bar below), rebranded to O.R.I.O.N. The orb is Ultron’s WebGL2 neural renderer, hue-shifted to Ultron’s violet accent (`#b388ff`) rather than Ultron red. Press Space or tap the core to listen, then review the transcript before SEND. Pilot/mouse automation is not included. The older model assets remain in `renderer\public\models\` but are not used by this interface.

## Start ORION

```powershell
py renderer_app.py
```

This starts the local Python assistant and Vite renderer, then opens the 3D HUD in a **native desktop window** (Edge WebView2 via pywebview), like Open Ultron — not a browser tab. Use the message field for text, **MIC** for speech input, and review the transcript before sending it. The Python assistant needs at least one configured AI provider for open-ended AI chat; local commands work without one.

If WebView2 is missing, ORION falls back to the default browser. To force the browser:

```powershell
py renderer_app.py --browser
# or
$env:LUNA_HUD_BROWSER='1'; py renderer_app.py
```

Do not run `Gui.py` at the same time: only `renderer_app.py` owns port 8765.

Sensitive actions (open an allowlisted app, coding mode, lock/shutdown/restart after PIN) wait for a HUD **Confirm** / **Cancel** dialog, or the words `confirm` / `cancel`. They expire after 45 seconds and are not run if you ignore them.

Typed SEND and MIC review-then-send do not require a wake word. Optional always-on wake-word listening:

```powershell
$env:LUNA_WAKE_LISTEN='1'; py renderer_app.py
```

## Windows runtime checks

```powershell
py -m pytest tests --ignore=tests/test_vision.py
```

`tests/test_windows_runtime_e2e.py` covers HUD startup/shutdown, the WebSocket bridge, text round-trip, missing credentials, MIC/TTS error paths, timers, orb states, Vite, and browser vs WebView2 fallback. It does not open the native window.

## Settings and API keys

Open **SETTINGS** in the HUD to enable or disable providers, set the active provider/model, privacy mode, session/daily token budgets, retry/fallback, and to add, disable, delete, or import provider keys (`.env`, `PROVIDER_API_KEYS=k1,k2`, or JSON). Save applies those values at runtime; Reset restores `.env` / environment defaults without deleting stored keys. Secrets go to Windows Credential Manager; the HUD only shows a mask. Existing `OPENAI_API_KEY` / `HF_TOKEN` / `.env` values still work and are imported once if the vault is empty. Quota or auth failures rotate to the next enabled key for that provider.

ORION replies carry a `sources` list. The TRANSCRIPT shows badges for local files (FILE), notes search (NOTES), web lookup (WEB), the live model (MODEL), cached answers (CACHE), and remembered facts (MEMORY). Labels are sanitized text — they cannot carry HTML or scripts.

SYSTEM **COST** and SETTINGS **Usage** show USD estimates from the list-price table in `luna/pricing.py`. Token counts from the provider are confirmed; money is always labeled `est.` and is not a bill. Cache hits stay at USD 0.00. Optional session/daily cost budgets (0 = unlimited) block further provider calls the same way token budgets do. Update rates in `luna/pricing.py` without changing routing code.

SETTINGS **Integrations** lists calendar, mail, cloud drive, external tasks, and external notes. Each has its own on/off toggle, privacy/permission summary, and optional OS-stored credential (mask only in the HUD). Exact services are not approved yet, so enabling a connector does not send data. Local tasks, notes, and files keep working when every integration is off.

Open **STUDY** (or say `study <topic>`) for explanations, follow-ups, quizzes, and flashcards. Topics and progress are stored in local SQLite and resume after restart. A live model is optional: without one, ORION builds a local outline from notes/facts and says a provider is needed for a fuller session. `quiz me`, `flashcards`, `study answer …`, `resume study`.

Office files stay in the safe files folder. `read office file sales.xlsx` never writes. Creates and edits (`create spreadsheet sales.xlsx with A1=Month`, `create word file report.docx Hello`, `edit office file …`, `append office file …`) use **PREPARE** to preview and **EXECUTE** only after Confirm. The previous file is copied to `.orion-office-backups` first. Legacy `.xls`/`.doc` are not approved. ORION does not drive Microsoft Office COM.

## Microphone (MIC)

3D **MIC** listens, then puts a transcript in the box. **Review it, then SEND** — ORION does not auto-run voice as a command.

Needs `PyAudio` (declared in `requirements.txt`) plus a Windows microphone. ORION prefers the laptop **Microphone Array** over a headphone **Jack Mic**.

```powershell
py -m pip install PyAudio
py renderer_app.py
```

Click **MIC**, wait for Listening, speak, then check the box and press SEND. Speech-to-text uses Google’s recognizer (`en-in`) and needs network. If capture fails, the HUD error names the missing backend or device.

## Reminders

Timers are stored in SQLite and survive a restart of ORION (they fire while `renderer_app.py` is running: TTS + HUD + a Windows toast).

```
set timer for 5 minutes
remind me in 10m to stretch
remind me at 7pm to stretch
remind me tomorrow to call mom
remind me tomorrow at 8am to standup
list timers
cancel timers
```

No calendar or mail. If ORION is quit, due reminders fire as “Missed reminder” the next time it starts.

## Morning digest (clock)

While ORION is running (`py renderer_app.py`), a local briefing fires once a day at a wall-clock time: **TTS + HUD + Windows toast**. It includes the time, tasks, reminders due today, and PC telemetry. No Gmail or calendar OAuth.

Set the time in `.env` (24-hour `HH:MM`, local time). Default is `07:30`. Use `off` to disable.

```env
LUNA_BRIEFING_AT=07:30
```

Examples: `LUNA_BRIEFING_AT=08:00`, `LUNA_BRIEFING_AT=06:45`, `LUNA_BRIEFING_AT=off`.

If you start ORION after that time and today’s digest has not fired yet, it plays once shortly after launch. Ask `briefing` any time for the same local summary. The digest only runs while ORION is running — it does not add a Windows Startup item.

## Assistant quality

ORION prefers local Ollama when it is running (`LUNA_PROVIDER=auto`). It does not require a cloud key. Set these in `.env` if you want longer or shorter replies:

```env
LUNA_PROVIDER=auto
# Leave empty to auto-pick a local Ollama model (8B/7B if installed, else llama3.2:3b)
# LUNA_MODEL=llama3.1:8b

# NVIDIA NIM (Nemotron and other NIM models)
# LUNA_PROVIDER=nvidia
# NVIDIA_API_KEY=your-nvidia-api-key
# NVIDIA_NIM_BASE_URL=https://integrate.api.nvidia.com/v1
# LUNA_MODEL=nvidia/nemotron-3-ultra-550b-a55b

# Groq
# LUNA_PROVIDER=groq
# GROQ_API_KEY=your-groq-api-key
# GROQ_BASE_URL=https://api.groq.com/openai/v1
# LUNA_MODEL=llama-3.3-70b-versatile
LUNA_MAX_TOKENS=420
LUNA_HISTORY_TURNS=10
LUNA_MAX_TOOL_CALLS=4
LUNA_PROVIDER_MAX_ATTEMPTS=2
LUNA_PROVIDER_RETRY_BACKOFF=0.25
LUNA_SESSION_TOKEN_BUDGET=0
LUNA_DAILY_TOKEN_BUDGET=0
LUNA_PRIVACY_MODE=balanced
```

A larger local model (8B+) still helps more than these knobs.

Hard questions (open-ended facts, news, “who invented…”) look up DuckDuckGo Instant Answer, then ask a live model. Ollama is used when it is running; otherwise Hugging Face, Gemini, then OpenAI from env. Local time/math/tasks/identity stay on-machine. PINs, lock/shutdown, and personal memory are never sent to the web.

```env
LUNA_WEB_SEARCH=auto          # auto|on|off
LUNA_ONLINE_FALLBACK=1        # 0 = do not use cloud keys even for hard questions
# HF_TOKEN=...
# GEMINI_API_KEY=...
# OPENAI_API_KEY=...
```

Network: `https://api.duckduckgo.com` for web lookup; then Ollama on localhost, or Hugging Face / Gemini / OpenAI if those keys exist.

## Voice (TTS)

Replies use neural Microsoft Edge voices via `edge-tts` when the network is available, then Windows SAPI, then `pyttsx3`. Set these in `.env`:

```env
# auto (default) | edge | sapi
LUNA_TTS_ENGINE=auto
# Edge short name, e.g. en-IN-NeerjaNeural, en-US-JennyNeural, en-GB-SoniaNeural
# For SAPI-only, a substring of the Windows voice, e.g. zira, david
LUNA_TTS_VOICE=en-IN-NeerjaNeural
# 0.5–2.0, where 1.0 is the engine default
LUNA_TTS_RATE=1.0
```

List Edge voices (after `pip install -r requirements.txt`):

```powershell
py -m edge_tts --list-voices
```

Filter to English: `py -m edge_tts --list-voices | findstr /i "en-"`

## If startup reports a missing Python package

Install the requirements using the same interpreter used to launch ORION:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

If `py` is not recognized, install Python 3.12, reopen PowerShell, and retry. If Node dependencies are missing, run `npm.cmd install` from the `renderer` folder.
