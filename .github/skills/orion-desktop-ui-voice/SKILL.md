# ORION Desktop UI and Voice Engineer

Use this skill for changes to the Three.js HUD, WebSocket bridge, native desktop window, microphone capture, wake word, TTS, timers, or system notifications.

Read these references first:

- `../../../docs/ORION_CURRENT_ARCHITECTURE.md`
- `../../../renderer_app.py`
- `../../../luna/renderer_bridge.py`
- `../../../luna/voice.py`
- `../../../luna/desktop_window.py`

## Architecture

- `renderer_app.py` is the primary desktop launcher.
- `main.py` remains the assistant authority.
- `luna/renderer_bridge.py` carries loopback WebSocket events.
- `renderer/src/main.js` renders HUD events and sends text/microphone requests.
- `Gui.py` is the Tkinter fallback.
- Native WebView2 and browser launch live behind `luna/desktop_window.py`.

Do not move assistant routing or provider credentials into JavaScript.

## Bridge Protocol

Preserve loopback binding on `127.0.0.1`.

Existing event families include:

- `hello`
- `system`
- `query`
- `listen`
- `transcript`
- `response`
- `state`
- `speech-level`
- `error`
- `alert`

When extending the protocol:

- Use provider-neutral payload fields.
- Keep event payloads small.
- Add backward-compatible fields instead of changing existing field meanings.
- Treat malformed or stale WebSocket events as recoverable.
- Never place API keys or PINs in events.

## Voice and Wake Word

- `VoiceIO` owns recognition and TTS.
- Continuous wake-word listener behavior must remain bounded and lock-safe.
- Preserve microphone review/send behavior when appropriate.
- TTS fallback order is Edge TTS, Windows SAPI, pyttsx3.
- Speech level callbacks must fail safely and never block assistant replies.
- Wake-word text remains backward-compatible with O.R.I.O.N and legacy Luna phrases.

## Renderer Rules

- Use the existing state model: idle, listening, thinking, speaking, alert.
- Keep WebGL2 orb behavior and fallback rendering intact.
- Preserve reduced-motion behavior.
- Use responsive, keyboard-accessible controls.
- Keep transcript text visible and readable.
- Do not add large response cards unless the user explicitly approves the UI redesign.

## Native Desktop Rules

- Check Node and Vite dependencies with actionable startup errors.
- Bind bridge and Vite services to loopback.
- Handle missing WebView2 by falling back to browser mode.
- Stop owned Vite processes on clean shutdown.
- Preserve port ownership checks and error reporting.

## Testing

Add mocks for:

- Voice recognition
- TTS synthesis/playback
- Speech callbacks
- Bridge client/server events
- Vite and WebView2 startup
- Wake-word query filtering
- HUD state transitions

Run:

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

For UI changes, also run:

```powershell
cd renderer
npm.cmd install
npm.cmd run dev
```

Do not claim microphone, TTS, WebView2, or rendered states work without target-PC verification.

## Git and Documentation

- Feature work: `feature/<short-name>` from `dev`.
- Bug fixes: `bugfix/<short-name>` from `dev`.
- Update `START_HERE.md` for launch or runtime changes.
- Open the required PR to `dev` immediately after verification.
