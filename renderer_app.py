"""Launch ORION's desktop HUD (WebView2) backed by the existing Python assistant."""

import argparse
import os
import subprocess
import time
import urllib.request
import webbrowser

from luna.desktop_window import hud_wants_browser, open_desktop_hud
from luna.hud_runtime import HudRuntime
from luna.runtime_checks import (
    BRIDGE_HOST,
    BRIDGE_PORT,
    RENDERER_DIR,
    VITE_ENTRY,
    check_bridge_port,
    check_node,
    check_vite,
    port_in_use,
)


URL = "http://127.0.0.1:5173/"
_WAKE_LISTEN_ENV = {"1", "true", "yes", "on"}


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


def _want_wake_listen() -> bool:
    return os.environ.get("LUNA_WAKE_LISTEN", "").strip().lower() in _WAKE_LISTEN_ENV


def main() -> None:
    args = parse_args()
    vite = check_vite()
    if not vite.ok:
        raise SystemExit(vite.detail)
    node = check_node()
    if not node.ok:
        raise SystemExit(node.detail)
    occupied = check_bridge_port()
    if not occupied.ok:
        raise SystemExit(occupied.detail)

    runtime = HudRuntime(
        host=BRIDGE_HOST,
        port=BRIDGE_PORT,
        require_wake_word=False,
        start_continuous_listen=_want_wake_listen(),
    )
    try:
        runtime.start()
    except RuntimeError as extra:
        raise SystemExit(str(extra)) from extra

    owned_vite = False
    server = None
    if not url_is_up(URL):
        server = subprocess.Popen(
            [node.detail, str(VITE_ENTRY), "--host", "127.0.0.1", "--strictPort"],
            cwd=RENDERER_DIR,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        owned_vite = True
        for _ in range(80):
            if url_is_up(URL):
                break
            if server.poll() is not None:
                runtime.stop()
                raise RuntimeError("Renderer server exited. Run npm.cmd install in renderer first.")
            time.sleep(0.25)
        else:
            runtime.stop()
            server.terminate()
            raise RuntimeError("Renderer did not start at http://127.0.0.1:5173/")

    try:
        use_browser = args.browser or hud_wants_browser()
        if use_browser or not open_desktop_hud(URL):
            webbrowser.open(URL)
            print("ORION HUD running in the browser. Press Ctrl+C to stop.", flush=True)
            while True:
                time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        runtime.stop()
        if owned_vite and server is not None:
            server.terminate()
            try:
                server.wait(timeout=4)
            except subprocess.TimeoutExpired:
                server.kill()


if __name__ == "__main__":
    main()
