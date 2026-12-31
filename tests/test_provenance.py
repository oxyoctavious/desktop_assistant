"""Source badges for files, notes, web, provider, cache, and remembered facts."""

from pathlib import Path
from types import SimpleNamespace

from luna.auth import AuthManager
from luna.brain import BrainReply, LunaBrain
from luna.config import LunaConfig
from luna.hud_runtime import HudRuntime
from luna.knowledge import LocalKnowledgeBase
from luna.memory import MemoryStore
from luna.orchestrator import AIOrchestrator
from luna.provenance import (
    make_source,
    merge_sources,
    sanitize_label,
    sanitize_source_list,
)
from luna.system_ops import SystemController
from luna.tools import ToolRegistry, ToolResult
from luna.voice import VoiceIO
from main import LunaAssistant


ROOT = Path(__file__).resolve().parent.parent


def _kinds(payload) -> list[str]:
    return [item["kind"] for item in payload]


def test_sanitize_strips_executable_and_unknown_kinds():
    dirty = make_source(
        "web",
        "<script>alert(1)</script> javascript:alert(1) DuckDuckGo",
        "data:text/html,hi",
    )
    assert "<" not in dirty["title"]
    assert ">" not in dirty["title"]
    assert "javascript" not in dirty["title"].lower()
    assert "data:" not in dirty["origin"]
    assert dirty["kind"] == "web"
    assert dirty["label"] == "WEB"

    file_badge = make_source("local_file", r"..\secret<script>.txt")
    assert file_badge["title"] == "secret.txt"
    assert ".." not in file_badge["title"]

    cleaned = sanitize_source_list(
        [
            {"kind": "web", "title": "<img src=x onerror=alert(1)>"},
            {"kind": "exploit", "title": "nope"},
            "not-a-mapping",
        ]
    )
    assert len(cleaned) == 1
    assert cleaned[0]["kind"] == "web"
    assert "<" not in cleaned[0]["title"]
    assert "onerror" not in cleaned[0]["title"]
    assert "alert" not in cleaned[0]["title"]
    assert sanitize_label("<b>NOTES</b>") == "NOTES"


def test_memory_knowledge_web_and_file_badges(tmp_path):
    notes_dir = tmp_path / "notes"
    notes_dir.mkdir()
    (notes_dir / "architecture.md").write_text(
        "Luna uses SQLite for bounded history and response caching.",
        encoding="utf-8",
    )
    cfg = LunaConfig(db_path=tmp_path / "luna.db", safe_files_dir=notes_dir)
    mem = MemoryStore(cfg.db_path)
    brain = LunaBrain(cfg, mem, ollama_probe=lambda _: False)
    kb = LocalKnowledgeBase(root_dir=notes_dir)
    auth = AuthManager(pin="1234")
    tools = ToolRegistry(
        db_path=cfg.db_path,
        safe_files_dir=notes_dir,
        auth=auth,
        system=SystemController(auth=auth),
        web_fetcher=lambda q: f"Summary for {q}",
    )
    assistant = LunaAssistant(
        config=cfg,
        memory=mem,
        brain=brain,
        knowledge=kb,
        tools=tools,
        auth=auth,
    )

    assistant.handle_input("remember that my favorite framework is FastAPI")
    recalled = assistant.handle_input("what is my favorite framework?")
    assert "FastAPI" in recalled.text
    assert _kinds(recalled.sources) == ["memory"]
    listed = assistant.handle_input("what do you remember")
    assert _kinds(listed.sources) == ["memory"]

    notes = assistant.handle_input("search my notes for SQLite caching")
    assert "architecture.md" in notes.text
    assert _kinds(notes.sources) == ["knowledge"]
    assert notes.sources[0]["title"] == "architecture.md"

    web = assistant.handle_input("search web for Python 3.12")
    assert web.text == "Summary for Python 3.12"
    assert _kinds(web.sources) == ["web"]
    assert web.sources[0]["title"] == "DuckDuckGo"

    file_result = tools.execute_tool_call("read_safe_file", {"filename": "architecture.md"})
    assert file_result.handled
    assert "SQLite" in file_result.text
    assert _kinds(file_result.sources) == ["local_file"]
    assert file_result.sources[0]["title"] == "architecture.md"


def test_cached_and_provider_sources_on_brain_and_assistant(tmp_path):
    calls = []

    class FakeCompletions:
        def create(self, **kwargs):
            calls.append(kwargs)
            return SimpleNamespace(
                choices=[
                    SimpleNamespace(
                        message=SimpleNamespace(content="Gravity bends spacetime.", tool_calls=None)
                    )
                ],
                usage=SimpleNamespace(prompt_tokens=20, completion_tokens=15),
            )

    class FakeClient:
        def __init__(self):
            self.chat = SimpleNamespace(completions=FakeCompletions())

    cfg = LunaConfig(
        openai_api_key="sk-test",
        llm_provider="openai",
        db_path=tmp_path / "luna.db",
        safe_files_dir=tmp_path / "notes",
        web_search="off",
    )
    mem = MemoryStore(cfg.db_path)
    brain = LunaBrain(
        config=cfg,
        memory=mem,
        client_factory=lambda *_: FakeClient(),
        ollama_probe=lambda _: False,
    )
    first = brain.ask("Explain gravity")
    assert not first.cached
    assert _kinds(first.sources) == ["provider"]
    assert "openai" in first.sources[0]["title"]

    second = brain.ask("explain   gravity")
    assert second.cached
    assert _kinds(second.sources) == ["cache"]

    assistant = LunaAssistant(config=cfg, memory=mem, brain=brain)
    reply = assistant.handle_input("Explain gravity")
    assert reply.cached
    assert _kinds(reply.sources) == ["cache"]


def test_orchestrator_merges_file_and_provider_sources():
    class FakeBrain:
        def ask(self, query, **kwargs):
            if "untrusted_tool_output" in query:
                return BrainReply(
                    text="Summary of the file.",
                    tokens_used=4,
                    provider="openai",
                    model="gpt-4o-mini",
                    sources=(make_source("provider", "openai/gpt-4o-mini"),),
                )
            return BrainReply(
                text="",
                tokens_used=10,
                provider="openai",
                tool_calls=({"name": "read_safe_file", "arguments": {"filename": "plan.txt"}},),
            )

    class FakeTools:
        def execute_tool_call(self, name, arguments):
            return ToolResult(
                True,
                "Step 1: Build Luna",
                needs_synthesis=True,
                sources=(make_source("local_file", "plan.txt"),),
            )

    result = AIOrchestrator(FakeBrain(), FakeTools()).respond("read the plan")
    assert result.text == "Summary of the file."
    assert _kinds(result.sources) == ["local_file", "provider"]
    assert result.sources[0]["title"] == "plan.txt"


def test_hud_publishes_sanitized_source_payload(tmp_path):
    cfg = LunaConfig(db_path=tmp_path / "luna.db", safe_files_dir=tmp_path / "notes")
    mem = MemoryStore(cfg.db_path)
    mem.save_fact("my favorite framework is FastAPI")
    assistant = LunaAssistant(
        config=cfg,
        memory=mem,
        brain=LunaBrain(cfg, mem, ollama_probe=lambda _: False),
    )
    runtime = HudRuntime(
        host="127.0.0.1",
        port=18765,
        config=cfg,
        assistant=assistant,
        voice=VoiceIO(enabled_tts=False),
    )
    runtime.process_query("what is my favorite framework?", wait=True)
    response = next(event for event in runtime.events() if event.get("type") == "response")
    assert "FastAPI" in response["text"]
    assert _kinds(response["sources"]) == ["memory"]
    payload = str(response["sources"])
    assert "<script" not in payload
    assert "javascript:" not in payload

    runtime._publish_response(
        SimpleNamespace(
            text="unsafe",
            sources=[{"kind": "web", "title": "<script>alert(1)</script>", "label": "WEB"}],
        )
    )
    published = [event for event in runtime.events() if event.get("type") == "response"][-1]
    assert published["sources"][0]["kind"] == "web"
    assert "<" not in published["sources"][0]["title"]


def test_renderer_uses_text_content_for_source_badges():
    js = (ROOT / "renderer" / "src" / "main.js").read_text(encoding="utf-8")
    css = (ROOT / "renderer" / "src" / "ultron-hud.css").read_text(encoding="utf-8")
    fn = js.split("function appendTranscript")[1].split("function pushFeed")[0]
    assert "appendSourceBadges" in fn
    assert "textContent" in fn
    assert "innerHTML" not in fn
    assert "jv-badge" in css
    assert merge_sources(
        [make_source("web", "DuckDuckGo")],
        [make_source("web", "DuckDuckGo")],
    ) == (make_source("web", "DuckDuckGo"),)
