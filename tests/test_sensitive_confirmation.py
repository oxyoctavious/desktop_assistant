"""Sensitive-tool confirmation: pending, confirm, cancel, timeout, no secrets."""

import sqlite3
import time

from luna.auth import AuthManager
from luna.confirmations import ConfirmationGate, sanitize_details
from luna.config import LunaConfig
from luna.hud_runtime import HudRuntime
from luna.memory import MemoryStore
from luna.runtime_checks import free_loopback_port
from luna.system_ops import SystemController
from luna.tools import ToolRegistry
from luna.voice import VoiceIO
from main import LunaAssistant


def test_sanitize_details_strips_secrets():
    details = sanitize_details(
        {"application": "notepad", "pin": "4321", "password": "hunter2", "task_id": 3}
    )
    assert details == {"application": "notepad", "task_id": 3}
    assert "4321" not in str(details)


def test_open_application_is_not_run_until_confirmed(tmp_path):
    launched = []
    auth = AuthManager(pin=None)
    tools = ToolRegistry(
        db_path=tmp_path / "luna.db",
        safe_files_dir=tmp_path / "notes",
        auth=auth,
        system=SystemController(
            auth=auth,
            process_launcher=lambda command: launched.append(command),
        ),
    )

    pending = tools.execute_tool_call("open_application", {"application": "notepad", "pin": "9999"})
    assert pending.needs_confirmation
    assert launched == []
    assert "9999" not in str(pending.confirmation)
    assert "pin" not in pending.confirmation["details"]
    assert pending.confirmation["details"]["application"] == "notepad"

    cancelled = tools.cancel_pending(pending.confirmation["id"])
    assert "Cancelled" in cancelled.text
    assert launched == []

    again = tools.execute_tool_call("open_application", {"application": "notepad"})
    done = tools.confirm_pending(again.confirmation["id"])
    assert "Launch request sent for notepad" in done.text
    assert launched == [["notepad.exe"]]

    with sqlite3.connect(tmp_path / "luna.db") as conn:
        rows = conn.execute(
            "SELECT action, outcome FROM tool_audit ORDER BY id"
        ).fetchall()
    assert ("open_application", "pending") in rows
    assert ("open_application", "denied") in rows
    assert ("open_application", "confirmed") in rows
    assert ("open_application", "completed") in rows


def test_expired_confirmation_does_not_run(tmp_path):
    clock = {"now": 100.0}
    gate = ConfirmationGate(timeout_seconds=5, now_fn=lambda: clock["now"])
    auth = AuthManager(pin=None)
    launched = []
    tools = ToolRegistry(
        db_path=tmp_path / "luna.db",
        safe_files_dir=tmp_path / "notes",
        auth=auth,
        system=SystemController(
            auth=auth,
            process_launcher=lambda command: launched.append(command),
        ),
        confirmations=gate,
    )
    pending = tools.execute_tool_call("open_application", {"application": "calculator"})
    clock["now"] = 120.0
    expired = tools.confirm_pending(pending.confirmation["id"])
    assert "expired" in expired.text.lower()
    assert launched == []


def test_assistant_open_and_lock_use_confirmation(tmp_path):
    launched = []
    locked = []
    auth = AuthManager(pin="1234")
    cfg = LunaConfig(db_path=tmp_path / "luna.db", briefing_at=None, web_search="off")
    assistant = LunaAssistant(
        config=cfg,
        auth=auth,
        memory=MemoryStore(cfg.db_path),
        system=SystemController(
            auth=auth,
            process_launcher=lambda command: launched.append(command),
            lock_fn=lambda: locked.append(True),
            os_runner=lambda cmd: 0,
        ),
    )

    opened = assistant.handle_input("open notepad")
    assert opened.confirmation
    assert launched == []
    assistant.handle_input("confirm")
    assert launched == [["notepad.exe"]]

    denied = assistant.handle_input("lock screen")
    assert "denied" in denied.text.lower()
    assert locked == []
    assert denied.confirmation is None

    auth.handle_query("authenticate 1234")
    pending_lock = assistant.handle_input("lock screen")
    assert pending_lock.confirmation
    assert locked == []
    assistant.handle_input("confirm")
    assert locked == [True]


def test_rejected_confirmation_stops_tool_plan(tmp_path):
    launched = []
    auth = AuthManager(pin=None)
    tools = ToolRegistry(
        db_path=tmp_path / "luna.db",
        safe_files_dir=tmp_path / "notes",
        auth=auth,
        system=SystemController(
            auth=auth,
            process_launcher=lambda command: launched.append(command),
        ),
    )
    pending = tools.execute_tool_call("open_application", {"application": "notepad"})
    tools.execute_tool_call("add_task", {"title": "should still work"})
    tools.cancel_pending(pending.confirmation["id"])
    assert launched == []


def test_hud_publishes_confirmation_and_confirm_event(tmp_path):
    launched = []
    auth = AuthManager(pin=None)
    cfg = LunaConfig(
        db_path=tmp_path / "luna.db",
        safe_files_dir=tmp_path / "notes",
        briefing_at=None,
        web_search="off",
    )
    assistant = LunaAssistant(
        config=cfg,
        auth=auth,
        memory=MemoryStore(cfg.db_path),
        system=SystemController(
            auth=auth,
            process_launcher=lambda command: launched.append(command),
        ),
    )
    runtime = HudRuntime(
        host="127.0.0.1",
        port=free_loopback_port(),
        config=cfg,
        assistant=assistant,
        voice=VoiceIO(enabled_tts=False),
        key_vault=assistant.key_vault,
    )
    runtime.start()
    try:
        runtime.process_query("open calculator", wait=True)
        event = runtime.wait_for_event("confirmation", timeout=4)
        assert event["action"] == "open_application"
        assert launched == []
        runtime.handle_event({"type": "confirmation-confirm", "id": event["id"]})
        deadline_text = None
        for _ in range(50):
            for item in runtime.events():
                if item.get("type") == "response" and "Launch request" in str(item.get("text") or ""):
                    deadline_text = item["text"]
            if deadline_text:
                break
            time.sleep(0.05)
        assert deadline_text
        assert launched == [["calc.exe"]]
    finally:
        runtime.stop()
