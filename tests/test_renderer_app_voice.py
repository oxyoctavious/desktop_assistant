"""HUD MIC is push-to-talk, review-then-send — not wake-word and not auto-submit."""

from pathlib import Path
import json
import time

import pytest

from luna.config import LunaConfig
from luna.memory import MemoryStore
from luna.renderer_bridge import RendererBridge
from luna.voice import ListenResult
from main import LunaAssistant
from renderer_app import apply_listen_result, process_hud_query, start_hud_listen


ROOT = Path(__file__).resolve().parent.parent
SOURCE = (ROOT / "renderer_app.py").read_text(encoding="utf-8")


def test_hud_does_not_start_continuous_wake_word_listener():
    assert "continuous_voice_listener" not in SOURCE
    assert "require_wake_word=True" not in SOURCE
    assert "process_query(result.text)" not in SOURCE
    assert "LunaAssistant()" in SOURCE


def test_listen_success_fills_transcript_without_running_command():
    events = []

    def publish(kind, **data):
        events.append({"type": kind, **data})

    apply_listen_result(publish, ListenResult(ok=True, text="set a timer for 5 minutes"))
    assert events[0] == {"type": "transcript", "text": "set a timer for 5 minutes"}
    assert events[1]["type"] == "state"
    assert events[1]["state"] == "idle"
    assert not any(event["type"] == "response" for event in events)
    assert not any(event.get("state") == "thinking" for event in events)


def test_listen_failure_surfaces_error_in_hud():
    events = []

    def publish(kind, **data):
        events.append({"type": kind, **data})

    apply_listen_result(publish, ListenResult(ok=False, error="I didn’t hear anything."))
    assert events[0] == {"type": "error", "text": "I didn’t hear anything."}
    assert events[1] == {"type": "state", "state": "idle"}


def test_start_hud_listen_uses_voice_capture():
    events = []

    class FakeVoice:
        def listen_once(self, timeout: int = 8, phrase_time_limit: int = 12) -> ListenResult:
            return ListenResult(ok=True, text="what time is it")

    start_hud_listen(FakeVoice(), lambda kind, **data: events.append({"type": kind, **data}))
    assert events[0]["type"] == "transcript"
    assert events[0]["text"] == "what time is it"


def test_listen_websocket_puts_transcript_not_query():
    pytest.importorskip("websockets")
    from websockets.sync.client import connect

    class FakeVoice:
        def listen_once(self, timeout: int = 8, phrase_time_limit: int = 12) -> ListenResult:
            return ListenResult(ok=True, text="remind me in 10 minutes")

    port = 18765
    received = []

    def on_message(event):
        if event.get("type") == "listen":
            start_hud_listen(FakeVoice(), bridge.publish)

    bridge = RendererBridge(host="127.0.0.1", port=port, on_message=on_message)
    try:
        assert bridge.wait_until_ready(timeout=2)
        with connect(f"ws://127.0.0.1:{port}", open_timeout=2) as socket:
            socket.send(json.dumps({"source": "renderer", "type": "listen"}))
            deadline = time.time() + 2
            while time.time() < deadline:
                try:
                    received.append(json.loads(socket.recv(timeout=0.4)))
                except TimeoutError:
                    continue
                types = {item.get("type") for item in received}
                if "transcript" in types:
                    break
        types = {item.get("type") for item in received}
        assert "transcript" in types
        assert any(item.get("text") == "remind me in 10 minutes" for item in received)
        assert "response" not in types
        assert not any(item.get("state") == "thinking" for item in received)
    finally:
        bridge.close()


class _FakeVoice:
    def __init__(self) -> None:
        self.spoken: list[str] = []

    def speak(self, text, on_done=None):
        self.spoken.append(text)
        if on_done is not None:
            on_done()


def test_time_query_publishes_response_and_speaks(tmp_path):
    events = []
    voice = _FakeVoice()
    cfg = LunaConfig(db_path=tmp_path / "luna.db", safe_files_dir=tmp_path / "notes")
    assistant = LunaAssistant(config=cfg, memory=MemoryStore(cfg.db_path))
    process_hud_query(assistant, voice, lambda kind, **data: events.append({"type": kind, **data}), "what is the time")
    kinds = [event["type"] for event in events]
    assert kinds[:3] == ["state", "response", "state"]
    assert events[0]["state"] == "thinking"
    assert "The time is" in events[1]["text"]
    assert events[2]["state"] == "speaking"
    assert any(event.get("state") == "idle" for event in events)
    assert voice.spoken and "The time is" in voice.spoken[0]


def test_empty_assistant_reply_is_visible_error():
    events = []
    voice = _FakeVoice()

    class Silent:
        def handle_input(self, query):
            return type("R", (), {"text": ""})()

    process_hud_query(Silent(), voice, lambda kind, **data: events.append({"type": kind, **data}), "what is the time")
    assert any(event["type"] == "error" for event in events)
    assert not any(event["type"] == "response" for event in events)
    assert voice.spoken == []


def test_query_websocket_time_returns_response(tmp_path):
    pytest.importorskip("websockets")
    from websockets.sync.client import connect

    cfg = LunaConfig(db_path=tmp_path / "luna.db", safe_files_dir=tmp_path / "notes")
    assistant = LunaAssistant(config=cfg, memory=MemoryStore(cfg.db_path))
    voice = _FakeVoice()
    port = 18766
    received = []

    def on_message(event):
        if event.get("type") == "query":
            process_hud_query(assistant, voice, bridge.publish, str(event.get("text", "")))

    bridge = RendererBridge(host="127.0.0.1", port=port, on_message=on_message)
    try:
        assert bridge.wait_until_ready(timeout=2)
        with connect(f"ws://127.0.0.1:{port}", open_timeout=2) as socket:
            socket.send(json.dumps({"source": "renderer", "type": "query", "text": "what is the time"}))
            deadline = time.time() + 3
            while time.time() < deadline:
                try:
                    received.append(json.loads(socket.recv(timeout=0.4)))
                except TimeoutError:
                    continue
                types = {item.get("type") for item in received}
                states = {item.get("state") for item in received}
                if "response" in types and "speaking" in states:
                    break
        response = next(item for item in received if item.get("type") == "response")
        assert "The time is" in response["text"]
        assert any(item.get("state") == "speaking" for item in received)
        assert voice.spoken and "The time is" in voice.spoken[0]
    finally:
        bridge.close()
