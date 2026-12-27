"""Launch ORION's desktop HUD (WebView2) backed by the existing Python assistant."""

from pathlib import Path
import argparse
import socket
import subprocess
import shutil
import sys
import threading
import time
import urllib.request
import webbrowser

from luna.desktop_window import hud_wants_browser, open_desktop_hud, push_event_to_hud
from luna.renderer_bridge import RendererBridge
from luna.voice import ListenResult, VoiceIO
from main import LunaAssistant


ROOT = Path(__file__).resolve().parent
RENDERER_DIR = ROOT / "renderer"
URL = "http://127.0.0.1:5173/"
VITE_ENTRY = RENDERER_DIR / "node_modules" / "vite" / "bin" / "vite.js"
BRIDGE_HOST = "127.0.0.1"
BRIDGE_PORT = 8765


def port_in_use(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.35)
        return sock.connect_ex((host, port)) == 0


def url_is_up(url: str) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=0.5):
            return True
    except Exception:
        return False


def apply_listen_result(publish, result: ListenResult) -> None:
    """MIC is review-then-send: fill the composer, do not run the command."""
    if result.ok:
        print(f"INPUT: {result.text}", flush=True)
        publish("transcript", text=result.text)
        publish("state", state="idle", text="Review the transcript, then send it.")
        return
    print(f"ERROR: {result.error}", flush=True)
    publish("error", text=result.error)
    publish("state", state="idle")


def start_hud_listen(voice, publish) -> None:
    apply_listen_result(publish, voice.listen_once())


def process_hud_query(assistant, voice, publish, query: str) -> None:
    """Run a HUD SEND through the assistant and always surface a reply + TTS."""
    query = query.strip()
    if not query:
        return
    print(f"INPUT: {query}", flush=True)
    publish("state", state="thinking", text=query)
    try:
        reply = assistant.handle_input(query)
        text = str(getattr(reply, "text", "") or "").strip()
    except Exception as exc:
        text = f"I hit an error handling that: {exc}"
        print(f"ERROR: {text}", flush=True)
        publish("error", text=text)
        publish("state", state="idle")
        return
    if not text:
        text = (
            "I did not have a reply for that. For the HUD, commands do not need "
            "'Hey Luna' — try again, or start Ollama if you asked an open question."
        )
        print(f"ERROR: empty assistant reply for {query!r}", flush=True)
        publish("error", text=text)
        publish("state", state="idle")
        return
    print(f"OUTPUT: {text}", flush=True)
    publish("response", text=text)
    publish("state", state="speaking")

    def after_speak() -> None:
        err = str(getattr(voice, "last_error", "") or "").strip()
        if err:
            print(f"ERROR: {err}", flush=True)
            publish("error", text=f"TTS failed: {err}")
        publish("state", state="idle")

    voice.speak(text, on_done=after_speak)


def parse_args(argv=None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Start the O.R.I.O.N. desktop HUD.")
    parser.add_argument(
        "--browser",
        action="store_true",
        help="Open the HUD in the default browser instead of a native WebView2 window",
    )
    return parser.parse_args(argv)


def main() -> None:
    args = parse_args()
    if not VITE_ENTRY.is_file():
        raise SystemExit("Renderer dependencies are missing. Run 'npm.cmd install' in the renderer folder.")
    node = shutil.which("node")
    if not node:
        raise SystemExit("Node.js was not found. Install Node.js, reopen PowerShell, and try again.")
    if port_in_use(BRIDGE_HOST, BRIDGE_PORT):
        raise SystemExit(
            f"Port {BRIDGE_PORT} is already in use, so ORION cannot start its 3D bridge. "
            "Stop the other ORION process (Gui.py or a leftover renderer_app.py) and retry."
        )

    assistant = LunaAssistant()
    bridge = None
    listen_lock = threading.Lock()

    def on_speech_level(level: float) -> None:
        if bridge is not None:
            bridge.publish("speech-level", level=level)

    voice = VoiceIO.from_config(assistant.config, on_speech_level=on_speech_level)

    def on_timer_alert(message: str) -> None:
        if bridge is None:
            return
        bridge.publish("state", state="alert", text=message)
        bridge.publish("response", text=message)
        voice.speak(message, on_done=lambda: bridge.publish("state", state="idle"))

    assistant.timers.set_callback(on_timer_alert)
    assistant.digest.set_callback(on_timer_alert)

    def publish_system() -> None:
        if bridge is None:
            return
        provider, model, _key, _url = assistant.brain.resolve_provider()
        usage = assistant.memory.get_usage_summary()
        budget = assistant.memory.get_budget_status(
            session_limit=assistant.config.session_token_budget,
            daily_limit=assistant.config.daily_token_budget,
        )
        if provider in ("none", "offline"):
            brain = "Local · offline"
        elif model:
            brain = f"Local · {provider}/{model}"
        else:
            brain = f"Local · {provider}"
        bridge.publish(
            "system",
            brain=brain,
            ears="MIC · review then send",
            voice=voice.display_voice_name(),
            usage_tokens=usage.total_tokens,
            llm_calls=usage.llm_calls,
            cache_hits=usage.cache_hits,
            session_tokens=budget.session_tokens,
            session_limit=budget.session_limit,
            daily_tokens=budget.daily_tokens,
            daily_limit=budget.daily_limit,
            budget_allowed=budget.allowed,
        )

    def handle_event(event):
        kind = event.get("type")
        if kind == "hello":
            publish_system()
            return
        if kind == "query":
            query = str(event.get("text", "")).strip()
            if not query:
                return
            threading.Thread(
                target=process_hud_query,
                args=(assistant, voice, bridge.publish, query),
                daemon=True,
            ).start()
        elif kind == "listen":
            if not listen_lock.acquire(blocking=False):
                return
            bridge.publish("state", state="listening", text="Listening for your command…")

            def listen():
                try:
                    start_hud_listen(voice, bridge.publish)
                finally:
                    listen_lock.release()

            threading.Thread(target=listen, daemon=True).start()

    bridge = RendererBridge(
        host=BRIDGE_HOST,
        port=BRIDGE_PORT,
        on_message=handle_event,
        on_publish=push_event_to_hud,
    )
    if not bridge.wait_until_ready():
        raise SystemExit(
            "ORION's Python-to-renderer bridge could not start. Install project requirements with "
            f"'{Path(sys.executable).name} -m pip install -r requirements.txt'. Details: {bridge.last_error}"
        )

    owned_vite = False
    server = None
    if not url_is_up(URL):
        server = subprocess.Popen(
            [node, str(VITE_ENTRY), "--host", "127.0.0.1", "--strictPort"],
            cwd=RENDERER_DIR,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        owned_vite = True
        for _ in range(80):
            if url_is_up(URL):
                break
            if server.poll() is not None:
                bridge.close()
                raise RuntimeError("Renderer server exited. Run npm.cmd install in renderer first.")
            time.sleep(0.25)
        else:
            bridge.close()
            server.terminate()
            raise RuntimeError("Renderer did not start at http://127.0.0.1:5173/")

    try:
        assistant.digest.start()
        use_browser = args.browser or hud_wants_browser()
        if use_browser or not open_desktop_hud(URL):
            webbrowser.open(URL)
            print("ORION HUD running in the browser. Press Ctrl+C to stop.", flush=True)
            while True:
                time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        assistant.digest.stop()
        bridge.close()
        if owned_vite and server is not None:
            server.terminate()
            try:
                server.wait(timeout=4)
            except subprocess.TimeoutExpired:
                server.kill()


if __name__ == "__main__":
    main()
