"""Phase 1 tests: config, authentication, system controls, and core coordinator."""

import datetime

from luna.auth import AuthManager
from luna.config import LunaConfig
from luna.system_ops import SystemController
from main import LunaAssistant


class FakeClock:
    def __init__(self, start: float = 100.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def test_config_handles_missing_env_safely(tmp_path, monkeypatch):
    monkeypatch.delenv("VOICE_PIN", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("LUNA_BRIEFING_AT", raising=False)
    env_file = tmp_path / ".env"
    env_file.write_text("", encoding="utf-8")

    cfg = LunaConfig.from_env(env_path=env_file)
    assert cfg.voice_pin is None
    assert cfg.max_tokens == 420
    assert cfg.history_turns == 10
    assert cfg.max_tool_calls == 4
    assert cfg.tts_engine == "edge"
    assert cfg.tts_voice == "en-US-AriaNeural"
    assert cfg.tts_rate == 1.05
    assert cfg.web_search == "auto"
    assert cfg.online_fallback is True
    assert cfg.briefing_at == "07:30"


def test_auth_success_expiry_and_lockout():
    clock = FakeClock()
    auth = AuthManager(pin="4321", timeout_seconds=10, max_attempts=2, lockout_seconds=30, clock=clock)

    assert not auth.is_authenticated
    res_fail = auth.handle_query("authenticate 0000")
    assert res_fail.handled and not res_fail.granted

    res_lock = auth.handle_query("authenticate 9999")
    assert res_lock.handled and not res_lock.granted
    assert "locked" in res_lock.message.lower()

    # Even correct PIN is blocked during lockout
    res_during_lock = auth.handle_query("authenticate 4321")
    assert not res_during_lock.granted

    clock.advance(31)
    res_ok = auth.handle_query("authenticate 4321")
    assert res_ok.granted
    assert auth.is_authenticated

    # Expires after timeout
    clock.advance(11)
    assert not auth.is_authenticated

    # Typo compatibility
    auth.handle_query("authenticate 4321")
    assert auth.is_authenticated
    auth.handle_query("reset acess")
    assert not auth.is_authenticated


def test_system_ops_requires_auth_and_is_case_insensitive():
    auth = AuthManager(pin="1234")
    launched = []
    urls = []
    os_cmds = []
    keys = []
    locked = []

    sys_ctrl = SystemController(
        auth=auth,
        url_opener=lambda u: urls.append(u) or True,
        process_launcher=lambda cmd: launched.append(cmd),
        os_runner=lambda cmd: os_cmds.append(cmd) or 0,
        lock_fn=lambda: locked.append(True),
        key_presser=lambda k: keys.append(k),
    )

    # Blocked when unauthenticated
    blocked = sys_ctrl.execute("shutdown")
    assert blocked.handled and "denied" in blocked.message.lower()
    assert os_cmds == []

    # Open notepad works regardless of case
    res_np = sys_ctrl.execute("open Notepad")
    assert res_np.handled and launched == [["notepad.exe"]]

    res_yt = sys_ctrl.execute("open YouTube")
    assert res_yt.handled and urls == ["https://www.youtube.com"]

    res_vol = sys_ctrl.execute("increase volume")
    assert res_vol.handled and len(keys) == 5

    # Authenticated protected actions
    auth.handle_query("authenticate 1234")
    res_lock = sys_ctrl.execute("lock screen")
    assert res_lock.handled and locked == [True]

    res_sd = sys_ctrl.execute("shutdown")
    assert res_sd.handled and os_cmds == ["shutdown /s /t 5"]


def test_assistant_wake_word_time_and_quit():
    auth = AuthManager(pin="5555")
    sys_ctrl = SystemController(auth=auth)
    fixed_dt = datetime.datetime(2026, 12, 17, 14, 30)
    assistant = LunaAssistant(
        config=LunaConfig(voice_pin="5555"),
        auth=auth,
        system=sys_ctrl,
        require_wake_word=True,
        now_fn=lambda: fixed_dt,
    )

    # Ignored before wake word
    assert assistant.handle_input("what is the time").text == ""

    wake = assistant.handle_input("Hey Luna")
    assert "listening" in wake.text.lower()

    time_reply = assistant.handle_input("what is the time")
    assert "14:30" in time_reply.text
    assert time_reply.tokens_used == 0

    quit_reply = assistant.handle_input("luna quit")
    assert quit_reply.should_quit
