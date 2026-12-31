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


def test_abrupt_client_close_is_cleaned_up():
    from websockets.exceptions import ConnectionClosed

    class ClosedSocket:
        def __iter__(self):
            return self

        def __next__(self):
            raise ConnectionClosed(None, None)

    bridge = RendererBridge(bind=False, on_message=lambda event: None)
    socket = ClosedSocket()
    bridge._handle_client(socket)

    assert socket not in bridge._clients
