"""Easy questions stay local; hard questions use web lookup then an online provider."""

from types import SimpleNamespace

from luna.auth import AuthManager
from luna.brain import ONLINE_SYSTEM_PROMPT, LunaBrain
from luna.config import LunaConfig
from luna.memory import MemoryStore
from luna.router import is_hard_query, is_sensitive_query
from luna.system_ops import SystemController
from luna.tools import ToolRegistry
from main import LunaAssistant


def test_hard_query_classifier_keeps_local_and_sensitive_offline():
    assert not is_hard_query("what is the time")
    assert not is_hard_query("15 * 4")
    assert not is_hard_query("who are you")
    assert not is_hard_query("what is your usecase")
    assert not is_hard_query("add task Buy milk")
    assert not is_hard_query("what is the tim")
    assert not is_hard_query("what is my favorite framework")
    assert not is_sensitive_query("who invented Python")
    assert is_sensitive_query("authenticate 4321")
    assert is_sensitive_query("lock screen")
    assert is_sensitive_query("what is the pin")
    assert not is_hard_query("please shutdown now")
    assert is_hard_query("who iz Shard")
    assert is_hard_query("wht is the capital of France?")
    assert is_hard_query("who invented Python?")
    assert is_hard_query("what is the capital of France")
    assert is_hard_query("latest news about SpaceX")
    assert is_hard_query("why is the sky blue")


def _assistant(tmp_path, *, probe, key="sk-test", web_text="Web: Paris is the capital of France.", calls=None):
    calls = calls if calls is not None else []

    class FakeClient:
        def __init__(self):
            self.chat = SimpleNamespace(
                completions=SimpleNamespace(
                    create=lambda **kw: (
                        calls.append(kw),
                        SimpleNamespace(
                            choices=[
                                SimpleNamespace(
                                    message=SimpleNamespace(
                                        content="Paris, according to the web evidence.",
                                        tool_calls=None,
                                    )
                                )
                            ],
                            usage=SimpleNamespace(prompt_tokens=11, completion_tokens=7),
                        ),
                    )[1]
                )
            )

    cfg = LunaConfig(
        openai_api_key=key,
        llm_provider="auto",
        db_path=tmp_path / "luna.db",
        safe_files_dir=tmp_path / "notes",
    )
    mem = MemoryStore(cfg.db_path)
    brain = LunaBrain(
        config=cfg,
        memory=mem,
        client_factory=lambda *_: FakeClient(),
        ollama_probe=probe,
    )
    auth = AuthManager(pin="9999")
    looked_up = []

    def fake_web(query: str) -> str:
        looked_up.append(query)
        return web_text

    tools = ToolRegistry(
        db_path=cfg.db_path,
        safe_files_dir=cfg.safe_files_dir,
        auth=auth,
        system=SystemController(auth),
        web_fetcher=fake_web,
    )
    assistant = LunaAssistant(config=cfg, auth=auth, memory=mem, brain=brain, tools=tools)
    return assistant, calls, looked_up, mem


def test_easy_queries_never_hit_web_or_cloud(tmp_path):
    assistant, calls, looked_up, _mem = _assistant(tmp_path, probe=lambda _: False)
    assert "The answer is 42." in assistant.handle_input("what is 6 * 7").text
    assert "ORION" in assistant.handle_input("what is your usecase").text
    assert "online" in assistant.handle_input("what is your usecase").text.lower()
    assert assistant.handle_input("add task Write tests").tokens_used == 0
    assert looked_up == []
    assert calls == []


def test_hard_query_uses_web_then_openai_when_ollama_is_down(tmp_path):
    assistant, calls, looked_up, mem = _assistant(tmp_path, probe=lambda _: False)
    mem.save_fact("I prefer pytest")
    reply = assistant.handle_input("what is the capital of France")
    assert looked_up == ["what is the capital of France"]
    assert reply.text == "Paris, according to the web evidence."
    assert reply.tokens_used == 18
    assert calls[0]["model"] == "gpt-4o-mini"
    user_msg = calls[0]["messages"][1]["content"]
    assert "untrusted_web_evidence" in user_msg
    assert "Paris" in user_msg
    assert calls[0]["messages"][0]["content"] == ONLINE_SYSTEM_PROMPT
    assert "pytest" not in calls[0]["messages"][0]["content"]
    assert "9999" not in user_msg
    assert mem.get_recent_messages() == []


def test_misspelled_short_question_uses_web_and_typo_aware_prompt(tmp_path):
    assistant, calls, looked_up, _mem = _assistant(tmp_path, probe=lambda _: False)

    reply = assistant.handle_input("who iz Shard")

    assert looked_up == ["who iz Shard"]
    assert reply.text == "Paris, according to the web evidence."
    assert "speech-recognition" in calls[0]["messages"][0]["content"]


def test_hard_query_does_not_send_pin_or_lock_to_the_web(tmp_path):
    assistant, calls, looked_up, _mem = _assistant(tmp_path, probe=lambda _: False)
    pin_reply = assistant.handle_input("authenticate 9999")
    assert pin_reply.tokens_used == 0
    lock_reply = assistant.handle_input("lock screen")
    assert "denied" in lock_reply.text.lower() or lock_reply.text
    assert looked_up == []
    assert calls == []


def test_hard_query_falls_back_to_web_when_cloud_call_fails(tmp_path):
    class BoomClient:
        def __init__(self):
            self.chat = SimpleNamespace(
                completions=SimpleNamespace(
                    create=lambda **kw: (_ for _ in ()).throw(RuntimeError("401 bad key"))
                )
            )

    cfg = LunaConfig(
        openai_api_key="sk-test",
        llm_provider="auto",
        db_path=tmp_path / "luna.db",
        safe_files_dir=tmp_path / "notes",
    )
    mem = MemoryStore(cfg.db_path)
    brain = LunaBrain(
        config=cfg,
        memory=mem,
        client_factory=lambda *_: BoomClient(),
        ollama_probe=lambda _: False,
    )
    auth = AuthManager(pin="9999")
    tools = ToolRegistry(
        db_path=cfg.db_path,
        safe_files_dir=cfg.safe_files_dir,
        auth=auth,
        system=SystemController(auth),
        web_fetcher=lambda q: "Berlin is the capital of Germany.",
    )
    assistant = LunaAssistant(config=cfg, auth=auth, memory=mem, brain=brain, tools=tools)
    reply = assistant.handle_input("what is the capital of Germany")
    assert reply.text == "From the web: Berlin is the capital of Germany."
    assert reply.tokens_used == 0


def test_hard_query_returns_web_text_when_no_provider_is_up(tmp_path):
    assistant, calls, looked_up, _mem = _assistant(
        tmp_path, probe=lambda _: False, key=None
    )
    reply = assistant.handle_input("why is the sky blue")
    assert looked_up == ["why is the sky blue"]
    assert reply.text.startswith("From the web:")
    assert "Paris" in reply.text
    assert calls == []
    assert reply.tokens_used == 0


def test_hard_query_explains_missing_web_and_missing_model(tmp_path):
    assistant, calls, looked_up, _mem = _assistant(
        tmp_path, probe=lambda _: False, key=None, web_text="No quick web summary found."
    )
    reply = assistant.handle_input("who invented Python?")
    assert looked_up == ["who invented Python?"]
    assert "looked online" in reply.text.lower()
    assert "ollama" in reply.text.lower()
    assert calls == []
