"""Phase 4 tests: VoiceIO safety and Tkinter GUI smoke tests."""

import tkinter as tk

from Gui import LunaGUI
from luna.config import LunaConfig
from luna.memory import MemoryStore
from luna.voice import ListenResult, VoiceIO
from main import LunaAssistant


class DummyVoice(VoiceIO):
    def __init__(self):
        super().__init__(enabled_tts=True)
        self.spoken = []

    def speak(self, text: str) -> None:
        if self.enabled_tts:
            self.spoken.append(text)

    def listen_once(self, timeout: int = 5, phrase_time_limit: int = 8) -> ListenResult:
        return ListenResult(ok=True, text="what is 6 * 7")


def test_gui_text_and_voice_flow(tmp_path):
    try:
        root = tk.Tk()
    except tk.TclError:
        # Headless display environments without Tk display
        return

    root.withdraw()
    try:
        cfg = LunaConfig(db_path=tmp_path / "luna.db", safe_files_dir=tmp_path / "notes")
        mem = MemoryStore(db_path=cfg.db_path)
        assistant = LunaAssistant(config=cfg, memory=mem)
        voice = DummyVoice()

        gui = LunaGUI(root=root, assistant=assistant, voice=voice)
        reply = gui.submit_query("10 + 15")
        assert reply.text == "The answer is 25."
        assert "The answer is 25." in voice.spoken

        # Voice callback updates UI and runs query
        gui._finish_voice(True, "what is 6 * 7", "")
        content = gui.text_area.get("1.0", tk.END)
        assert "The answer is 42." in content
        assert "Tokens: 0" in gui.status_var.get()
    finally:
        root.destroy()
