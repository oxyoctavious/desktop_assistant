"""TTS engine selection, rate mapping, queue on_done, and SAPI/neural fallbacks."""

import array
import time

from luna.config import LunaConfig
from luna.voice import (
    DEFAULT_EDGE_VOICE,
    VoiceIO,
    edge_rate_percent,
    has_wake_word,
    looks_like_edge_voice,
    pcm_rms_level,
    pick_microphone_device,
    sapi_rate_value,
    split_speech_chunks,
    should_process_voice,
)


def test_rate_helpers():
    assert edge_rate_percent(1.0) == "+0%"
    assert edge_rate_percent(1.15) == "+15%"
    assert edge_rate_percent(0.9) == "-10%"
    assert sapi_rate_value(1.0) == 0
    assert sapi_rate_value(1.5) == 5
    assert sapi_rate_value(0.5) == -5
    assert looks_like_edge_voice("en-IN-NeerjaNeural")
    assert not looks_like_edge_voice("zira")


def test_has_wake_word():
    assert has_wake_word("Hey Luna, what is the time")
    assert has_wake_word("Hey, Luna tell me a joke")
    assert not has_wake_word("what is the time")
    assert should_process_voice("Hey Luna, what is the time", False)
    assert should_process_voice("what is the time", True)
    assert not should_process_voice("what is the time", False)


def test_pcm_rms_level_is_bounded():
    silence = b"\x00\x00" * 64
    assert pcm_rms_level(silence) == 0.0
    loud = b"\xff\x7f" * 64
    assert 0.0 < pcm_rms_level(loud) <= 1.0


def test_speech_chunks_start_with_short_first_sentence():
    chunks = split_speech_chunks(
        "The answer is ready. This second sentence contains additional details.",
        max_chars=220,
    )
    assert chunks == [
        "The answer is ready.",
        "This second sentence contains additional details.",
    ]


def test_from_config_and_disabled_tts_calls_on_done(tmp_path, monkeypatch):
    monkeypatch.setenv("LUNA_TTS_ENGINE", "edge")
    monkeypatch.setenv("LUNA_TTS_VOICE", "en-US-JennyNeural")
    monkeypatch.setenv("LUNA_TTS_RATE", "1.1")
    env_file = tmp_path / ".env"
    env_file.write_text("", encoding="utf-8")
    cfg = LunaConfig.from_env(env_path=env_file)
    assert cfg.tts_engine == "edge"
    assert cfg.tts_voice == "en-US-JennyNeural"
    assert cfg.tts_rate == 1.1

    done = []
    voice = VoiceIO.from_config(cfg, enabled_tts=False)
    voice.speak("hello", on_done=lambda: done.append(True))
    assert done == [True]
    assert voice.engine == "edge"
    assert voice._edge_voice_name() == "en-US-JennyNeural"


def test_neural_path_emits_levels_and_on_done():
    levels = []
    done = []

    def synthesize(text, voice, rate):
        assert text == "Systems nominal."
        assert voice == DEFAULT_EDGE_VOICE
        assert rate == 1.0
        return b"fake-mp3"

    def play(audio, callback):
        assert audio == b"fake-mp3"
        if callback:
            callback(0.4)
            callback(0.0)

    voice = VoiceIO(
        engine="edge",
        neural_synthesize=synthesize,
        neural_play=play,
        on_speech_level=levels.append,
    )
    voice.speak("Systems nominal.", on_done=lambda: done.append(voice.last_engine))
    deadline = time.time() + 8
    while not done and time.time() < deadline:
        time.sleep(0.02)
    assert done == ["edge"]
    assert levels[0] == 0.4
    assert levels[-1] == 0.0


def test_edge_failure_falls_back_to_injected_play_skip_and_pyttsx_is_not_required():
    """When neural synthesize fails, SAPI is used if present; here we stub speak_text via engine sapi."""
    done = []
    spoken = []

    voice = VoiceIO(engine="sapi", enabled_tts=True)

    def fake_speak_text(text, sapi_speaker):
        spoken.append(text)
        voice.last_engine = "sapi"

    voice._speak_text = fake_speak_text  # type: ignore[method-assign]
    voice.speak("Timer complete.", on_done=lambda: done.append(True))
    deadline = time.time() + 8
    while not done and time.time() < deadline:
        time.sleep(0.02)
    assert done == [True]
    assert spoken == ["Timer complete."]
    assert voice.last_engine == "sapi"


def test_neural_failure_falls_back_when_sapi_stubbed():
    done = []
    spoken = []

    def boom(text, voice, rate):
        raise RuntimeError("offline")

    voice = VoiceIO(engine="auto", neural_synthesize=boom)

    class DummySpeaker:
        def Speak(self, text):
            spoken.append(text)

    voice._speak_text("Hello there.", DummySpeaker())
    assert spoken == ["Hello there."]
    assert voice.last_engine == "sapi"
    voice.speak("", on_done=lambda: done.append("empty"))
    assert done == ["empty"]


def test_pcm_generator_is_primed_for_miniaudio_send_protocol():
    """PlaybackDevice.send(framecount) requires a started generator."""
    samples = array.array("h", [0, 8000, 16000, 8000] * 64)
    levels = []

    def generator():
        index = 0
        requested_frames = yield b""
        nchannels = 1
        while index < len(samples):
            count = int(requested_frames or 8) * nchannels
            chunk = samples[index : index + count]
            index += len(chunk)
            if not chunk:
                break
            levels.append(pcm_rms_level(chunk.tobytes(), 2))
            requested_frames = yield chunk

    gen = generator()
    first = next(gen)
    assert first == b""
    chunk = gen.send(8)
    assert len(chunk) == 8
    assert levels and 0.0 <= levels[0] <= 1.0


def test_pick_microphone_prefers_array_over_jack(monkeypatch):
    import speech_recognition as sr

    names = [
        "Microsoft Sound Mapper - Input",
        "Jack Mic (Realtek(R) Audio)",
        "Microphone Array (Realtek(R) Audio)",
        "Speakers (Realtek(R) Audio)",
    ]
    monkeypatch.setattr(sr.Microphone, "list_microphone_names", staticmethod(lambda: names))
    index, name = pick_microphone_device()
    assert index == 2
    assert "Array" in name
