# Start LUNA's 3D interface on Windows

Run these commands from the `desktop_assistant` project root in PowerShell.

## One-time setup

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
cd renderer
npm.cmd install
cd ..
```

If `.venv` already exists, skip its creation. The browser interface displays a continuously rotating word-cloud sphere with particles that react to LUNA's replies and your pointer. The older model assets remain in `renderer\public\models\` but are not used by this interface.

## Start LUNA

```powershell
py renderer_app.py
```

This starts the local Python assistant and Vite renderer, then opens the 3D interface in the browser. Use the message field for text, **MIC** for speech input, and review the transcript before sending it. The Python assistant needs at least one configured AI provider for open-ended AI chat; local commands work without one.

Do not run `Gui.py` at the same time: only `renderer_app.py` owns port 8765.

## Assistant quality

LUNA prefers local Ollama when it is running (`LUNA_PROVIDER=auto`). It does not require a cloud key. Set these in `.env` if you want longer or shorter replies:

```env
LUNA_PROVIDER=auto
# Leave empty to auto-pick a local Ollama model (8B/7B if installed, else llama3.2:3b)
# LUNA_MODEL=llama3.1:8b
LUNA_MAX_TOKENS=420
LUNA_HISTORY_TURNS=10
LUNA_MAX_TOOL_CALLS=4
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

Install the requirements using the same interpreter used to launch LUNA:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

If `py` is not recognized, install Python 3.12, reopen PowerShell, and retry. If Node dependencies are missing, run `npm.cmd install` from the `renderer` folder.
