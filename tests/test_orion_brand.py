"""User-facing ORION name on the HUD and identity path. Protocol source stays luna."""

from pathlib import Path

from luna.brand import DISPLAY_NAME, EXPANSION, STYLED_NAME
from luna.router import LocalRouter
from main import LunaAssistant
from luna.config import LunaConfig
from luna.memory import MemoryStore


ROOT = Path(__file__).resolve().parent.parent


def test_hud_html_uses_orion_header_and_prompt():
    html = (ROOT / "renderer" / "index.html").read_text(encoding="utf-8")
    assert STYLED_NAME in html
    assert "Operational Reasoning" in html
    assert "Intelligent Operations Network" in html
    assert "Ask ORION" in html
    assert "TRANSCRIPT" in html
    assert "SYSTEM" in html
    assert "BRAIN" in html
    assert "EARS" in html
    assert "VOICE" in html
    assert "COST" in html
    assert "settings-session-cost" in html
    assert "Press Space or tap the core" in html
    assert "--acc: #b388ff" in html
    assert "#3ee6ff" not in html
    assert "#ff2a1f" not in html
    assert "orb-canvas" in html
    assert "PILOT" not in html
    assert 'id="listen"' in html
    assert "SEND" in html
    assert 'id="keys-open"' in html
    assert 'id="keys-drawer"' in html
    assert 'id="settings-integrations"' in html
    assert "Candidate connectors" in html
    assert 'id="study-open"' in html
    assert 'id="study-drawer"' in html
    assert "STUDY" in html


def test_identity_and_wake_word_accept_orion(tmp_path):
    router = LocalRouter()
    who = router.route("who are you")
    assert who.handled and DISPLAY_NAME in who.response
    assert EXPANSION in who.response

    cfg = LunaConfig(db_path=tmp_path / "luna.db", safe_files_dir=tmp_path / "notes")
    assistant = LunaAssistant(
        config=cfg,
        memory=MemoryStore(cfg.db_path),
        require_wake_word=True,
    )
    silent = assistant.handle_input("what is the time")
    assert silent.text == ""
    wake = assistant.handle_input("Hey ORION")
    assert "listening" in wake.text.lower()
    quit_reply = assistant.handle_input("orion quit")
    assert quit_reply.should_quit
