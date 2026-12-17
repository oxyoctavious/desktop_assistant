"""Entry point and core coordinator for Luna AI."""

import argparse
from dataclasses import dataclass
import datetime
from typing import Callable, Optional

from luna.auth import AuthManager
from luna.brain import LunaBrain
from luna.config import LunaConfig
from luna.memory import MemoryStore
from luna.router import LocalRouter
from luna.system_ops import SystemController
from luna.tools import ToolRegistry


@dataclass(frozen=True)
class AssistantResponse:
    text: str
    should_quit: bool = False
    tokens_used: int = 0
    cached: bool = False


class LunaAssistant:
    """Coordinates auth, zero-token local routing, tools, memory, and AI brain."""

    def __init__(
        self,
        config: Optional[LunaConfig] = None,
        auth: Optional[AuthManager] = None,
        system: Optional[SystemController] = None,
        require_wake_word: bool = False,
        now_fn: Callable[[], datetime.datetime] = datetime.datetime.now,
        memory: Optional[MemoryStore] = None,
        router: Optional[LocalRouter] = None,
        brain: Optional[LunaBrain] = None,
        tools: Optional[ToolRegistry] = None,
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

        self.memory = memory or MemoryStore(
            db_path=self.config.db_path,
            max_history_turns=self.config.history_turns,
        )
        self.router = router or LocalRouter(now_fn=self._now)
        self.brain = brain or LunaBrain(config=self.config, memory=self.memory)
        self.tools = tools or ToolRegistry(
            db_path=self.config.db_path,
            safe_files_dir=self.config.safe_files_dir,
            auth=self.auth,
            system=self.system,
        )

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

        route = self.router.route(query)
        if route.handled:
            if route.intent == "reset_chat":
                self.memory.clear_history()
                return AssistantResponse("Chat history cleared.")
            if route.intent == "usage":
                stats = self.memory.get_usage_summary()
                return AssistantResponse(
                    f"Tokens used: {stats.total_tokens} "
                    f"(prompt: {stats.prompt_tokens}, completion: {stats.completion_tokens}), "
                    f"LLM calls: {stats.llm_calls}, cache hits: {stats.cache_hits}."
                )
            return AssistantResponse(route.response)

        direct_tool = self.tools.try_direct(query)
        if direct_tool.handled:
            return AssistantResponse(direct_tool.text)

        schemas = self.tools.select_schemas(query)
        reply = self.brain.ask(query, tools=schemas or None)
        total_tokens = reply.tokens_used

        if reply.tool_calls:
            call = reply.tool_calls[0]
            tool_out = self.tools.execute_tool_call(call["name"], call["arguments"])
            if tool_out.needs_synthesis and reply.provider != "none":
                synth = self.brain.ask(
                    f"User asked: {query}\nTool output:\n{tool_out.text}\nAnswer concisely.",
                    use_cache=False,
                )
                total_tokens += synth.tokens_used
                final_text = synth.text if synth.provider != "none" else tool_out.text
            else:
                final_text = tool_out.text
            return AssistantResponse(text=final_text, tokens_used=total_tokens)

        return AssistantResponse(
            text=reply.text,
            tokens_used=total_tokens,
            cached=reply.cached,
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
