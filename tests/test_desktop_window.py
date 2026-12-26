"""Desktop HUD launch prefers a native WebView2 window, with a browser fallback."""

import types

from luna.desktop_window import (
    HUD_TITLE,
    hud_wants_browser,
    open_desktop_hud,
    push_event_to_hud,
    set_hud_window,
)


def test_hud_wants_browser_flag():
    assert hud_wants_browser(["--browser"]) is True
    assert hud_wants_browser([]) is False


def test_hud_wants_browser_env(monkeypatch):
    monkeypatch.setenv("LUNA_HUD_BROWSER", "1")
    assert hud_wants_browser([]) is True
    monkeypatch.setenv("LUNA_HUD_BROWSER", "off")
    assert hud_wants_browser([]) is False


def test_open_desktop_hud_edgechromium(monkeypatch):
    created = {}

    def create_window(title, url, **kwargs):
        created.update(title=title, url=url, **kwargs)
        return object()

    def start(gui=None):
        created["gui"] = gui

    fake = types.SimpleNamespace(create_window=create_window, start=start)
    monkeypatch.setitem(__import__("sys").modules, "webview", fake)
    assert open_desktop_hud("http://127.0.0.1:5173/") is True
    assert created["title"] == HUD_TITLE
    assert created["url"] == "http://127.0.0.1:5173/"
    assert created["gui"] == "edgechromium"
    assert created["width"] == 1280
    assert created["min_size"] == (900, 600)


def test_open_desktop_hud_falls_back_when_missing(monkeypatch):
    import builtins

    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name == "webview":
            raise ImportError("no webview")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    assert open_desktop_hud("http://127.0.0.1:5173/") is False


def test_push_event_to_hud_evaluates_ingest():
    calls = []

    class FakeWindow:
        def evaluate_js(self, script):
            calls.append(script)

    set_hud_window(FakeWindow())
    try:
        push_event_to_hud('{"source":"luna","type":"response","text":"The time is 11:05."}')
        assert calls
        assert "orionInterface.ingest" in calls[0]
        assert "The time is 11:05." in calls[0]
    finally:
        set_hud_window(None)
