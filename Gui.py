"""Tkinter desktop GUI for Luna AI with text + voice input and live token stats."""

import threading
import tkinter as tk
from tkinter import scrolledtext
from typing import Optional

from luna.voice import VoiceIO
from main import AssistantResponse, LunaAssistant


class LunaGUI:
    """Thread-safe desktop interface for Luna AI."""

    def __init__(
        self,
        root: tk.Tk,
        assistant: Optional[LunaAssistant] = None,
        voice: Optional[VoiceIO] = None,
    ) -> None:
        self.root = root
        self.assistant = assistant or LunaAssistant(require_wake_word=False)
        self.voice = voice or VoiceIO()

        self.root.title("Luna AI")
        self.root.geometry("680x540")

        self.tts_var = tk.BooleanVar(value=True)

        # Chat history area
        self.text_area = scrolledtext.ScrolledText(
            root, wrap=tk.WORD, font=("Segoe UI", 11), state=tk.DISABLED
        )
        self.text_area.pack(padx=10, pady=(10, 6), fill=tk.BOTH, expand=True)

        # Input bar
        input_frame = tk.Frame(root)
        input_frame.pack(padx=10, pady=(0, 6), fill=tk.X)

        self.entry = tk.Entry(input_frame, font=("Segoe UI", 11))
        self.entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 6))
        self.entry.bind("<Return>", lambda _event: self.handle_text_submit())

        self.send_button = tk.Button(
            input_frame, text="Send", font=("Segoe UI", 10), command=self.handle_text_submit
        )
        self.send_button.pack(side=tk.LEFT, padx=(0, 6))

        self.mic_button = tk.Button(
            input_frame, text="Speak", font=("Segoe UI", 10), command=self.handle_voice_input
        )
        self.mic_button.pack(side=tk.LEFT, padx=(0, 6))

        self.tts_check = tk.Checkbutton(
            input_frame, text="TTS", variable=self.tts_var, command=self._sync_tts
        )
        self.tts_check.pack(side=tk.LEFT)

        # Live token & provider status bar
        self.status_var = tk.StringVar(value="")
        self.status_label = tk.Label(
            root, textvariable=self.status_var, anchor="w", font=("Segoe UI", 9)
        )
        self.status_label.pack(padx=10, pady=(0, 8), fill=tk.X)

        self._refresh_status()
        self.append_chat("Luna", "Ready. Type a message or click Speak.")

    def _sync_tts(self) -> None:
        self.voice.enabled_tts = bool(self.tts_var.get())

    def _refresh_status(self) -> None:
        provider, model, _key, _url = self.assistant.brain.resolve_provider()
        stats = self.assistant.memory.get_usage_summary()
        backend = f"{provider}:{model}" if provider != "none" else "local-only (no LLM)"
        self.status_var.set(
            f"Backend: {backend}  |  Tokens: {stats.total_tokens}  |  Cache hits: {stats.cache_hits}"
        )

    def append_chat(self, speaker: str, message: str) -> None:
        self.text_area.config(state=tk.NORMAL)
        self.text_area.insert(tk.END, f"{speaker}: {message}\n")
        self.text_area.config(state=tk.DISABLED)
        self.text_area.see(tk.END)

    def submit_query(self, query: str) -> AssistantResponse:
        clean = query.strip()
        if not clean:
            return AssistantResponse("")
        self.append_chat("You", clean)
        reply = self.assistant.handle_input(clean)
        if reply.text:
            self.append_chat("Luna", reply.text)
            if self.tts_var.get():
                self.voice.speak(reply.text)
        self._refresh_status()
        if reply.should_quit:
            self.root.after(400, self.root.destroy)
        return reply

    def handle_text_submit(self) -> None:
        text = self.entry.get().strip()
        if not text:
            return
        self.entry.delete(0, tk.END)
        self.submit_query(text)

    def handle_voice_input(self) -> None:
        self.mic_button.config(state=tk.DISABLED)
        self.append_chat("Luna", "Listening...")
        threading.Thread(target=self._process_voice, daemon=True).start()

    def _process_voice(self) -> None:
        result = self.voice.listen_once()
        self.root.after(0, lambda: self._finish_voice(result.ok, result.text, result.error))

    def _finish_voice(self, ok: bool, text: str, error: str) -> None:
        self.mic_button.config(state=tk.NORMAL)
        if not ok or not text:
            msg = error or "Could not understand audio."
            self.append_chat("Luna", f"Mic notice: {msg}")
            return
        self.submit_query(text)


if __name__ == "__main__":
    root = tk.Tk()
    app = LunaGUI(root)
    root.mainloop()
