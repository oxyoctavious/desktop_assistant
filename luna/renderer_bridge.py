"""Local-only WebSocket event bridge from the Python assistant to its 3D renderer."""

from __future__ import annotations

import json
import threading
from typing import Any


class RendererBridge:
    """Broadcast small UI events to renderer tabs connected on loopback."""

    def __init__(
        self,
        host: str = "127.0.0.1",
        port: int = 8765,
        on_message=None,
        bind: bool = True,
    ) -> None:
        self.host = host
        self.port = port
        self.on_message = on_message
        self.bind = bind
        self._clients: set[Any] = set()
        self._lock = threading.Lock()
        self._server = None
        self._ready = threading.Event()
        self.last_error = ""
        if not bind:
            self._ready.set()
            return
        self._thread = threading.Thread(target=self._run, name="luna-renderer-bridge", daemon=True)
        self._thread.start()

    def _run(self) -> None:
        try:
            from websockets.sync.server import serve

            self._server = serve(self._handle_client, self.host, self.port)
            self._ready.set()
            self._server.serve_forever()
        except OSError as exc:
            detail = str(exc)
            if "10048" in detail or getattr(exc, "winerror", None) == 10048:
                self.last_error = (
                    f"Port {self.port} is already in use. Stop the other ORION process "
                    f"(Gui.py or a leftover renderer_app.py) and retry. ({exc})"
                )
            else:
                self.last_error = detail
            self._ready.set()
        except Exception as exc:
            self.last_error = str(exc)
            self._ready.set()

    def wait_until_ready(self, timeout: float = 5.0) -> bool:
        """Wait for the loopback server to bind, returning false with last_error on failure."""
        if not self._ready.wait(timeout):
            self.last_error = f"WebSocket server did not start within {timeout:g} seconds."
            return False
        if not self.bind:
            return True
        return self._server is not None and not self.last_error

    def _handle_client(self, websocket: Any) -> None:
        from websockets.exceptions import ConnectionClosed

        with self._lock:
            self._clients.add(websocket)
        try:
            try:
                for message in websocket:
                    if self.on_message is None:
                        continue
                    try:
                        event = json.loads(message)
                    except (json.JSONDecodeError, TypeError):
                        continue
                    # Dispatch off the receive thread so publish() can send on this socket.
                    threading.Thread(
                        target=self._dispatch,
                        args=(event,),
                        daemon=True,
                        name="luna-bridge-dispatch",
                    ).start()
            except ConnectionClosed:
                pass
        finally:
            with self._lock:
                self._clients.discard(websocket)

    def _dispatch(self, event: Any) -> None:
        try:
            self.on_message(event)
        except Exception as exc:
            self.last_error = f"Handler failed: {exc}"

    def publish(self, event_type: str, **data: Any) -> None:
        payload = json.dumps({"source": "luna", "type": event_type, **data}, ensure_ascii=False)
        with self._lock:
            clients = tuple(self._clients)
        stale = []
        for client in clients:
            try:
                client.send(payload)
            except Exception:
                stale.append(client)
        if stale:
            with self._lock:
                self._clients.difference_update(stale)

    def close(self) -> None:
        if self._server is not None:
            self._server.shutdown()
