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


def test_recall_falls_back_to_recent_facts_for_personal_queries(tmp_path):
    mem = MemoryStore(tmp_path / "personal-recall.db")
    mem.save_fact("I prefer pytest for tests")
    assert mem.recall_facts("what database does the project use") == []
    recalled = mem.recall_facts("which test runner should I use")
    assert recalled == ["I prefer pytest for tests"]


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


def test_memory_contexts_are_separate_and_persist(tmp_path):
    db = tmp_path / "scoped-memory.db"
    mem = MemoryStore(db)
    mem.save_fact("I prefer concise explanations", context="personal")
    mem.save_fact("The project uses PostgreSQL", context="professional")
    mem.save_fact("I use Windows", context="general")

    assert mem.set_context("personal")
    assert mem.current_context == "personal"
    assert set(mem.list_facts()) == {"I use Windows", "I prefer concise explanations"}
    assert mem.recall_facts("what database does the project use") == []

    assert mem.set_context("work")
    assert mem.current_context == "professional"
    assert set(mem.list_facts()) == {"The project uses PostgreSQL", "I use Windows"}
    assert mem.recall_facts("what database does the project use") == [
        "The project uses PostgreSQL"
    ]

    mem.add_turn("work question", "work answer")
    mem.set_context("personal")
    mem.add_turn("personal question", "personal answer")
    assert [m["content"] for m in mem.get_recent_messages()] == [
        "personal question", "personal answer"
    ]
    assert MemoryStore(db).current_context == "personal"


def test_memory_migrates_existing_facts_without_loss(tmp_path):
    import sqlite3

    db = tmp_path / "legacy.db"
    with sqlite3.connect(db) as conn:
        conn.execute(
            "CREATE TABLE messages (id INTEGER PRIMARY KEY AUTOINCREMENT, role TEXT NOT NULL, content TEXT NOT NULL, created_at REAL NOT NULL)"
        )
        conn.execute(
            "INSERT INTO messages (role, content, created_at) VALUES ('user', 'old question', 1.0)"
        )
        conn.execute(
            "CREATE TABLE response_cache (query_hash TEXT PRIMARY KEY, normalized_query TEXT NOT NULL, response_text TEXT NOT NULL, created_at REAL NOT NULL)"
        )
        old_hash = MemoryStore._hash_query("old question")
        conn.execute(
            "INSERT INTO response_cache VALUES (?, ?, ?, ?)",
            (old_hash, "old question", "old answer", 1.0),
        )
        conn.execute(
            "CREATE TABLE facts (id INTEGER PRIMARY KEY AUTOINCREMENT, fact_text TEXT NOT NULL UNIQUE, keywords TEXT NOT NULL, updated_at REAL NOT NULL)"
        )
        conn.execute(
            "INSERT INTO facts (fact_text, keywords, updated_at) VALUES (?, ?, ?)",
            ("Existing user preference", "existing user", 1.0),
        )

    mem = MemoryStore(db)
    assert mem.list_facts() == ["Existing user preference"]
    assert mem.current_context == "general"
    assert mem.get_cached_response("old question") == "old answer"
    assert mem.get_recent_messages() == [{"role": "user", "content": "old question"}]
    mem.save_fact("Existing user preference", context="professional")
    assert mem.set_context("professional")
    assert set(mem.list_facts()) == {"Existing user preference"}
    with mem._connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM facts").fetchone()[0] == 2


def test_memory_cache_is_scoped_to_active_context(tmp_path):
    mem = MemoryStore(tmp_path / "scoped-cache.db")
    mem.set_context("personal")
    mem.cache_response("What is my current project?", "Personal project answer")
    mem.set_context("professional")

    assert mem.get_cached_response("What is my current project?") is None
    mem.cache_response("What is my current project?", "Work project answer")
    assert mem.get_cached_response("What is my current project?") == "Work project answer"
    mem.set_context("personal")
    assert mem.get_cached_response("What is my current project?") == "Personal project answer"


def test_assistant_context_commands_scope_saved_memory(tmp_path):
    cfg = LunaConfig(db_path=tmp_path / "assistant-context.db", safe_files_dir=tmp_path / "notes")
    mem = MemoryStore(cfg.db_path)
    assistant = LunaAssistant(config=cfg, memory=mem)

    assert "professional" in assistant.handle_input("context work").text
    assistant.handle_input("remember that the delivery date is Friday")
    assert "personal" in assistant.handle_input("context personal").text
    assistant.handle_input("remember that I prefer short explanations")

    work_facts = mem.list_facts("professional")
    personal_facts = mem.list_facts("personal")
    assert work_facts == ["the delivery date is Friday"]
    assert personal_facts == ["I prefer short explanations"]


def test_memory_search_edit_and_delete_commands(tmp_path):
    cfg = LunaConfig(db_path=tmp_path / "memory-controls.db", safe_files_dir=tmp_path / "notes")
    mem = MemoryStore(cfg.db_path)
    assistant = LunaAssistant(config=cfg, memory=mem)
    assistant.handle_input("context personal")
    assistant.handle_input("remember that my preferred editor is VS Code")
    personal_id = mem.list_memory_records()[0].id
    assistant.handle_input("context professional")
    assistant.handle_input("remember that the release target is Friday")
    professional_id = mem.list_memory_records()[0].id

    assistant.handle_input("context personal")
    listed = assistant.handle_input("list saved memories")
    assert f"#{personal_id} [personal; source: explicit_user]" in listed.text
    assert f"#{professional_id}" not in listed.text

    found = assistant.handle_input("search memory for editor")
    assert f"#{personal_id}" in found.text and "VS Code" in found.text
    edited = assistant.handle_input(f"edit memory #{personal_id}: my preferred editor is VS Code Insiders")
    assert "Updated memory" in edited.text
    assert "VS Code Insiders" in assistant.handle_input("list saved memories").text

    denied_scope = assistant.handle_input(f"delete memory #{professional_id}")
    assert "not found in this context" in denied_scope.text
    deleted = assistant.handle_input(f"forget memory #{personal_id}")
    assert "Deleted memory" in deleted.text
    assert mem.list_memory_records() == []
