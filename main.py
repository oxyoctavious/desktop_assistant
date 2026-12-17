"""Entry point and core coordinator for Luna AI."""

import argparse
from dataclasses import dataclass
import datetime
from typing import Callable, Optional

from luna.auth import AuthManager
from luna.config import LunaConfig
from luna.system_ops import SystemController


@dataclass(frozen=True)
class AssistantResponse:
    text: str
    should_quit: bool = False
    tokens_used: int = 0
    cached: bool = False


class LunaAssistant:
    """Coordinates authentication, local system commands, and AI replies."""

    def __init__(
        self,
        config: Optional[LunaConfig] = None,
        auth: Optional[AuthManager] = None,
        system: Optional[SystemController] = None,
        require_wake_word: bool = False,
        now_fn: Callable[[], datetime.datetime] = datetime.datetime.now,
    ) -> None:
        self.config = config or LunaConfig.from_env()
        self.auth = auth or AuthManager(
            pin=self.config.voice_pin,
            timeout_seconds=self.config.auth_timeout_seconds,
            max_attempts=self.config.max_auth_attempts,
        )
        self.system = system or SystemController(auth=self.auth)
        self.require_wake_word = require_wake_word
        self.active = not require_wake_word
        self._now = now_fn

    def handle_input(self, raw_query: str) -> AssistantResponse:
        query = raw_query.strip()
        if not query:
            return AssistantResponse("")

        lower = query.lower()

        if lower in ("luna quit", "quit", "exit"):
            return AssistantResponse("Goodbye!", should_quit=True)

        if "hey luna" in lower:
            self.active = True
            remainder = lower.replace("hey luna", "", 1).strip(" ,.!?")
            if not remainder:
                return AssistantResponse("Yes, I'm listening.")
            query = remainder
            lower = remainder

        if self.require_wake_word and not self.active:
            return AssistantResponse("")

        auth_result = self.auth.handle_query(query)
        if auth_result.handled:
            return AssistantResponse(auth_result.message)

        sys_result = self.system.execute(query)
        if sys_result.handled:
            return AssistantResponse(sys_result.message)

        if "the time" in lower or lower in ("time", "what time is it"):
            return AssistantResponse(f"The time is {self._now().strftime('%H:%M')}.")

        if "the date" in lower or lower in ("date", "today's date", "what is the date"):
            return AssistantResponse(f"Today is {self._now().strftime('%A, %B %d, %Y')}.")

        return AssistantResponse(
            "Local command handled no match; AI brain module will be enabled in Phase 2."
        )


def run_text_cli(assistant: LunaAssistant) -> None:
    print("Luna AI (Text Mode). Type 'quit' to exit.")
    while True:
        try:
            user_input = input("You: ")
        except (EOFError, KeyboardInterrupt):
            print("\nLuna: Goodbye!")
            break

        reply = assistant.handle_input(user_input)
        if reply.text:
            print(f"Luna: {reply.text}")
        if reply.should_quit:
            break


def run_voice_cli(assistant: LunaAssistant) -> None:
    import pyttsx3
    import speech_recognition as sr

    engine = pyttsx3.init()
    recognizer = sr.Recognizer()

    def say(message: str) -> None:
        print(f"Luna: {message}")
        engine.say(message)
        engine.runAndWait()

    say("Luna AI Assistant activated.")
    with sr.Microphone() as source:
        while True:
            print("Listening...")
            audio = recognizer.listen(source)
            try:
                query = recognizer.recognize_google(audio, language="en-in")
            except Exception:
                continue

            print(f"You: {query}")
            reply = assistant.handle_input(query)
            if reply.text:
                say(reply.text)
            if reply.should_quit:
                break


def main() -> None:
    parser = argparse.ArgumentParser(description="Luna AI Assistant")
    parser.add_argument(
        "--voice",
        action="store_true",
        help="Run with microphone voice input and TTS output.",
    )
    args = parser.parse_args()

    assistant = LunaAssistant(require_wake_word=args.voice)
    if args.voice:
        run_voice_cli(assistant)
    else:
        run_text_cli(assistant)


if __name__ == "__main__":
    main()
