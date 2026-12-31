"""HUD session used by renderer_app.py and the Windows runtime E2E suite."""

from __future__ import annotations

from pathlib import Path
import sys
import threading
import time
from typing import Any, Optional

from luna.api_keys import ApiKeyVault
from luna.config import LunaConfig
from luna.integrations import IntegrationRegistry, IntegrationSettingsError
from luna.provenance import sanitize_source_list
from luna.provider_settings import ProviderSettingsError
from luna.renderer_bridge import RendererBridge
from luna.voice import VoiceIO, should_process_voice
from main import LunaAssistant


class HudRuntime:
    """Python-side HUD: assistant, loopback bridge, MIC, TTS, timers, settings."""

    def __init__(
        self,
        *,
        host: str = "127.0.0.1",
        port: int = 8765,
        config: Optional[LunaConfig] = None,
        assistant: Optional[LunaAssistant] = None,
        voice: Optional[VoiceIO] = None,
        key_vault: Optional[ApiKeyVault] = None,
        require_wake_word: bool = False,
        start_continuous_listen: bool = False,
    ) -> None:
        self.host = host
        self.port = port
        self.config = config or LunaConfig.from_env()
        self.key_vault = key_vault
        if self.key_vault is None and assistant is None:
            self.key_vault = ApiKeyVault.system(self.config.db_path.parent / "api_key_index.json")
            self.key_vault.hydrate_from_environment(self.config)
        created_assistant = assistant is None
        self.assistant = assistant or LunaAssistant(
            config=self.config,
            key_vault=self.key_vault,
            require_wake_word=require_wake_word,
        )
        if self.key_vault is None:
            self.key_vault = self.assistant.key_vault
        if created_assistant:
            self.assistant.integrations = IntegrationRegistry.system(
                self.assistant.memory,
                self.config.db_path.parent / "integration_index.json",
            )
            self.assistant.integrations.hydrate_from_environment()
        self.bridge: Optional[RendererBridge] = None
        self.listen_lock = threading.Lock()
        self.start_continuous_listen = start_continuous_listen
        self._events: list[dict[str, Any]] = []
        self._events_lock = threading.Lock()
        self._continuous_stop = threading.Event()
        self.voice = voice or VoiceIO.from_config(
            self.assistant.config,
            on_speech_level=self._on_speech_level,
        )
        if voice is not None and getattr(voice, "_on_speech_level", None) is None:
            voice.set_speech_level_callback(self._on_speech_level)
        self.assistant.timers.set_callback(self._on_timer_alert)
        self.assistant.digest.set_callback(self._on_timer_alert)

    def events(self) -> list[dict[str, Any]]:
        with self._events_lock:
            return list(self._events)

    def clear_events(self) -> None:
        with self._events_lock:
            self._events.clear()

    def publish(self, event_type: str, **data: Any) -> None:
        payload = {"type": event_type, **data}
        with self._events_lock:
            self._events.append(payload)
        if self.bridge is not None:
            self.bridge.publish(event_type, **data)

    def _publish_response(self, reply) -> None:
        self.publish(
            "response",
            text=getattr(reply, "text", "") or "",
            sources=sanitize_source_list(getattr(reply, "sources", ())),
        )

    def wait_for_event(self, event_type: str, timeout: float = 8.0) -> dict[str, Any]:
        deadline = time.time() + timeout
        while time.time() < deadline:
            for event in self.events():
                if event.get("type") == event_type:
                    return event
            time.sleep(0.02)
        raise TimeoutError(f"HUD event '{event_type}' did not arrive within {timeout:g}s")

    def _on_speech_level(self, level: float) -> None:
        self.publish("speech-level", level=level)

    def _on_timer_alert(self, message: str) -> None:
        self.publish("state", state="alert", text=message)
        self.publish("response", text=message, sources=[])
        self.voice.speak(
            message,
            on_done=lambda: self.publish("state", state="idle"),
        )

    def publish_system(self) -> None:
        provider, model, _key, _url = self.assistant.brain.resolve_provider()
        usage = self.assistant.memory.get_usage_summary()
        budget = self.assistant.memory.get_budget_status(
            session_limit=self.assistant.brain.runtime_session_budget(),
            daily_limit=self.assistant.brain.runtime_daily_budget(),
        )
        cost = self.assistant.brain.cost_snapshot()
        if provider in ("none", "offline"):
            brain = "Local · offline"
        elif model:
            brain = f"Local · {provider}/{model}"
        else:
            brain = f"Local · {provider}"
        self.publish(
            "system",
            brain=brain,
            ears="MIC · review then send",
            voice=self.voice.display_voice_name(),
            usage_tokens=usage.total_tokens,
            llm_calls=usage.llm_calls,
            cache_hits=usage.cache_hits,
            session_tokens=budget.session_tokens,
            session_limit=budget.session_limit,
            daily_tokens=budget.daily_tokens,
            daily_limit=budget.daily_limit,
            budget_allowed=budget.allowed,
            cost_label=cost["display"],
            cost_kind=cost["cost_kind"],
            cost_disclaimer=cost["disclaimer"],
        )

    def publish_keys(self, imported: int | None = None) -> None:
        payload: dict[str, Any] = {
            "keys": self.key_vault.public_records() if self.key_vault is not None else []
        }
        if imported is not None:
            payload["imported"] = imported
        self.publish("keys", **payload)

    def publish_settings(self, error: str | None = None) -> None:
        payload = self.assistant.provider_settings_snapshot()
        if error:
            payload["error"] = error
        self.publish("settings", **payload)

    def publish_study(self) -> None:
        self.publish("study", **self.assistant.study.snapshot())

    def process_query(self, query: str, *, wait: bool = False, timeout: float = 12.0) -> None:
        query = query.strip()
        if not query:
            return
        print(f"INPUT: {query}", flush=True)
        self.publish("state", state="thinking", text=query)

        def respond() -> None:
            reply = self.assistant.handle_input(query)
            if reply.confirmation:
                self.publish("confirmation", **reply.confirmation)
            if reply.text:
                print(f"OUTPUT: {reply.text}", flush=True)
            self._publish_response(reply)
            self.publish_study()
            if reply.confirmation:
                self.publish("state", state="alert", text=reply.text)
                self.publish("state", state="idle")
                return
            if reply.text:
                self.publish("state", state="speaking")
                finished = threading.Event()

                def on_done() -> None:
                    self.publish("state", state="idle")
                    finished.set()

                self.voice.speak(reply.text, on_done=on_done)
                if wait:
                    finished.wait(timeout)
            else:
                self.publish("state", state="idle")

        worker = threading.Thread(target=respond, daemon=True, name="orion-hud-query")
        worker.start()
        if wait:
            worker.join(timeout)

    def handle_event(self, event: dict[str, Any]) -> None:
        kind = event.get("type")
        if kind == "hello":
            self.publish_system()
            self.publish_keys()
            self.publish_settings()
            self.publish_study()
            pending = self.assistant.confirmations.current_public()
            if pending:
                self.publish("confirmation", **pending)
            else:
                self.publish("confirmation", status="cleared")
            return
        if kind == "confirmation-confirm":
            self._decide_confirmation(confirm=True, event=event)
            return
        if kind == "confirmation-cancel":
            self._decide_confirmation(confirm=False, event=event)
            return
        if kind == "settings-get":
            self.publish_settings()
            return
        if kind == "settings-save":
            try:
                payload = {
                    key: value
                    for key, value in event.items()
                    if key not in ("type", "source")
                }
                self.assistant.apply_provider_settings(payload)
                self.publish_settings()
                self.publish_system()
            except ProviderSettingsError as extra:
                self.publish_settings(error=str(extra))
            return
        if kind == "settings-reset":
            try:
                self.assistant.reset_provider_settings()
                self.publish_settings()
                self.publish_system()
            except ProviderSettingsError as extra:
                self.publish_settings(error=str(extra))
            return
        if kind == "keys-list":
            self.publish_keys()
            return
        if kind == "keys-add":
            try:
                if self.key_vault is None:
                    raise RuntimeError("API key vault is not available.")
                self.key_vault.add(
                    str(event.get("provider") or ""),
                    str(event.get("secret") or ""),
                    str(event.get("label") or ""),
                )
            except Exception as extra:
                self.publish("error", text=str(extra))
            self.publish_keys()
            return
        if kind == "keys-delete":
            if self.key_vault is not None:
                self.key_vault.delete(str(event.get("id") or ""))
            self.publish_keys()
            return
        if kind == "keys-toggle":
            if self.key_vault is not None:
                self.key_vault.set_enabled(
                    str(event.get("id") or ""),
                    bool(event.get("enabled", True)),
                )
            self.publish_keys()
            return
        if kind == "integrations-secret":
            try:
                self.assistant.integrations.set_secret(
                    str(event.get("id") or ""),
                    str(event.get("secret") or ""),
                )
            except IntegrationSettingsError as extra:
                self.publish_settings(error=str(extra))
                return
            self.publish_settings()
            return
        if kind == "integrations-secret-clear":
            try:
                self.assistant.integrations.clear_secret(str(event.get("id") or ""))
            except IntegrationSettingsError as extra:
                self.publish_settings(error=str(extra))
                return
            self.publish_settings()
            return
        if kind == "study-get":
            self.publish_study()
            return
        if kind == "study-start":
            self.process_query(f"study {event.get('topic') or ''}".strip())
            return
        if kind == "study-quiz":
            topic = str(event.get("topic") or "").strip()
            self.process_query(f"quiz me on {topic}" if topic else "quiz me")
            return
        if kind == "study-cards":
            topic = str(event.get("topic") or "").strip()
            self.process_query(f"flashcards for {topic}" if topic else "flashcards")
            return
        if kind == "study-answer":
            self.process_query(f"study answer {event.get('text') or ''}".strip())
            return
        if kind == "study-next":
            self.process_query("study next")
            return
        if kind == "study-flip":
            self.process_query("study flip")
            return
        if kind == "study-resume":
            topic_id = event.get("id")
            try:
                self.assistant.study.store.set_active(int(topic_id))
            except (TypeError, ValueError):
                pass
            self.process_query("resume study")
            return
        if kind == "keys-import":
            added = 0
            if self.key_vault is not None:
                added = self.key_vault.import_text(str(event.get("text") or ""))
            self.publish_keys(imported=added)
            return
        if kind == "query":
            query = str(event.get("text", "")).strip()
            if query:
                self.process_query(query)
            return
        if kind == "listen":
            self.publish("state", state="listening", text="Listening for your command…")
            threading.Thread(target=self._listen_once, daemon=True, name="orion-hud-listen").start()

    def _decide_confirmation(self, *, confirm: bool, event: dict[str, Any]) -> None:
        confirmation_id = str(event.get("id") or "")
        reply = self.assistant.decide_confirmation(
            confirm=confirm,
            confirmation_id=confirmation_id,
        )
        self.publish("confirmation", status="cleared")
        if reply.text:
            print(f"OUTPUT: {reply.text}", flush=True)
            self._publish_response(reply)
            self.publish("state", state="speaking")
            self.voice.speak(
                reply.text,
                on_done=lambda: self.publish("state", state="idle"),
            )
        else:
            self.publish("state", state="idle")

    def _listen_once(self) -> None:
        if not self.listen_lock.acquire(blocking=False):
            print("ERROR: Continuous microphone listener is already active.", flush=True)
            self.publish("state", state="idle")
            return
        try:
            result = self.voice.listen_once()
        finally:
            self.listen_lock.release()
        if result.ok:
            print(f"INPUT: {result.text}", flush=True)
            self.publish("transcript", text=result.text)
            self.process_query(result.text)
            return
        print(f"ERROR: {result.error}", flush=True)
        self.publish("error", text=result.error)
        self.publish("state", state="idle")

    def _continuous_voice_listener(self) -> None:
        print("Wake-word mode: say 'Hey Luna' followed by a command.", flush=True)
        while not self._continuous_stop.is_set():
            with self.listen_lock:
                result = self.voice.listen_once(timeout=4, phrase_time_limit=6)
            if not result.ok:
                continue
            if should_process_voice(result.text, self.assistant.active):
                self.process_query(result.text)

    def start(self) -> None:
        self.bridge = RendererBridge(host=self.host, port=self.port, on_message=self.handle_event)
        if not self.bridge.wait_until_ready():
            raise RuntimeError(
                "ORION's Python-to-renderer bridge could not start. Install project requirements with "
                f"'{Path(sys.executable).name} -m pip install -r requirements.txt'. "
                f"Details: {self.bridge.last_error}"
            )
        self.assistant.digest.start()
        if self.start_continuous_listen:
            threading.Thread(
                target=self._continuous_voice_listener,
                daemon=True,
                name="luna-continuous-listener",
            ).start()

    def stop(self) -> None:
        self._continuous_stop.set()
        try:
            self.assistant.digest.stop()
        except Exception:
            pass
        if self.bridge is not None:
            self.bridge.close()
            self.bridge = None
