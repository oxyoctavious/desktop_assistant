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

from luna.api_keys import ApiKeyVault
from luna.config import LunaConfig
from luna.provider_settings import ProviderSettingsError
from luna.desktop_window import hud_wants_browser, open_desktop_hud
from luna.renderer_bridge import RendererBridge
from luna.voice import VoiceIO, should_process_voice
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

    boot_config = LunaConfig.from_env()
    key_vault = ApiKeyVault.system(boot_config.db_path.parent / "api_key_index.json")
    key_vault.hydrate_from_environment(boot_config)
    assistant = LunaAssistant(
        config=boot_config,
        key_vault=key_vault,
        require_wake_word=True,
    )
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
            session_limit=assistant.brain.runtime_session_budget(),
            daily_limit=assistant.brain.runtime_daily_budget(),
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

    def publish_keys(imported: int | None = None) -> None:
        if bridge is None:
            return
        payload = {"keys": key_vault.public_records()}
        if imported is not None:
            payload["imported"] = imported
        bridge.publish("keys", **payload)

    def publish_settings(error: str | None = None) -> None:
        if bridge is None:
            return
        payload = assistant.provider_settings_snapshot()
        if error:
            payload["error"] = error
        bridge.publish("settings", **payload)

    def process_query(query: str) -> None:
        query = query.strip()
        if not query:
            return
        print(f"INPUT: {query}", flush=True)
        bridge.publish("state", state="thinking", text=query)

        def respond():
            reply = assistant.handle_input(query)
            if reply.text:
                print(f"OUTPUT: {reply.text}", flush=True)
            bridge.publish("response", text=reply.text)
            if reply.text:
                bridge.publish("state", state="speaking")
                voice.speak(reply.text, on_done=lambda: bridge.publish("state", state="idle"))
            else:
                bridge.publish("state", state="idle")
        threading.Thread(target=respond, daemon=True).start()

    def handle_event(event):
        kind = event.get("type")
        if kind == "hello":
            publish_system()
            publish_keys()
            publish_settings()
            return
        if kind == "settings-get":
            publish_settings()
            return
        if kind == "settings-save":
            try:
                payload = {
                    key: value
                    for key, value in event.items()
                    if key not in ("type", "source")
                }
                assistant.apply_provider_settings(payload)
                publish_settings()
                publish_system()
            except ProviderSettingsError as extra:
                publish_settings(error=str(extra))
            return
        if kind == "settings-reset":
            try:
                assistant.reset_provider_settings()
                publish_settings()
                publish_system()
            except ProviderSettingsError as extra:
                publish_settings(error=str(extra))
            return
        if kind == "keys-list":
            publish_keys()
            return
        if kind == "keys-add":
            try:
                key_vault.add(
                    str(event.get("provider") or ""),
                    str(event.get("secret") or ""),
                    str(event.get("label") or ""),
                )
            except Exception as exc:
                bridge.publish("error", text=str(exc))
            publish_keys()
            return
        if kind == "keys-delete":
            key_vault.delete(str(event.get("id") or ""))
            publish_keys()
            return
        if kind == "keys-toggle":
            key_vault.set_enabled(str(event.get("id") or ""), bool(event.get("enabled", True)))
            publish_keys()
            return
        if kind == "keys-import":
            added = key_vault.import_text(str(event.get("text") or ""))
            publish_keys(imported=added)
            return
        if kind == "query":
            query = str(event.get("text", "")).strip()
            if not query:
                return
            process_query(query)
        elif kind == "listen":
            bridge.publish("state", state="listening", text="Listening for your command…")

            def listen():
                if not listen_lock.acquire(blocking=False):
                    print("ERROR: Continuous microphone listener is already active.", flush=True)
                    bridge.publish("state", state="idle")
                    return
                try:
                    result = voice.listen_once()
                finally:
                    listen_lock.release()
                if result.ok:
                    print(f"INPUT: {result.text}", flush=True)
                    bridge.publish("transcript", text=result.text)
                    process_query(result.text)
                else:
                    print(f"ERROR: {result.error}", flush=True)
                    bridge.publish("error", text=result.error)
                    bridge.publish("state", state="idle")
            threading.Thread(target=listen, daemon=True).start()

    bridge = RendererBridge(host=BRIDGE_HOST, port=BRIDGE_PORT, on_message=handle_event)
    if not bridge.wait_until_ready():
        raise SystemExit(
            "ORION's Python-to-renderer bridge could not start. Install project requirements with "
            f"'{Path(sys.executable).name} -m pip install -r requirements.txt'. Details: {bridge.last_error}"
        )

    def continuous_voice_listener() -> None:
        print("Wake-word mode: say 'Hey Luna' followed by a command.", flush=True)
        while True:
            with listen_lock:
                result = voice.listen_once(timeout=4, phrase_time_limit=6)
            if not result.ok:
                continue
            if should_process_voice(result.text, assistant.active):
                process_query(result.text)

    threading.Thread(target=continuous_voice_listener, daemon=True, name="luna-continuous-listener").start()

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
