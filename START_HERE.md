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

## If startup reports a missing Python package

Install the requirements using the same interpreter used to launch LUNA:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

If `py` is not recognized, install Python 3.12, reopen PowerShell, and retry. If Node dependencies are missing, run `npm.cmd install` from the `renderer` folder.
