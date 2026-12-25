"""Launch ORION's browser-based 3D interface backed by the existing Python assistant."""

from pathlib import Path
import socket
import subprocess
import shutil
import sys
import threading
import time
import urllib.request
import webbrowser

from luna.renderer_bridge import RendererBridge
from luna.voice import VoiceIO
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


def main() -> None:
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
            bridge.publish("state", state="thinking", text=query)

            def respond():
                reply = assistant.handle_input(query)
                bridge.publish("response", text=reply.text)
                if reply.text:
                    bridge.publish("state", state="speaking")
                    voice.speak(reply.text, on_done=lambda: bridge.publish("state", state="idle"))
                else:
                    bridge.publish("state", state="idle")
            threading.Thread(target=respond, daemon=True).start()
        elif kind == "listen":
            bridge.publish("state", state="listening", text="Listening for your command…")

            def listen():
                result = voice.listen_once()
                if result.ok:
                    bridge.publish("transcript", text=result.text)
                    bridge.publish("state", state="idle", text="Review the transcript, then send it.")
                else:
                    bridge.publish("error", text=result.error)
                    bridge.publish("state", state="idle")
            threading.Thread(target=listen, daemon=True).start()

    bridge = RendererBridge(host=BRIDGE_HOST, port=BRIDGE_PORT, on_message=handle_event)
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
        webbrowser.open(URL)
        assistant.digest.start()
        print("ORION 3D interface running. Press Ctrl+C to stop.", flush=True)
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
