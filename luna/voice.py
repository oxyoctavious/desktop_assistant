"""Non-blocking TTS queue (native Windows SAPI5 + pyttsx3 fallback) and microphone input."""

from dataclasses import dataclass
import queue
import sys
import threading
from typing import Callable, Optional


@dataclass(frozen=True)
class ListenResult:
    ok: bool
    text: str = ""
    error: str = ""


class VoiceIO:
    """Thread-safe text-to-speech worker and microphone listener."""

    def __init__(
        self,
        enabled_tts: bool = True,
        language: str = "en-in",
        preferred_voice: str = "zira",
    ) -> None:
        self.enabled_tts = enabled_tts
        self.language = language
        self.preferred_voice = preferred_voice.lower()
        self.last_error: str = ""
        self._tts_queue: queue.Queue[Optional[tuple[str, Optional[Callable[[], None]]]]] = (
            queue.Queue()
        )
        self._worker_started = False
        self._lock = threading.Lock()

    def _ensure_worker(self) -> None:
        with self._lock:
            if self._worker_started:
                return
            self._worker_started = True
            threading.Thread(target=self._tts_loop, daemon=True).start()

    def _create_windows_sapi(self):
        import pythoncom
        import win32com.client

        pythoncom.CoInitialize()
        speaker = win32com.client.Dispatch("SAPI.SpVoice")
        speaker.Volume = 100
        if self.preferred_voice:
            voices = speaker.GetVoices()
            for idx in range(voices.Count):
                voice = voices.Item(idx)
                if self.preferred_voice in voice.GetDescription().lower():
                    speaker.Voice = voice
                    break
        return speaker

    @staticmethod
    def _speak_pyttsx3(text: str) -> None:
        import pyttsx3

        engine = pyttsx3.init()
        engine.setProperty("volume", 1.0)
        engine.say(text)
        engine.runAndWait()
        engine.stop()

    def _tts_loop(self) -> None:
        sapi_speaker = None
        com_initialized = False
        if sys.platform == "win32":
            try:
                sapi_speaker = self._create_windows_sapi()
                com_initialized = True
            except Exception as exc:
                self.last_error = str(exc)
                sapi_speaker = None

        try:
            while True:
                item = self._tts_queue.get()
                if item is None:
                    self._tts_queue.task_done()
                    break
                text, on_done = item
                try:
                    if self.enabled_tts and text.strip():
                        if sapi_speaker is not None:
                            sapi_speaker.Speak(text)
                        else:
                            self._speak_pyttsx3(text)
                        self.last_error = ""
                except Exception as exc:
                    self.last_error = str(exc)
                finally:
                    if on_done is not None:
                        try:
                            on_done()
                        except Exception:
                            pass
                    self._tts_queue.task_done()
        finally:
            if com_initialized:
                try:
                    import pythoncom

                    pythoncom.CoUninitialize()
                except Exception:
                    pass

    def speak(self, text: str, on_done: Optional[Callable[[], None]] = None) -> None:
        if not self.enabled_tts or not text.strip():
            if on_done is not None:
                on_done()
            return
        self._ensure_worker()
        self._tts_queue.put((text, on_done))

    def listen_once(self, timeout: int = 8, phrase_time_limit: int = 12) -> ListenResult:
        try:
            import speech_recognition as sr
        except ImportError as exc:
            return ListenResult(ok=False, error=f"SpeechRecognition not installed: {exc}")

        recognizer = sr.Recognizer()
        recognizer.dynamic_energy_threshold = True
        recognizer.pause_threshold = 0.75
        recognizer.non_speaking_duration = 0.35
        try:
            with sr.Microphone() as source:
                # Give automatic gain calibration enough time to estimate a noisy room.
                recognizer.adjust_for_ambient_noise(source, duration=0.7)
                audio = recognizer.listen(
                    source, timeout=timeout, phrase_time_limit=phrase_time_limit
                )
            result = recognizer.recognize_google(audio, language=self.language, show_all=True)
            if isinstance(result, dict):
                alternatives = result.get("alternative", [])
                text = alternatives[0].get("transcript", "") if alternatives else ""
            else:
                text = str(result)
            if not text.strip():
                return ListenResult(
                    ok=False,
                    error="I heard speech but could not make out the words. Try again closer to the microphone.",
                )
            return ListenResult(ok=True, text=text.strip())
        except sr.WaitTimeoutError:
            return ListenResult(ok=False, error="I didn’t hear anything. Click Speak and start talking.")
        except sr.UnknownValueError:
            return ListenResult(ok=False, error="I couldn’t understand that. Try speaking clearly and a little slower.")
        except sr.RequestError as exc:
            return ListenResult(ok=False, error=f"Speech recognition service unavailable: {exc}")
        except Exception as exc:
            return ListenResult(ok=False, error=f"Microphone error: {exc}")
