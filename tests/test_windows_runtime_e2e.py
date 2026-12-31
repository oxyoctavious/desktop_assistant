"""Windows runtime E2E verification for the O.R.I.O.N. HUD path."""

from __future__ import annotations

import json
import socket
import subprocess
import time
from pathlib import Path

from luna.api_keys import ApiKeyVault, MemorySecretBackend
from luna.brain import LunaBrain
from luna.config import LunaConfig
from luna.desktop_window import hud_wants_browser, open_desktop_hud
from luna.hud_runtime import HudRuntime
from luna.memory import MemoryStore
from luna.renderer_bridge import RendererBridge
from luna.runtime_checks import (
    RENDERER_DIR,
    VITE_ENTRY,
    check_bridge_port,
    check_edge_tts,
    check_microphone,
    check_node,
    check_pyaudio,
    check_pyttsx3,
    check_pywebview,
    check_sapi,
    check_speech_recognition,
    check_vite,
    check_webview2,
    collect_runtime_checks,
    free_loopback_port,
    port_in_use,
)
from luna.voice import ListenResult, VoiceIO, should_process_voice
from main import LunaAssistant
from renderer_app import parse_args, url_is_up


ROOT = Path(__file__).resolve().parent.parent
HUD_URL = "http://127.0.0.1:5173/"


def _offline_runtime(tmp_path, voice=None) -> HudRuntime:
    cfg = LunaConfig(
        llm_provider="auto",
        db_path=tmp_path / "luna.db",
        safe_files_dir=tmp_path / "notes",
        briefing_at=None,
        web_search="off",
    )
    vault = ApiKeyVault(tmp_path / "api_key_index.json", MemorySecretBackend())
    memory = MemoryStore(db_path=cfg.db_path)
    brain = LunaBrain(
        config=cfg,
        memory=memory,
        ollama_probe=lambda _: False,
        key_vault=vault,
    )
    assistant = LunaAssistant(
        config=cfg,
        memory=memory,
        brain=brain,
        key_vault=vault,
        require_wake_word=False,
    )
    runtime = HudRuntime(
        host="127.0.0.1",
        port=free_loopback_port(),
        config=cfg,
        assistant=assistant,
        key_vault=vault,
        voice=voice or VoiceIO(enabled_tts=False),
        require_wake_word=False,
    )
    runtime.start()
    return runtime


def _recv_json(ws, timeout: float = 6.0) -> dict:
    raw = ws.recv(timeout=timeout)
    payload = json.loads(raw)
    assert payload.get("source") == "luna"
    return payload


def test_preflight_required_tools_are_present():
    node = check_node()
    vite = check_vite()
    assert node.ok, node.detail
    assert vite.ok, vite.detail
    report = {item.name: item for item in collect_runtime_checks()}
    assert "bridge-port" in report
    webview = check_pywebview()
    if not webview.ok:
        assert "browser" in webview.detail.lower() or "pywebview" in webview.detail.lower()
    runtime = check_webview2()
    if not runtime.ok:
        assert "WebView2" in runtime.detail or "browser" in runtime.detail.lower()


def test_missing_optional_dependencies_have_actionable_errors(monkeypatch):
    import luna.runtime_checks as checks

    monkeypatch.setattr(checks.shutil, "which", lambda _name: None)
    node = checks.check_node()
    assert not node.ok
    assert "Node.js" in node.detail

    monkeypatch.setattr(checks, "VITE_ENTRY", Path("missing-vite.js"))
    vite = checks.check_vite()
    assert not vite.ok
    assert "npm.cmd install" in vite.detail

    speech = check_speech_recognition()
    pyaudio = check_pyaudio()
    mic = check_microphone()
    if not speech.ok:
        assert "SpeechRecognition" in speech.detail
    if not pyaudio.ok:
        assert "PyAudio" in pyaudio.detail
    if not mic.ok:
        assert "microphone" in mic.detail.lower()
    edge = check_edge_tts()
    sapi = check_sapi()
    pyttsx = check_pyttsx3()
    if not edge.ok:
        assert "edge-tts" in edge.detail
    if not sapi.ok:
        assert "SAPI" in sapi.detail
    if not pyttsx.ok:
        assert "pyttsx3" in pyttsx.detail


def test_port_conflict_is_reported_before_start():
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("127.0.0.1", 0))
    sock.listen(8)
    port = sock.getsockname()[1]
    try:
        check = check_bridge_port("127.0.0.1", port)
        assert not check.ok
        assert str(port) in check.detail
        assert "already in use" in check.detail
        bridge = RendererBridge(host="127.0.0.1", port=port)
        try:
            ready = bridge.wait_until_ready(timeout=2.0)
            if not ready:
                assert bridge.last_error
                assert (
                    str(port) in bridge.last_error
                    or "10048" in bridge.last_error
                    or "in use" in bridge.last_error.lower()
                )
        finally:
            bridge.close()
    finally:
        sock.close()


def test_bridge_starts_and_releases_port_on_shutdown():
    port = free_loopback_port()
    bridge = RendererBridge(host="127.0.0.1", port=port)
    try:
        assert bridge.wait_until_ready(timeout=3.0)
        assert port_in_use("127.0.0.1", port)
    finally:
        bridge.close()
    deadline = time.time() + 3
    while time.time() < deadline and port_in_use("127.0.0.1", port):
        time.sleep(0.05)
    assert not port_in_use("127.0.0.1", port)


def test_text_query_round_trip_and_local_commands_without_provider(tmp_path):
    runtime = _offline_runtime(tmp_path)
    try:
        runtime.process_query("what is the time", wait=True)
        response = runtime.wait_for_event("response", timeout=8)
        assert response["text"]
        assert any(ch.isdigit() for ch in response["text"])
        states = [event.get("state") for event in runtime.events() if event.get("type") == "state"]
        assert "thinking" in states
        assert "speaking" in states
        assert "idle" in states

        runtime.clear_events()
        runtime.process_query("help", wait=True)
        help_event = runtime.wait_for_event("response", timeout=8)
        assert "time" in help_event["text"].lower() or "help" in help_event["text"].lower()
    finally:
        runtime.stop()


def test_missing_provider_credentials_stay_actionable(tmp_path):
    runtime = _offline_runtime(tmp_path)
    try:
        provider, _model, key, _url = runtime.assistant.brain.resolve_provider()
        assert provider == "none"
        assert key is None
        runtime.process_query("explain quantum entanglement in two sentences", wait=True)
        reply = runtime.wait_for_event("response", timeout=8)
        text = reply["text"].lower()
        assert "ollama" in text or "no live model" in text or "hf_token" in text or "offline" in text
    finally:
        runtime.stop()


def test_websocket_hello_query_and_reconnect(tmp_path):
    from websockets.sync.client import connect

    runtime = _offline_runtime(tmp_path)
    url = f"ws://{runtime.host}:{runtime.port}"
    try:
        with connect(url, open_timeout=3, close_timeout=3) as ws:
            ws.send(json.dumps({"source": "renderer", "type": "hello"}))
            kinds = {_recv_json(ws)["type"] for _ in range(3)}
            assert kinds >= {"system", "keys", "settings"}
        with connect(url, open_timeout=3, close_timeout=3) as ws:
            ws.send(json.dumps({"source": "renderer", "type": "hello"}))
            hello = {_recv_json(ws)["type"] for _ in range(3)}
            assert "system" in hello
            ws.send(json.dumps({"source": "renderer", "type": "query", "text": "what is the time"}))
            deadline = time.time() + 8
            texts = []
            while time.time() < deadline:
                event = _recv_json(ws, timeout=max(0.2, deadline - time.time()))
                if event.get("type") == "response":
                    texts.append(event.get("text") or "")
                    break
            assert texts and any(ch.isdigit() for ch in texts[0])
    finally:
        runtime.stop()


def test_missing_microphone_publishes_error(tmp_path):
    class QuietMic(VoiceIO):
        def __init__(self):
            super().__init__(enabled_tts=False)

        def listen_once(self, timeout: int = 8, phrase_time_limit: int = 12) -> ListenResult:
            return ListenResult(
                ok=False,
                error="No microphone was found. Plug one in, then allow LUNA to use it in Windows privacy settings.",
            )

    runtime = _offline_runtime(tmp_path, voice=QuietMic())
    try:
        runtime.handle_event({"type": "listen"})
        error = runtime.wait_for_event("error", timeout=4)
        assert "microphone" in error["text"].lower()
        states = [event.get("state") for event in runtime.events() if event.get("type") == "state"]
        assert "listening" in states
        assert "idle" in states
    finally:
        runtime.stop()


def test_speech_recognition_success_reviews_transcript(tmp_path):
    class Heard(VoiceIO):
        def __init__(self):
            super().__init__(enabled_tts=False)

        def listen_once(self, timeout: int = 8, phrase_time_limit: int = 12) -> ListenResult:
            return ListenResult(ok=True, text="what is the time")

    runtime = _offline_runtime(tmp_path, voice=Heard())
    try:
        runtime.handle_event({"type": "listen"})
        transcript = runtime.wait_for_event("transcript", timeout=4)
        assert transcript["text"] == "what is the time"
        reply = runtime.wait_for_event("response", timeout=8)
        assert reply["text"]
    finally:
        runtime.stop()


def test_disabled_tts_still_returns_idle_and_reply(tmp_path):
    runtime = _offline_runtime(tmp_path, voice=VoiceIO(enabled_tts=False))
    try:
        runtime.process_query("what is the time", wait=True)
        kinds = [event["type"] for event in runtime.events()]
        assert "response" in kinds
        assert {"thinking", "speaking", "idle"} <= {
            event.get("state") for event in runtime.events() if event.get("type") == "state"
        }
    finally:
        runtime.stop()


def test_tts_fallback_chain_edge_sapi_pyttsx3():
    spoken = []
    done = []

    def boom(_text, _voice, _rate):
        raise RuntimeError("edge offline")

    voice = VoiceIO(engine="auto", neural_synthesize=boom)

    class DummySpeaker:
        def Speak(self, text):
            spoken.append(text)

    voice._speak_text("Fallback path.", DummySpeaker())
    assert spoken == ["Fallback path."]
    assert voice.last_engine == "sapi"

    py_calls = []

    def fake_pyttsx(text, rate):
        py_calls.append((text, rate))

    voice._speak_pyttsx3 = fake_pyttsx  # type: ignore[method-assign]
    voice._speak_text("Last resort.", None)
    assert py_calls and py_calls[0][0] == "Last resort."
    assert voice.last_engine == "pyttsx3"
    voice.speak("", on_done=lambda: done.append("empty"))
    assert done == ["empty"]


def test_wake_word_activation_and_hud_text_without_it(tmp_path):
    cfg = LunaConfig(db_path=tmp_path / "luna.db", briefing_at=None, web_search="off")
    gated = LunaAssistant(config=cfg, memory=MemoryStore(cfg.db_path), require_wake_word=True)
    assert gated.handle_input("what is the time").text == ""
    assert "listening" in gated.handle_input("Hey Luna").text.lower()
    assert any(ch.isdigit() for ch in gated.handle_input("what is the time").text)
    assert should_process_voice("Hey Luna, what is the time", False)
    assert not should_process_voice("what is the time", False)

    runtime = _offline_runtime(tmp_path)
    try:
        runtime.process_query("what is the time", wait=True)
        assert runtime.wait_for_event("response")["text"]
    finally:
        runtime.stop()


def test_timer_notification_reaches_hud(tmp_path):
    runtime = _offline_runtime(tmp_path)
    try:
        runtime.assistant.timers.add_timer(1, "e2e-beep")
        deadline = time.time() + 6
        alert = None
        while time.time() < deadline:
            for event in runtime.events():
                if event.get("type") == "state" and event.get("state") == "alert":
                    alert = event
                    break
            if alert:
                break
            time.sleep(0.05)
        assert alert is not None
        assert "e2e-beep" in (alert.get("text") or "")
        response = next(event for event in runtime.events() if event.get("type") == "response")
        assert "e2e-beep" in response["text"]
    finally:
        runtime.stop()


def test_native_window_and_browser_fallback(monkeypatch):
    assert parse_args(["--browser"]).browser is True
    assert hud_wants_browser(["--browser"]) is True
    monkeypatch.setenv("LUNA_HUD_BROWSER", "1")
    assert hud_wants_browser([]) is True

    created = {}

    def create_window(title, url, **kwargs):
        created.update(title=title, url=url, **kwargs)
        return object()

    def start(gui=None):
        created["gui"] = gui

    import types
    import sys

    monkeypatch.setitem(sys.modules, "webview", types.SimpleNamespace(create_window=create_window, start=start))
    assert open_desktop_hud("http://127.0.0.1:5173/") is True
    assert created["gui"] == "edgechromium"

    import builtins

    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name == "webview":
            raise ImportError("no webview")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    assert open_desktop_hud("http://127.0.0.1:5173/") is False


def test_vite_renderer_serves_hud_shell():
    node = check_node()
    vite = check_vite()
    assert node.ok, node.detail
    assert vite.ok, vite.detail
    owned = False
    server = None
    try:
        if not url_is_up(HUD_URL):
            server = subprocess.Popen(
                [node.detail, str(VITE_ENTRY), "--host", "127.0.0.1", "--strictPort"],
                cwd=str(RENDERER_DIR),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            owned = True
            for _ in range(80):
                if url_is_up(HUD_URL):
                    break
                if server.poll() is not None:
                    raise AssertionError("Renderer server exited. Run npm.cmd install in renderer first.")
                time.sleep(0.25)
            else:
                raise AssertionError("Renderer did not start at http://127.0.0.1:5173/")
        import urllib.request

        with urllib.request.urlopen(HUD_URL, timeout=3) as response:
            html = response.read().decode("utf-8", errors="replace")
        assert "O.R.I.O.N" in html or "orion" in html.lower() or "vite" in html.lower()
        index = (ROOT / "renderer" / "index.html").read_text(encoding="utf-8")
        assert "SETTINGS" in index
        assert 'id="orb-canvas"' in index
        assert 'id="keys-drawer"' in index
    finally:
        if owned and server is not None:
            server.terminate()
            try:
                server.wait(timeout=4)
            except subprocess.TimeoutExpired:
                server.kill()


def _resolve_orb_state(
    phase: str,
    effort: str,
    tools: int,
    wake_at: float,
    done_at: float,
    error_at: float,
    now: float,
) -> str:
    error_ms, wake_ms, done_ms = 2600, 700, 1800
    if now - error_at < error_ms:
        return "error"
    if now - wake_at < wake_ms:
        return "wake"
    if phase == "thinking":
        return "tool" if tools > 0 else effort
    if phase == "speaking":
        return "speak"
    if now - done_at < done_ms:
        return "success"
    return "listen" if phase == "listening" else "idle"


def test_particle_orb_states_cover_hud_phases():
    source = (ROOT / "renderer" / "src" / "orbStates.ts").read_text(encoding="utf-8")
    for state in ("idle", "wake", "listen", "easy", "normal", "hard", "tool", "speak", "success", "error"):
        assert f"{state}:" in source
    assert "WAKE_MS = 700" in source
    assert "DONE_MS = 1800" in source
    assert "ERROR_MS = 2600" in source
    assert _resolve_orb_state("idle", "normal", 0, -1e9, -1e9, -1e9, 0) == "idle"
    assert _resolve_orb_state("listening", "normal", 0, -1e9, -1e9, -1e9, 0) == "listen"
    assert _resolve_orb_state("thinking", "normal", 0, -1e9, -1e9, -1e9, 0) == "normal"
    assert _resolve_orb_state("thinking", "hard", 2, -1e9, -1e9, -1e9, 0) == "tool"
    assert _resolve_orb_state("speaking", "normal", 0, -1e9, -1e9, -1e9, 0) == "speak"
    assert _resolve_orb_state("idle", "normal", 0, -1e9, -1e9, 0, 100) == "error"
    assert _resolve_orb_state("idle", "normal", 0, 0, -1e9, -1e9, 100) == "wake"
    assert _resolve_orb_state("idle", "normal", 0, -1e9, 0, -1e9, 100) == "success"
