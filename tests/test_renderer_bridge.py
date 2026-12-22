"""Renderer bridge bind ownership and timer-alert helper behavior."""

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
