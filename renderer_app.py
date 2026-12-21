"""Launch LUNA's browser-based 3D interface backed by the existing Python assistant."""

from pathlib import Path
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


def main() -> None:
    if not VITE_ENTRY.is_file():
        raise SystemExit("Renderer dependencies are missing. Run 'npm.cmd install' in the renderer folder.")
    node = shutil.which("node")
    if not node:
        raise SystemExit("Node.js was not found. Install Node.js, reopen PowerShell, and try again.")
    assistant = LunaAssistant()
    voice = VoiceIO()
    bridge = None

    def handle_event(event):
        kind = event.get("type")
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

    bridge = RendererBridge(on_message=handle_event)
    if not bridge.wait_until_ready():
        raise SystemExit(
            "LUNA's Python-to-renderer bridge could not start. Install project requirements with "
            f"'{Path(sys.executable).name} -m pip install -r requirements.txt'. Details: {bridge.last_error}"
        )
    server = subprocess.Popen(
        [node, str(VITE_ENTRY), "--host", "127.0.0.1", "--strictPort"],
        cwd=RENDERER_DIR,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        for _ in range(80):
            try:
                with urllib.request.urlopen(URL, timeout=0.5):
                    break
            except Exception:
                if server.poll() is not None:
                    raise RuntimeError("Renderer server exited. Run npm.cmd install in renderer first.")
                time.sleep(0.25)
        else:
            raise RuntimeError("Renderer did not start at http://127.0.0.1:5173/")
        webbrowser.open(URL)
        print("LUNA 3D interface running. Press Ctrl+C to stop.")
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        bridge.close()
        server.terminate()
        try:
            server.wait(timeout=4)
        except subprocess.TimeoutExpired:
            server.kill()


if __name__ == "__main__":
    main()
