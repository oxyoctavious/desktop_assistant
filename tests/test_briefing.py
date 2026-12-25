"""Clock-based local morning digest: parse time, compose, catch-up once per day."""

import datetime
import time

from luna.briefing import (
    MorningDigest,
    next_briefing_at,
    parse_briefing_at,
    should_fire_briefing,
)
from luna.config import LunaConfig
from luna.memory import MemoryStore
from luna.timers import TimerManager
from luna.tools import ToolRegistry
from luna.auth import AuthManager
from luna.system_ops import SystemController
from main import LunaAssistant


def test_parse_briefing_at():
    assert parse_briefing_at("07:30") == (7, 30)
    assert parse_briefing_at("7:30") == (7, 30)
    assert parse_briefing_at("08:00") == (8, 0)
    assert parse_briefing_at("off") is None
    assert parse_briefing_at("") is None
    assert parse_briefing_at("25:00") is None
    assert parse_briefing_at("not-a-time") is None


def test_config_briefing_at_from_env(tmp_path, monkeypatch):
    monkeypatch.setenv("LUNA_BRIEFING_AT", "08:15")
    env_file = tmp_path / ".env"
    env_file.write_text("", encoding="utf-8")
    cfg = LunaConfig.from_env(env_path=env_file)
    assert cfg.briefing_at == "08:15"

    monkeypatch.setenv("LUNA_BRIEFING_AT", "off")
    cfg_off = LunaConfig.from_env(env_path=env_file)
    assert cfg_off.briefing_at is None


def test_next_and_should_fire():
    morning = datetime.datetime(2026, 12, 25, 6, 0)
    assert next_briefing_at(morning, 7, 30) == datetime.datetime(2026, 12, 25, 7, 30)
    assert should_fire_briefing(morning, 7, 30, None) is False

    after = datetime.datetime(2026, 12, 25, 8, 0)
    assert should_fire_briefing(after, 7, 30, None) is True
    assert next_briefing_at(after, 7, 30, last_fired_date=after.date()) == datetime.datetime(
        2026, 12, 26, 7, 30
    )
    assert should_fire_briefing(after, 7, 30, after.date()) is False


def test_catch_up_fires_once(tmp_path):
    now = datetime.datetime(2026, 12, 25, 8, 0)
    fired = []
    toasts = []
    digest = MorningDigest(
        compose=lambda: "Hello digest",
        hour=7,
        minute=30,
        db_path=tmp_path / "luna.db",
        now_fn=lambda: now,
        toaster=lambda title, msg: toasts.append((title, msg)) or True,
        on_fire=fired.append,
    )
    assert digest.maybe_catch_up() is True
    assert fired == ["Hello digest"]
    assert toasts and toasts[0][1] == "Hello digest"
    assert digest.maybe_catch_up() is False
    assert fired == ["Hello digest"]


def test_before_clock_does_not_catch_up(tmp_path):
    now = datetime.datetime(2026, 12, 25, 6, 45)
    fired = []
    digest = MorningDigest(
        compose=lambda: "too early",
        hour=7,
        minute=30,
        db_path=tmp_path / "luna.db",
        now_fn=lambda: now,
        toaster=lambda *_: True,
        on_fire=fired.append,
    )
    assert digest.maybe_catch_up() is False
    assert fired == []


def test_thread_fires_catch_up_then_stop(tmp_path):
    now = datetime.datetime(2026, 12, 25, 7, 30, 1)
    fired = []
    digest = MorningDigest(
        compose=lambda: "digest-body",
        hour=7,
        minute=30,
        db_path=tmp_path / "digest.db",
        now_fn=lambda: now,
        toaster=lambda *_: True,
        on_fire=fired.append,
    )
    digest.start()
    deadline = time.time() + 2.0
    while not fired and time.time() < deadline:
        time.sleep(0.02)
    digest.stop()
    assert fired == ["digest-body"]


def test_compose_briefing_includes_local_sections(tmp_path):
    now = datetime.datetime(2026, 12, 25, 8, 0)
    wall = now.timestamp()
    cfg = LunaConfig(db_path=tmp_path / "luna.db", safe_files_dir=tmp_path / "notes")
    tm = TimerManager(
        db_path=cfg.db_path,
        now_fn=lambda: now,
        wall_clock=lambda: wall,
        toaster=lambda *_: True,
    )
    tm.add_timer(4 * 3600, "standup")
    auth = AuthManager(pin=None)
    tools = ToolRegistry(
        db_path=cfg.db_path,
        safe_files_dir=cfg.safe_files_dir,
        auth=auth,
        system=SystemController(auth=auth),
    )
    tools.add_task("Ship digest")
    assistant = LunaAssistant(
        config=cfg,
        memory=MemoryStore(cfg.db_path),
        tools=tools,
        timers=tm,
        now_fn=lambda: now,
    )
    text = assistant.compose_briefing()
    assert "Good morning." in text
    assert "Briefing for Friday, Dec 25 at 08:00" in text
    assert "standup" in text
    assert "Ship digest" in text
    assert "Diagnostics:" in text
    assert "gmail" not in text.lower()
    assert "calendar" not in text.lower()

    pulled = assistant.handle_input("briefing")
    assert pulled.tokens_used == 0
    assert "standup" in pulled.text
    assert "Ship digest" in pulled.text
    tm.cancel_all()


def test_disabled_digest_does_not_start():
    fired = []
    digest = MorningDigest(
        compose=lambda: "nope",
        enabled=False,
        toaster=lambda *_: True,
        on_fire=fired.append,
    )
    digest.start()
    assert digest._thread is None
    assert digest.maybe_catch_up() is False
    assert fired == []
