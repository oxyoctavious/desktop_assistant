"""Non-blocking TTS queue: neural edge-tts, Windows SAPI fallback, pyttsx3 last resort."""

from __future__ import annotations

from dataclasses import dataclass
import asyncio
import audioop
import math
import queue
import re
import sys
import threading
import time
from typing import Callable, Optional

from luna.config import LunaConfig

DEFAULT_EDGE_VOICE = "en-US-AriaNeural"
EDGE_SYNTHESIS_TIMEOUT_SECONDS = 6.0
LevelCallback = Callable[[float], None]


def pick_microphone_device() -> tuple[Optional[int], Optional[str]]:
    """Prefer a real capture device (array/mic) over Jack Mic or Sound Mapper."""
    try:
        import speech_recognition as sr
    except ImportError:
        return None, None
    try:
        names = sr.Microphone.list_microphone_names() or []
    except Exception:
        return None, None
    if not names:
        return None, None

    def _score(name: str) -> int:
        lower = name.lower()
        if "mapper" in lower or "primary sound" in lower:
            return -1
        if "output" in lower and "mic" not in lower:
            return -1
        if "array" in lower:
            return 3
        if "jack" in lower:
            return 0
        if "mic" in lower:
            return 2
        return 1

    ranked = sorted(enumerate(names), key=lambda item: _score(item[1]), reverse=True)
    index, name = ranked[0]
    if _score(name) < 0:
        return None, names[0]
    return index, name


@dataclass(frozen=True)
class ListenResult:
    ok: bool
    text: str = ""
    error: str = ""


def edge_rate_percent(rate: float) -> str:
    """Map 1.0 to +0% for edge-tts rate."""
    pct = int(round((max(0.5, min(2.0, rate)) - 1.0) * 100))
    return f"{pct:+d}%"


def sapi_rate_value(rate: float) -> int:
    """Map 1.0 to SAPI Rate 0 (range -10..10)."""
    return int(max(-10, min(10, round((max(0.5, min(2.0, rate)) - 1.0) * 10))))


def looks_like_edge_voice(name: str) -> bool:
    lowered = name.lower()
    return "neural" in lowered or lowered.count("-") >= 2


def has_wake_word(text: str) -> bool:
    """Return whether speech contains the Luna wake phrase."""
    lowered = text.lower()
    return "hey luna" in lowered or "hey, luna" in lowered


def should_process_voice(text: str, active: bool) -> bool:
    """Allow wake-word speech before activation, or any speech after activation."""
    return active or has_wake_word(text)


def split_speech_chunks(text: str, max_chars: int = 220) -> list[str]:
    """Split responses into short speakable units so playback starts immediately."""
    text = text.strip()
    if not text:
        return []
    sentences = [part.strip() for part in re.split(r"(?<=[.!?])\s+", text) if part.strip()]
    chunks: list[str] = []
    for sentence in sentences:
        if len(sentence) > max_chars:
            current = ""
            words = sentence.split()
            for word in words:
                candidate = f"{current} {word}".strip()
                if current and len(candidate) > max_chars:
                    chunks.append(current)
                    current = word
                else:
                    current = candidate
            if current:
                chunks.append(current)
            continue
        chunks.append(sentence)
    return chunks


def pcm_rms_level(frame: bytes, sample_width: int = 2) -> float:
    if not frame:
        return 0.0
    rms = audioop.rms(frame, sample_width)
    peak = float(1 << (8 * sample_width - 1))
    return min(1.0, (rms / (peak * 0.28)) if peak else 0.0)


class VoiceIO:
    """Thread-safe text-to-speech worker and microphone listener."""

    def __init__(
        self,
        enabled_tts: bool = True,
        language: str = "en-in",
        preferred_voice: str = "",
        engine: str = "auto",
        rate: float = 1.0,
        on_speech_level: Optional[LevelCallback] = None,
        neural_synthesize: Optional[Callable[[str, str, float], bytes]] = None,
        neural_play: Optional[Callable[[bytes, Optional[LevelCallback]], None]] = None,
    ) -> None:
        self.enabled_tts = enabled_tts
        self.language = language
        self.preferred_voice = (preferred_voice or "").strip()
        self.engine = (engine or "auto").strip().lower() or "auto"
        self.rate = rate if rate > 0 else 1.0
        self.last_error: str = ""
        self.last_engine: str = ""
        self._on_speech_level = on_speech_level
        self._neural_synthesize = neural_synthesize
        self._neural_play = neural_play
        self._tts_queue: queue.Queue[Optional[tuple[str, Optional[Callable[[], None]]]]] = (
            queue.Queue()
        )
        self._worker_started = False
        self._lock = threading.Lock()

    @classmethod
    def from_config(cls, config: LunaConfig, **kwargs: object) -> "VoiceIO":
        return cls(
            engine=config.tts_engine,
            preferred_voice=config.tts_voice,
            rate=config.tts_rate,
            **kwargs,  # type: ignore[arg-type]
        )

    def set_speech_level_callback(self, callback: Optional[LevelCallback]) -> None:
        self._on_speech_level = callback

    def _emit_level(self, level: float) -> None:
        callback = self._on_speech_level
        if callback is None:
            return
        try:
            callback(min(1.0, max(0.0, float(level))))
        except Exception:
            pass

    def _ensure_worker(self) -> None:
        with self._lock:
            if self._worker_started:
                return
            self._worker_started = True
            threading.Thread(target=self._tts_loop, daemon=True, name="luna-tts").start()

    def display_voice_name(self) -> str:
        """User-facing TTS name for the HUD SYSTEM panel."""
        if self.preferred_voice:
            return self.preferred_voice
        if self.engine == "sapi":
            return "Windows SAPI"
        if self.engine == "pyttsx3":
            return "pyttsx3"
        return DEFAULT_EDGE_VOICE

    def _edge_voice_name(self) -> str:
        if self.preferred_voice and looks_like_edge_voice(self.preferred_voice):
            return self.preferred_voice
        return DEFAULT_EDGE_VOICE

    def _create_windows_sapi(self):
        import pythoncom
        import win32com.client

        pythoncom.CoInitialize()
        speaker = win32com.client.Dispatch("SAPI.SpVoice")
        speaker.Volume = 90
        speaker.Rate = sapi_rate_value(self.rate)
        hint = self.preferred_voice.lower()
        if hint and not looks_like_edge_voice(self.preferred_voice):
            voices = speaker.GetVoices()
            for idx in range(voices.Count):
                voice = voices.Item(idx)
                if hint in voice.GetDescription().lower():
                    speaker.Voice = voice
                    break
        return speaker

    @staticmethod
    def _speak_pyttsx3(text: str, rate: float) -> None:
        import pyttsx3

        engine = pyttsx3.init()
        engine.setProperty("volume", 0.95)
        try:
            default_rate = int(engine.getProperty("rate") or 200)
            engine.setProperty("rate", max(80, min(400, int(default_rate * rate))))
        except Exception:
            pass
        engine.say(text)
        engine.runAndWait()
        engine.stop()

    def _synthesize_edge(self, text: str, voice: str, rate: float) -> bytes:
        if self._neural_synthesize is not None:
            return self._neural_synthesize(text, voice, rate)
        import edge_tts

        async def _collect() -> bytes:
            chunks: list[bytes] = []
            communicate = edge_tts.Communicate(text, voice, rate=edge_rate_percent(rate))
            async for message in communicate.stream():
                if message.get("type") == "audio":
                    chunks.append(message["data"])
            return b"".join(chunks)

        return asyncio.run(asyncio.wait_for(_collect(), timeout=EDGE_SYNTHESIS_TIMEOUT_SECONDS))

    def _play_neural(self, audio: bytes) -> None:
        if self._neural_play is not None:
            self._neural_play(audio, self._on_speech_level)
            return
        _play_mp3_with_levels(audio, self._emit_level)

    def _speak_sapi_with_levels(self, speaker, text: str) -> None:
        # Speak on this COM thread. Pulse an envelope from a side thread for the HUD.
        stop = threading.Event()

        def _pulse() -> None:
            started = time.monotonic()
            while not stop.wait(0.05):
                elapsed = time.monotonic() - started
                envelope = 0.22 + abs(math.sin(elapsed * 9.5)) * 0.55 + abs(math.sin(elapsed * 17.0)) * 0.18
                self._emit_level(envelope)
            self._emit_level(0.0)

        pulser = threading.Thread(target=_pulse, daemon=True, name="luna-sapi-levels")
        pulser.start()
        try:
            speaker.Speak(text)
        finally:
            stop.set()
            pulser.join(timeout=1.0)

    def _speak_text(self, text: str, sapi_speaker) -> None:
        want_neural = self.engine in ("auto", "edge")
        if want_neural:
            synthesized = False
            for chunk in split_speech_chunks(text):
                try:
                    audio = self._synthesize_edge(chunk, self._edge_voice_name(), self.rate)
                    if audio:
                        synthesized = True
                        self._play_neural(audio)
                        self.last_engine = "edge"
                        self.last_error = ""
                except Exception as exc:
                    self.last_error = f"edge-tts failed: {exc}"
                    break
            if synthesized:
                return

        if sapi_speaker is not None:
            self._speak_sapi_with_levels(sapi_speaker, text)
            self.last_engine = "sapi"
            self.last_error = ""
            return

        self._speak_pyttsx3(text, self.rate)
        self.last_engine = "pyttsx3"
        self.last_error = ""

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
                        self._speak_text(text.strip(), sapi_speaker)
                except Exception as exc:
                    self.last_error = str(exc)
                finally:
                    self._emit_level(0.0)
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

        try:
            import pyaudio  # noqa: F401
        except ImportError as exc:
            return ListenResult(
                ok=False,
                error=(
                    "Microphone backend PyAudio is not installed. "
                    f"Run '{sys.executable} -m pip install PyAudio'. ({exc})"
                ),
            )

        device_index, device_name = pick_microphone_device()
        if device_name is None:
            return ListenResult(
                ok=False,
                error="No microphone was found. Plug one in, then allow LUNA to use it in Windows privacy settings.",
            )

        recognizer = sr.Recognizer()
        recognizer.dynamic_energy_threshold = True
        recognizer.pause_threshold = 0.75
        recognizer.non_speaking_duration = 0.35
        try:
            kwargs = {}
            if device_index is not None:
                kwargs["device_index"] = device_index
            with sr.Microphone(**kwargs) as source:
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
            return ListenResult(
                ok=False,
                error="I didn’t hear anything. Click MIC, wait for Listening, then speak.",
            )
        except sr.UnknownValueError:
            return ListenResult(ok=False, error="I couldn’t understand that. Try speaking clearly and a little slower.")
        except sr.RequestError as exc:
            return ListenResult(ok=False, error=f"Speech recognition service unavailable: {exc}")
        except Exception as exc:
            hint = f" Using {device_name}." if device_name else ""
            return ListenResult(ok=False, error=f"Microphone error:{hint} {exc}")


def _play_mp3_with_levels(audio: bytes, emit_level: LevelCallback) -> None:
    """Decode MP3 and play PCM, emitting RMS for the HUD waveform.

    miniaudio's PlaybackDevice callback sends a frame count into an already-started
    generator; yielding a fixed window without priming that generator produces silence.
    """
    import miniaudio

    decoded = miniaudio.decode(audio, output_format=miniaudio.SampleFormat.SIGNED16)
    samples = decoded.samples
    nchannels = decoded.nchannels
    sample_rate = decoded.sample_rate
    duration = float(decoded.duration)
    total = len(samples)
    started = False

    def _generator():
        index = 0
        requested_frames = yield b""
        while index < total:
            if not requested_frames:
                requested_frames = 1024
            count = int(requested_frames) * nchannels
            chunk = samples[index : index + count]
            index += len(chunk)
            if not chunk:
                break
            emit_level(pcm_rms_level(chunk.tobytes(), 2))
            requested_frames = yield chunk
        emit_level(0.0)

    try:
        gen = _generator()
        next(gen)
        with miniaudio.PlaybackDevice(
            output_format=miniaudio.SampleFormat.SIGNED16,
            nchannels=nchannels,
            sample_rate=sample_rate,
        ) as device:
            device.start(gen)
            started = True
            deadline = time.monotonic() + max(0.05, duration) + 0.15
            while time.monotonic() < deadline and getattr(device, "running", True):
                time.sleep(0.02)
    except Exception:
        # Keep the HUD moving even if the output device fails, then re-raise for SAPI fallback.
        index = 0
        window = max(nchannels, int(sample_rate * 0.05) * nchannels)
        while index < total:
            chunk = samples[index : index + window]
            index += len(chunk)
            emit_level(pcm_rms_level(chunk.tobytes(), 2))
            time.sleep(window / float((sample_rate * nchannels) or 1))
        emit_level(0.0)
        if not started:
            raise
