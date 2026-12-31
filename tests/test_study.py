"""Local study topics, quizzes, flashcards, and resume-after-restart."""

from luna.brain import LunaBrain
from luna.config import LunaConfig
from luna.memory import MemoryStore
from luna.study import parse_study_json
from main import LunaAssistant


def _offline_assistant(tmp_path, notes_text="SQLite stores bounded history and caches replies."):
    notes = tmp_path / "notes"
    notes.mkdir()
    (notes / "sqlite.md").write_text(notes_text, encoding="utf-8")
    cfg = LunaConfig(db_path=tmp_path / "luna.db", safe_files_dir=notes)
    memory = MemoryStore(cfg.db_path)
    brain = LunaBrain(cfg, memory, ollama_probe=lambda _: False)
    return LunaAssistant(config=cfg, memory=memory, brain=brain)


def test_parse_study_json_strips_fences_and_html():
    parsed = parse_study_json(
        """```json
        {"explanation": "<b>Safe</b> notes", "followups": ["Why?"],
         "quiz": [{"prompt": "What?", "answer": "Safe notes", "options": ["Safe notes"]}],
         "flashcards": [{"front": "SQL", "back": "database"}]}
        ```"""
    )
    assert parsed is not None
    assert "<" not in parsed["explanation"]
    assert parsed["quiz"][0]["answer"] == "Safe notes"
    assert parsed["flashcards"][0]["front"] == "SQL"


def test_study_offline_saves_and_resumes(tmp_path):
    assistant = _offline_assistant(tmp_path)
    started = assistant.handle_input("study SQLite caching")
    assert "Studying" in started.text
    assert "SQLite" in started.text
    assert "No live model" in started.text
    assert started.tokens_used == 0

    listed = assistant.handle_input("study topics")
    assert "SQLite caching" in listed.text or "sqlite" in listed.text.lower()

    questions = assistant.handle_input("study questions")
    assert "What is" in questions.text or "Follow-ups" in questions.text

    quiz = assistant.handle_input("quiz me")
    assert "Quiz:" in quiz.text
    assert "study answer" in quiz.text.lower()

    progress = assistant.handle_input("study progress")
    assert "quiz" in progress.text.lower()

    mem = MemoryStore(assistant.config.db_path)
    restarted = LunaAssistant(
        config=assistant.config,
        memory=mem,
        brain=LunaBrain(assistant.config, mem, ollama_probe=lambda _: False),
    )
    resumed = restarted.handle_input("resume study")
    assert "Resumed" in resumed.text
    topics = restarted.handle_input("study topics")
    assert "SQLite" in topics.text or "caching" in topics.text.lower()


def test_quiz_and_flashcards_progress_stay_local(tmp_path):
    assistant = _offline_assistant(tmp_path)
    assistant.handle_input("study SQLite caching")
    quiz = assistant.handle_input("quiz me")
    assert "Quiz:" in quiz.text
    answered = assistant.handle_input("study answer SQLite stores bounded history and caches replies.")
    assert "Correct" in answered.text or "Not quite" in answered.text or "Next:" in answered.text

    cards = assistant.handle_input("flashcards")
    assert "Card:" in cards.text
    flipped = assistant.handle_input("study flip")
    assert "Back:" in flipped.text
    nxt = assistant.handle_input("study next")
    assert "Card:" in nxt.text or "Quiz:" in nxt.text

    snap = assistant.study.snapshot()
    assert snap["progress"]["cards_done"] >= 1
    assert snap["needs_provider"] is True
    assert "live model" in snap["provider_message"].lower() or "Ollama" in snap["provider_message"]


def test_study_does_not_break_notes_or_local_commands(tmp_path):
    assistant = _offline_assistant(tmp_path)
    note = assistant.handle_input("save note study: Review dataclasses")
    assert "Saved note 'study'" in note.text
    assert "Review dataclasses" in assistant.handle_input("read note study").text
    assert assistant.handle_input("study topics").text
    time_reply = assistant.handle_input("what is the time")
    assert time_reply.tokens_used == 0
    assert time_reply.text
