"""Renderer bridge bind ownership and timer-alert helper behavior."""

import json
import time

import pytest

from luna.renderer_bridge import RendererBridge
from renderer_app import port_in_use


def test_bind_false_does_not_own_the_port():
    occupied = port_in_use("127.0.0.1", 8765)
    bridge = RendererBridge(bind=False, on_message=lambda event: None)
    try:
        bridge.publish("state", state="idle")
        assert bridge._server is None
        assert bridge.wait_until_ready(timeout=0.2) is True
        # Tk HUD must not take 8765.
        assert port_in_use("127.0.0.1", 8765) == occupied
    finally:
        bridge.close()


def test_publish_reaches_idle_websocket_client():
    """WebView sits in recv(); replies must still arrive (queued send on the pump)."""
    pytest.importorskip("websockets")
    from websockets.sync.client import connect

    port = 18767
    bridge = RendererBridge(host="127.0.0.1", port=port, on_message=lambda event: None)
    try:
        assert bridge.wait_until_ready(timeout=2)
        with connect(f"ws://127.0.0.1:{port}", open_timeout=2) as socket:
            time.sleep(0.12)
            bridge.publish("response", text="The time is 12:00.")
            got = json.loads(socket.recv(timeout=2))
        assert got["source"] == "luna"
        assert got["type"] == "response"
        assert "12:00" in got["text"]
    finally:
        bridge.close()


def test_on_publish_hook_receives_payload():
    seen = []
    bridge = RendererBridge(bind=False, on_publish=seen.append)
    try:
        bridge.publish("response", text="The time is 09:00.")
        assert len(seen) == 1
        payload = json.loads(seen[0])
        assert payload["type"] == "response"
        assert "09:00" in payload["text"]
    finally:
        bridge.close()
