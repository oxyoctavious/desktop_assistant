"""Tests for long-term fact memory, local knowledge search, unit conversions, and compound commands."""

import datetime
import json
from types import SimpleNamespace

from luna.auth import AuthManager
from luna.brain import LunaBrain
from luna.config import LunaConfig
from luna.knowledge import LocalKnowledgeBase
from luna.memory import MemoryStore
from luna.router import convert_units
from luna.system_ops import SystemController
from luna.tools import ToolRegistry
from main import LunaAssistant


def test_long_term_fact_memory_offline_and_llm_injection(tmp_path):
    calls = []

    class FakeClient:
        def __init__(self):
            self.chat = SimpleNamespace(
                completions=SimpleNamespace(
                    create=lambda **kw: (
                        calls.append(kw),
                        SimpleNamespace(
                            choices=[
                                SimpleNamespace(
                                    message=SimpleNamespace(content="Use pytest.", tool_calls=None)
                                )
                            ],
                            usage=SimpleNamespace(prompt_tokens=20, completion_tokens=5),
                        ),
                    )[1]
                )
            )

    cfg = LunaConfig(db_path=tmp_path / "luna.db", safe_files_dir=tmp_path / "notes")
    mem = MemoryStore(cfg.db_path)
    offline_brain = LunaBrain(cfg, mem, ollama_probe=lambda _: False)
    assistant = LunaAssistant(config=cfg, memory=mem, brain=offline_brain)

    r_save = assistant.handle_input("remember that my favorite framework is FastAPI")
    assert "Remembered:" in r_save.text and r_save.tokens_used == 0

    r_list = assistant.handle_input("what do you remember")
    assert "FastAPI" in r_list.text

    # Offline smart recall finds the saved fact automatically in 0 tokens
    r_recall = assistant.handle_input("what is my favorite framework?")
    assert "FastAPI" in r_recall.text and r_recall.tokens_used == 0

    # With an active LLM, only relevant facts are injected into system prompt
    hf_cfg = LunaConfig(
        hf_token="hf_test",
        llm_provider="huggingface",
        db_path=cfg.db_path,
        safe_files_dir=cfg.safe_files_dir,
    )
    hf_brain = LunaBrain(hf_cfg, mem, client_factory=lambda *_: FakeClient(), ollama_probe=lambda _: False)
    hf_brain.ask("How should I structure my FastAPI project?")
    assert "Known user facts:" in calls[0]["messages"][0]["content"]
    assert "FastAPI" in calls[0]["messages"][0]["content"]

    r_forget = assistant.handle_input("forget FastAPI")
    assert "Forgot 1" in r_forget.text


def test_local_knowledge_search_and_offline_answering(tmp_path):
    notes_dir = tmp_path / "notes"
    notes_dir.mkdir()
    (notes_dir / "architecture.md").write_text(
        "Luna uses SQLite for bounded history and response caching.\n\n"
        "Deployment target is Windows 11 with Ollama local models.",
        encoding="utf-8",
    )

    cfg = LunaConfig(db_path=tmp_path / "luna.db", safe_files_dir=notes_dir)
    mem = MemoryStore(cfg.db_path)
    brain = LunaBrain(cfg, mem, ollama_probe=lambda _: False)
    kb = LocalKnowledgeBase(root_dir=notes_dir)
    assistant = LunaAssistant(config=cfg, memory=mem, brain=brain, knowledge=kb)

    r_kb = assistant.handle_input("search my notes for SQLite caching")
    assert "architecture.md" in r_kb.text and "SQLite" in r_kb.text and r_kb.tokens_used == 0

    # Even general offline questions check local knowledge before generic fallback
    r_general = assistant.handle_input("What is the deployment target?")
    assert "Windows 11" in r_general.text and r_general.tokens_used == 0


def test_unit_conversions_and_compound_local_commands(tmp_path):
    assert convert_units("10 km to miles") == "10 km = 6.214 mi"
    assert convert_units("100 c to f") == "100 c = 212 f"
    assert convert_units("2 gb to mb") == "2 gb = 2048 mb"

    cfg = LunaConfig(db_path=tmp_path / "luna.db", safe_files_dir=tmp_path / "notes")
    fixed_dt = datetime.datetime(2026, 12, 17, 15, 45)
    assistant = LunaAssistant(config=cfg, memory=MemoryStore(cfg.db_path), now_fn=lambda: fixed_dt)

    r_conv = assistant.handle_input("25 c to f")
    assert "77 f" in r_conv.text and r_conv.tokens_used == 0

    r_comp = assistant.handle_input("what is the time and list tasks")
    assert "15:45" in r_comp.text and "no pending tasks" in r_comp.text.lower()
    assert r_comp.tokens_used == 0


def test_multi_step_llm_tool_chaining(tmp_path):
    class FakeClient:
        def __init__(self):
            self.chat = SimpleNamespace(
                completions=SimpleNamespace(
                    create=lambda **kw: SimpleNamespace(
                        choices=[
                            SimpleNamespace(
                                message=SimpleNamespace(
                                    content="",
                                    tool_calls=[
                                        SimpleNamespace(
                                            id="t1",
                                            function=SimpleNamespace(
                                                name="add_task",
                                                arguments=json.dumps({"title": "Review PR"}),
                                            ),
                                        ),
                                        SimpleNamespace(
                                            id="t2",
                                            function=SimpleNamespace(
                                                name="list_tasks",
                                                arguments="{}",
                                            ),
                                        ),
                                    ],
                                )
                            )
                        ],
                        usage=SimpleNamespace(prompt_tokens=20, completion_tokens=15),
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
    auth = AuthManager(pin="1234")
    tools = ToolRegistry(cfg.db_path, cfg.safe_files_dir, auth=auth, system=SystemController(auth))
    assistant = LunaAssistant(config=cfg, auth=auth, memory=mem, brain=brain, tools=tools)

    res = assistant.handle_input("please add a task to review PR and list my tasks")
    assert "Added task #1: Review PR" in res.text
    assert "Review PR" in res.text
    assert res.tokens_used == 35
