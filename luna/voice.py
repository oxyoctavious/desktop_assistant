"""Non-blocking TTS queue and safe microphone speech recognition."""

from dataclasses import dataclass
import queue
import threading
from typing import Optional


@dataclass(frozen=True)
class ListenResult:
    ok: bool
    text: str = ""
    error: str = ""


class VoiceIO:
    """Thread-safe text-to-speech worker and microphone listener."""

    def __init__(self, enabled_tts: bool = True, language: str = "en-in") -> None:
        self.enabled_tts = enabled_tts
        self.language = language
        self._tts_queue: queue.Queue[Optional[str]] = queue.Queue()
        self._worker_started = False
        self._lock = threading.Lock()

    def _ensure_worker(self) -> None:
        with self._lock:
            if self._worker_started:
                return
            self._worker_started = True
            threading.Thread(target=self._tts_loop, daemon=True).start()

    def _tts_loop(self) -> None:
        engine = None
        try:
            import pyttsx3

            engine = pyttsx3.init()
            voices = engine.getProperty("voices")
            if voices and len(voices) > 1:
                engine.setProperty("voice", voices[1].id)
        except Exception:
            engine = None

        while True:
            text = self._tts_queue.get()
            if text is None:
                break
            if engine is not None and self.enabled_tts:
                try:
                    engine.say(text)
                    engine.runAndWait()
                except Exception:
                    pass
            self._tts_queue.task_done()

    def speak(self, text: str) -> None:
        if not self.enabled_tts or not text.strip():
            return
        self._ensure_worker()
        self._tts_queue.put(text)

    def listen_once(self, timeout: int = 5, phrase_time_limit: int = 8) -> ListenResult:
        try:
            import speech_recognition as sr
        except ImportError as exc:
            return ListenResult(ok=False, error=f"SpeechRecognition not installed: {exc}")

        recognizer = sr.Recognizer()
        try:
            with sr.Microphone() as source:
                recognizer.adjust_for_ambient_noise(source, duration=0.3)
                audio = recognizer.listen(
                    source, timeout=timeout, phrase_time_limit=phrase_time_limit
                )
            text = recognizer.recognize_google(audio, language=self.language)
            return ListenResult(ok=True, text=text.strip())
        except Exception as exc:
            return ListenResult(ok=False, error=str(exc))
