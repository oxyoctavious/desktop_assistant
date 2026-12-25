"""Phase 4 tests: VoiceIO safety, OpenAI-free offline fallback, animated face, and mode toggle."""

import tkinter as tk

from Gui import LunaGUI
from luna.brain import LunaBrain
from luna.config import LunaConfig
from luna.memory import MemoryStore
from luna.voice import ListenResult, VoiceIO
from main import LunaAssistant


class DummyVoice(VoiceIO):
    def __init__(self):
        super().__init__(enabled_tts=True)
        self.spoken = []

    def speak(self, text: str, on_done=None) -> None:
        if self.enabled_tts:
            self.spoken.append(text)
        if on_done is not None:
            on_done()

    def listen_once(self, timeout: int = 5, phrase_time_limit: int = 8) -> ListenResult:
        return ListenResult(ok=True, text="what is 6 * 7")


def test_openai_free_offline_mode_works_without_any_api_key(tmp_path):
    # Even if OPENAI_API_KEY is set, LUNA_PROVIDER=auto does not require or call OpenAI
    cfg = LunaConfig(
        openai_api_key="sk-ignored",
        llm_provider="auto",
        db_path=tmp_path / "luna.db",
        safe_files_dir=tmp_path / "notes",
    )
    mem = MemoryStore(db_path=cfg.db_path)
    brain = LunaBrain(config=cfg, memory=mem, ollama_probe=lambda _: False)
    assistant = LunaAssistant(config=cfg, memory=mem, brain=brain)

    provider, _model, _key, _url = brain.resolve_provider()
    assert provider == "none"

    joke = assistant.handle_input("tell me a joke")
    assert "dark mode" in joke.text.lower() and joke.tokens_used == 0

    fuzzy = assistant.handle_input("what is the tim")
    assert "what is the time" in fuzzy.text.lower()
    assert "no live model" in fuzzy.text.lower()
    assert "ollama" in fuzzy.text.lower()


def test_gui_animated_face_output_and_mode_toggle(tmp_path):
    try:
        root = tk.Tk()
    except tk.TclError:
        return

    root.withdraw()
    try:
        cfg = LunaConfig(db_path=tmp_path / "luna.db", safe_files_dir=tmp_path / "notes")
        mem = MemoryStore(db_path=cfg.db_path)
        brain = LunaBrain(config=cfg, memory=mem, ollama_probe=lambda _: False)
        assistant = LunaAssistant(config=cfg, memory=mem, brain=brain)
        voice = DummyVoice()

        gui = LunaGUI(root=root, assistant=assistant, voice=voice, face_only=False)
        assert gui.text_frame.winfo_manager() == "pack"

        # Toggle to Face-Only hides text frame
        gui.toggle_mode()
        assert gui.face_only is True
        assert gui.text_frame.winfo_manager() == ""
        assert "Text Mode" in gui.toggle_mode_btn.cget("text")

        # Toggle back to Text Mode shows text frame
        gui.toggle_mode()
        assert gui.face_only is False
        assert gui.text_frame.winfo_manager() == "pack"

        # Query updates output label beneath face and animates speaking state
        reply = gui.submit_query("10 + 15")
        assert reply.text == "The answer is 25."
        assert gui.output_var.get() == "The answer is 25."
        assert gui.face.state == "speaking"
        assert "The answer is 25." in voice.spoken

        # Voice callback updates output label beneath face
        gui._finish_voice(True, "what is 6 * 7", "")
        assert gui.output_var.get() == "The answer is 42."
        assert "Tokens: 0" in gui.status_var.get()
    finally:
        root.destroy()
