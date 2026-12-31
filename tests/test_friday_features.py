"""Tests for F.R.I.D.A.Y.-style telemetry, background timers, clipboard copilot, routines, and HUD."""

import datetime
import tkinter as tk
from types import SimpleNamespace

from Gui import LunaGUI
from luna.auth import AuthManager
from luna.brain import LunaBrain
from luna.config import LunaConfig
from luna.memory import MemoryStore
from luna.system_ops import SystemController
from luna.telemetry import SystemSnapshot, SystemTelemetry
from luna.timers import TimerManager, parse_timer_request
from luna.tools import ToolRegistry
from luna.voice import VoiceIO
from main import LunaAssistant


def test_telemetry_snapshot_and_assistant_commands(tmp_path):
    tel = SystemTelemetry()
    report = tel.format_report(check_network=False)
    assert "Diagnostics:" in report
    assert "Disk" in report

    # Mocked telemetry inside LunaAssistant returns deterministic 0-token replies
    class FakeTelemetry(SystemTelemetry):
        def snapshot(self, check_network: bool = True) -> SystemSnapshot:
            return SystemSnapshot(
                cpu_percent=12.5,
                ram_percent=42.0,
                ram_used_gb=6.7,
                ram_total_gb=16.0,
                disk_free_gb=120.0,
                disk_total_gb=256.0,
                battery_percent=88,
                charging=True,
                online=True,
                uptime_hours=5.2,
            )

        def get_cpu_percent(self):
            return 12.5

        def get_memory_info(self):
            return (42.0, 6.7, 16.0)

        def get_battery_info(self):
            return (88, True)

    cfg = LunaConfig(db_path=tmp_path / "luna.db", safe_files_dir=tmp_path / "notes")
    assistant = LunaAssistant(config=cfg, memory=MemoryStore(cfg.db_path), telemetry=FakeTelemetry())

    r_diag = assistant.handle_input("diagnostics")
    assert "CPU 12.5%" in r_diag.text and "Battery 88%" in r_diag.text and r_diag.tokens_used == 0
    assert assistant.handle_input("system info").text == r_diag.text
    assert assistant.handle_input("sytem infomation").text == r_diag.text
    assert "12.5%" in assistant.handle_input("cpu").text
    assert "42%" in assistant.handle_input("ram").text
    assert "88%" in assistant.handle_input("battery").text
    assert "120.0/256.0 GB" in assistant.handle_input("disk").text


def test_timer_parsing_and_trigger_callback(tmp_path):
    now = datetime.datetime(2026, 12, 22, 13, 24)
    assert parse_timer_request("set timer for 5 minutes") == (300, "Timer")
    assert parse_timer_request("remind me in 10m to check build") == (600, "check build")
    assert parse_timer_request("pomodoro") == (1500, "Pomodoro focus session")
    assert parse_timer_request("remind me at 7pm to stretch", now=now) == (
        5 * 3600 + 36 * 60,
        "stretch",
    )
    assert parse_timer_request("remind me tomorrow to call mom", now=now) == (
        int((datetime.datetime(2026, 12, 23, 9, 0) - now).total_seconds()),
        "call mom",
    )
    evening = datetime.datetime(2026, 12, 22, 20, 0)
    secs, label = parse_timer_request("remind me at 7pm", now=evening)
    assert label == "Reminder"
    assert secs == int((datetime.datetime(2026, 12, 23, 19, 0) - evening).total_seconds())

    alerts = []
    tm = TimerManager(on_trigger=lambda msg: alerts.append(msg))
    entry = tm.add_timer(60, "Stretch")
    assert "Stretch" in tm.list_timers()

    # Fire directly without sleeping
    tm._fire(entry.timer_id)
    assert alerts == ["Alert: Stretch complete."]
    assert tm.list_timers() == "No active timers."

    entry2 = tm.add_timer(120, "Deploy")
    assert "Cancelled 1 timer" in tm.cancel_all()
    assert entry2.timer_id != entry.timer_id


def test_briefing_coding_mode_and_clipboard_copilot(tmp_path):
    launched = []
    urls = []
    auth = AuthManager(pin="1234")
    sys_ctrl = SystemController(
        auth=auth,
        url_opener=lambda u: urls.append(u) or True,
        process_launcher=lambda cmd: launched.append(cmd),
    )

    class FakeClient:
        def __init__(self):
            self.chat = SimpleNamespace(
                completions=SimpleNamespace(
                    create=lambda **kw: SimpleNamespace(
                        choices=[
                            SimpleNamespace(
                                message=SimpleNamespace(content="Clipboard summary.", tool_calls=None)
                            )
                        ],
                        usage=SimpleNamespace(prompt_tokens=15, completion_tokens=5),
                    )
                )
            )

    cfg = LunaConfig(
        hf_token="hf_test",
        llm_provider="huggingface",
        db_path=tmp_path / "luna.db",
        safe_files_dir=tmp_path / "notes",
    )
    mem = MemoryStore(cfg.db_path)
    brain = LunaBrain(cfg, mem, client_factory=lambda *_: FakeClient(), ollama_probe=lambda _: False)
    tools = ToolRegistry(
        db_path=cfg.db_path,
        safe_files_dir=cfg.safe_files_dir,
        auth=auth,
        system=sys_ctrl,
        clipboard_reader=lambda: "def add(a, b): return a + b",
    )
    tm = TimerManager()
    fixed_dt = datetime.datetime(2026, 12, 17, 9, 0)

    assistant = LunaAssistant(
        config=cfg,
        auth=auth,
        system=sys_ctrl,
        now_fn=lambda: fixed_dt,
        memory=mem,
        brain=brain,
        tools=tools,
        timers=tm,
    )

    # Zero-token direct clipboard read
    r_clip = assistant.handle_input("read clipboard")
    assert "def add(a, b)" in r_clip.text and r_clip.tokens_used == 0

    # AI clipboard summarize
    r_sum = assistant.handle_input("summarize clipboard")
    assert r_sum.text == "Clipboard summary." and r_sum.tokens_used == 20

    # Briefing (0 tokens)
    r_brief = assistant.handle_input("briefing")
    assert "Briefing for Thursday, Dec 17 at 09:00" in r_brief.text and r_brief.tokens_used == 0

    # Coding mode waits for confirmation before launching apps
    r_code = assistant.handle_input("coding mode")
    assert r_code.confirmation and r_code.tokens_used == 0
    assert launched == []
    assert urls == []
    r_ok = assistant.handle_input("confirm")
    assert "Coding mode engaged" in r_ok.text and r_ok.tokens_used == 0
    assert ["code"] in launched
    assert "https://github.com" in urls
    tm.cancel_all()


def test_friday_hud_telemetry_and_alert_state(tmp_path):
    try:
        root = tk.Tk()
    except tk.TclError:
        return

    root.withdraw()
    try:
        cfg = LunaConfig(db_path=tmp_path / "luna.db", safe_files_dir=tmp_path / "notes")
        mem = MemoryStore(cfg.db_path)
        brain = LunaBrain(cfg, mem, ollama_probe=lambda _: False)
        assistant = LunaAssistant(config=cfg, memory=mem, brain=brain)
        voice = VoiceIO(enabled_tts=False)

        gui = LunaGUI(
            root=root,
            assistant=assistant,
            voice=voice,
            enable_telemetry_poll=False,
        )
        assert "CPU" in gui.telemetry_var.get()
        assert "RAM" in gui.telemetry_var.get()

        gui._show_alert("Alert: Pomodoro complete.")
        assert gui.output_var.get() == "Alert: Pomodoro complete."
        assert gui.face.state == "alert"
    finally:
        root.destroy()
