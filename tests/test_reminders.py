"""Persistent SQLite reminders, clock-time parsing, and toast on fire."""

import datetime

from luna.timers import TimerManager, parse_timer_request
from main import LunaAssistant
from luna.config import LunaConfig
from luna.memory import MemoryStore


def test_clock_reminders_go_through_the_assistant(tmp_path):
    now = datetime.datetime(2026, 12, 22, 13, 24)
    cfg = LunaConfig(db_path=tmp_path / "luna.db", safe_files_dir=tmp_path / "notes")
    toasts = []
    tm = TimerManager(
        db_path=cfg.db_path,
        now_fn=lambda: now,
        toaster=lambda title, msg: toasts.append((title, msg)) or True,
    )
    assistant = LunaAssistant(
        config=cfg,
        memory=MemoryStore(cfg.db_path),
        timers=tm,
        now_fn=lambda: now,
    )
    reply = assistant.handle_input("remind me at 7pm to stretch")
    assert "stretch" in reply.text.lower()
    assert "19:00" in reply.text or "7" in reply.text.lower()
    assert "stretch" in tm.list_timers().lower()


def test_reminders_persist_across_timer_manager_restart(tmp_path):
    db = tmp_path / "luna.db"
    toasts = []
    first = TimerManager(db_path=db, toaster=lambda *_: True)
    entry = first.add_timer(180, "Drink water")
    tid = entry.timer_id

    second = TimerManager(db_path=db, toaster=lambda t, m: toasts.append(m) or True)
    assert "Drink water" in second.list_timers()
    second._fire(tid)
    assert any("Drink water" in msg for msg in toasts)

    third = TimerManager(db_path=db, toaster=lambda *_: True)
    assert third.list_timers() == "No active timers."


def test_parse_tomorrow_at_clock():
    now = datetime.datetime(2026, 12, 22, 8, 0)
    seconds, label = parse_timer_request("remind me tomorrow at 8am to standup", now=now)
    assert label == "standup"
    assert seconds == 24 * 3600
