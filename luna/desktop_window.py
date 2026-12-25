"""Native desktop HUD window (Edge WebView2 via pywebview), matching Open Ultron's app feel."""

from __future__ import annotations

import argparse
import os
from typing import Sequence

HUD_TITLE = "O.R.I.O.N."
HUD_WIDTH = 1280
HUD_HEIGHT = 800
HUD_MIN_SIZE = (900, 600)
_BROWSER_ENV = {"1", "true", "yes", "on", "browser"}
_hud_window = None


def hud_wants_browser(argv: Sequence[str] | None = None) -> bool:
    """True when the operator asked for the default browser instead of a desktop window."""
    env = os.environ.get("LUNA_HUD_BROWSER", "").strip().lower()
    if env in _BROWSER_ENV:
        return True
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--browser", action="store_true")
    args, _unknown = parser.parse_known_args(list(argv) if argv is not None else None)
    return bool(args.browser)


def set_hud_window(window) -> None:
    """Remember the live pywebview window so Python can inject HUD events."""
    global _hud_window
    _hud_window = window


def push_event_to_hud(payload: str) -> None:
    """Deliver a JSON event into the WebView even if WS recv is stuck."""
    window = _hud_window
    if window is None:
        return
    ingest = (
        "window.orionInterface&&window.orionInterface.ingest&&"
        f"window.orionInterface.ingest({payload})"
    )
    try:
        window.evaluate_js(ingest)
    except Exception:
        pass


def open_desktop_hud(url: str) -> bool:
    """Open the HUD in a native WebView2 window.

    Blocks until the window is closed. Returns False if pywebview or WebView2 is
    unavailable so the caller can fall back to the default browser.
    """
    try:
        import webview
    except ImportError:
        print("pywebview is not installed; opening the HUD in the browser.", flush=True)
        return False
    try:
        window = webview.create_window(
            HUD_TITLE,
            url,
            width=HUD_WIDTH,
            height=HUD_HEIGHT,
            min_size=HUD_MIN_SIZE,
            confirm_close=False,
        )
        set_hud_window(window)
        print("ORION desktop window running. Close the window or press Ctrl+C to stop.", flush=True)
        webview.start(gui="edgechromium")
        return True
    except Exception as exc:
        print(
            f"Desktop window could not start ({exc}). "
            "Install the Edge WebView2 runtime, or use --browser / LUNA_HUD_BROWSER=1.",
            flush=True,
        )
        return False
    finally:
        set_hud_window(None)
