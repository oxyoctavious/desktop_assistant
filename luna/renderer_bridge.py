"""Local-only WebSocket event bridge from the Python assistant to its 3D renderer."""

from __future__ import annotations

import json
import queue
import threading
from typing import Any, Callable, Optional


PublishHook = Callable[[str], None]


class RendererBridge:
    """Broadcast small UI events to renderer tabs connected on loopback."""

    def __init__(
        self,
        host: str = "127.0.0.1",
        port: int = 8765,
        on_message=None,
        bind: bool = True,
        on_publish: Optional[PublishHook] = None,
    ) -> None:
        self.host = host
        self.port = port
        self.on_message = on_message
        self.bind = bind
        self.on_publish = on_publish
        self._clients: set[queue.SimpleQueue[str]] = set()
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
        outgoing: queue.SimpleQueue[str] = queue.SimpleQueue()
        with self._lock:
            self._clients.add(outgoing)
        try:
            while True:
                self._drain_outgoing(websocket, outgoing)
                try:
                    message = websocket.recv(timeout=0.05)
                except TimeoutError:
                    continue
                except Exception:
                    break
                if self.on_message is None:
                    continue
                try:
                    event = json.loads(message)
                except (json.JSONDecodeError, TypeError):
                    continue
                # Dispatch off the receive thread so the pump can keep sending.
                threading.Thread(
                    target=self._dispatch,
                    args=(event,),
                    daemon=True,
                    name="luna-bridge-dispatch",
                ).start()
        finally:
            with self._lock:
                self._clients.discard(outgoing)

    def _drain_outgoing(self, websocket: Any, outgoing: queue.SimpleQueue[str]) -> None:
        while True:
            try:
                payload = outgoing.get_nowait()
            except queue.Empty:
                return
            try:
                websocket.send(payload)
            except Exception as exc:
                self.last_error = f"Send failed: {exc}"
                raise

    def _dispatch(self, event: Any) -> None:
        try:
            self.on_message(event)
        except Exception as exc:
            self.last_error = f"Handler failed: {exc}"

    def publish(self, event_type: str, **data: Any) -> None:
        payload = json.dumps({"source": "luna", "type": event_type, **data}, ensure_ascii=False)
        with self._lock:
            clients = tuple(self._clients)
        for outgoing in clients:
            outgoing.put(payload)
        hook = self.on_publish
        if hook is not None:
            try:
                hook(payload)
            except Exception as exc:
                self.last_error = f"Publish hook failed: {exc}"

    def close(self) -> None:
        if self._server is not None:
            self._server.shutdown()
