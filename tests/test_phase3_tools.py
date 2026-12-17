"""Phase 3 tests: zero-token tasks/notes, safe file boundaries, and on-demand tool calling."""

import json
from types import SimpleNamespace

from luna.auth import AuthManager
from luna.brain import LunaBrain
from luna.config import LunaConfig
from luna.memory import MemoryStore
from luna.system_ops import SystemController
from luna.tools import ToolRegistry
from main import LunaAssistant


def test_direct_tasks_notes_and_web_use_zero_tokens(tmp_path):
    cfg = LunaConfig(db_path=tmp_path / "luna.db", safe_files_dir=tmp_path / "notes")
    auth = AuthManager(pin="1234")
    sys_ctrl = SystemController(auth=auth)
    mem = MemoryStore(db_path=cfg.db_path)
    tools = ToolRegistry(
        db_path=cfg.db_path,
        safe_files_dir=cfg.safe_files_dir,
        auth=auth,
        system=sys_ctrl,
        web_fetcher=lambda q: f"Summary for {q}",
    )
    assistant = LunaAssistant(config=cfg, auth=auth, system=sys_ctrl, memory=mem, tools=tools)

    r1 = assistant.handle_input("add task Buy groceries")
    assert "Added task #1: Buy groceries" == r1.text and r1.tokens_used == 0

    r2 = assistant.handle_input("list tasks")
    assert "Buy groceries" in r2.text and r2.tokens_used == 0

    r3 = assistant.handle_input("complete task 1")
    assert "Completed task #1" in r3.text

    assert "no pending tasks" in assistant.handle_input("list tasks").text.lower()

    r_note = assistant.handle_input("save note study: Review Python dataclasses")
    assert "Saved note 'study'" in r_note.text
    assert "Review Python dataclasses" in assistant.handle_input("read note study").text

    r_web = assistant.handle_input("search web for Python 3.12")
    assert r_web.text == "Summary for Python 3.12" and r_web.tokens_used == 0


def test_safe_file_blocks_path_traversal(tmp_path):
    safe_dir = tmp_path / "safe"
    safe_dir.mkdir()
    (safe_dir / "plan.txt").write_text("Step 1: Build Luna", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("TOP SECRET", encoding="utf-8")

    auth = AuthManager(pin="1234")
    tools = ToolRegistry(
        db_path=tmp_path / "luna.db",
        safe_files_dir=safe_dir,
        auth=auth,
        system=SystemController(auth=auth),
    )

    assert "Step 1: Build Luna" in tools.read_safe_file("plan.txt")
    assert "Access denied" in tools.read_safe_file("../secret.txt")


def test_on_demand_schemas_and_llm_tool_dispatch(tmp_path):
    calls = []

    class FakeCompletions:
        def create(self, **kwargs):
            calls.append(kwargs)
            if "tools" in kwargs:
                return SimpleNamespace(
                    choices=[
                        SimpleNamespace(
                            message=SimpleNamespace(
                                content="",
                                tool_calls=[
                                    SimpleNamespace(
                                        id="call_1",
                                        function=SimpleNamespace(
                                            name="read_safe_file",
                                            arguments=json.dumps({"filename": "info.txt"}),
                                        ),
                                    )
                                ],
                            )
                        )
                    ],
                    usage=SimpleNamespace(prompt_tokens=40, completion_tokens=15),
                )
            return SimpleNamespace(
                choices=[
                    SimpleNamespace(
                        message=SimpleNamespace(content="The file says hello world.", tool_calls=None)
                    )
                ],
                usage=SimpleNamespace(prompt_tokens=30, completion_tokens=10),
            )

    class FakeClient:
        def __init__(self):
            self.chat = SimpleNamespace(completions=FakeCompletions())

    safe_dir = tmp_path / "safe"
    safe_dir.mkdir()
    (safe_dir / "info.txt").write_text("hello world", encoding="utf-8")

    cfg = LunaConfig(
        openai_api_key="sk-test",
        llm_provider="openai",
        db_path=tmp_path / "luna.db",
        safe_files_dir=safe_dir,
    )
    mem = MemoryStore(db_path=cfg.db_path)
    brain = LunaBrain(
        config=cfg,
        memory=mem,
        client_factory=lambda *_: FakeClient(),
        ollama_probe=lambda _: False,
    )
    auth = AuthManager(pin="1234")
    sys_ctrl = SystemController(auth=auth)
    tools = ToolRegistry(db_path=cfg.db_path, safe_files_dir=safe_dir, auth=auth, system=sys_ctrl)
    assistant = LunaAssistant(config=cfg, auth=auth, system=sys_ctrl, memory=mem, brain=brain, tools=tools)

    # Casual chat sends NO tool schemas
    assert tools.select_schemas("tell me a joke") == []

    # File request injects only file tool schema, runs tool, and synthesizes answer
    res = assistant.handle_input("summarize the file info.txt")
    assert "hello world" in res.text.lower()
    assert res.tokens_used == 95
    assert "tools" in calls[0]
