"""Entry point and core F.R.I.D.A.Y.-style coordinator for Luna AI."""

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
from luna.telemetry import SystemTelemetry
from luna.timers import TimerManager
from luna.tools import ToolRegistry


@dataclass(frozen=True)
class AssistantResponse:
    text: str
    should_quit: bool = False
    tokens_used: int = 0
    cached: bool = False


class LunaAssistant:
    """Coordinates auth, telemetry, timers, zero-token routing, tools, memory, and AI brain."""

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
        telemetry: Optional[SystemTelemetry] = None,
        timers: Optional[TimerManager] = None,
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
        self.telemetry = telemetry or SystemTelemetry()
        self.timers = timers or TimerManager()

    def _handle_friday_commands(self, lower: str) -> Optional[AssistantResponse]:
        # Timers & Pomodoro (0 tokens)
        timer_reply = self.timers.handle_query(lower)
        if timer_reply is not None:
            return AssistantResponse(timer_reply)

        # Live PC Telemetry (0 tokens)
        if lower in (
            "diagnostics",
            "system status",
            "pc status",
            "status report",
            "telemetry",
            "hardware status",
        ):
            return AssistantResponse(self.telemetry.format_report(check_network=True))

        if lower in ("cpu", "cpu usage"):
            cpu = self.telemetry.get_cpu_percent()
            return AssistantResponse(f"CPU load is {cpu}%." if cpu is not None else "CPU telemetry unavailable.")

        if lower in ("ram", "memory", "ram usage"):
            pct, used, total = self.telemetry.get_memory_info()
            if pct is None:
                return AssistantResponse("RAM telemetry unavailable.")
            return AssistantResponse(f"RAM usage is {pct:.0f}% ({used}/{total} GB).")

        if lower in ("battery", "power", "battery status"):
            pct, charging = self.telemetry.get_battery_info()
            if pct is None:
                return AssistantResponse("No battery detected (desktop power).")
            state = "charging" if charging else "on battery"
            return AssistantResponse(f"Battery is at {pct}% ({state}).")

        if lower in ("disk", "storage", "disk space"):
            snap = self.telemetry.snapshot(check_network=False)
            return AssistantResponse(f"Disk has {snap.disk_free_gb}/{snap.disk_total_gb} GB free.")

        if lower in ("uptime", "system uptime"):
            hrs = self.telemetry.get_uptime_hours()
            return AssistantResponse(f"System uptime is {hrs} hours." if hrs is not None else "Uptime unavailable.")

        # Morning / Tactical Briefing (0 tokens)
        if lower in ("briefing", "morning briefing", "status briefing", "friday briefing"):
            now = self._now()
            diag = self.telemetry.format_report(check_network=False)
            tasks = self.tools.list_tasks()
            return AssistantResponse(
                f"Briefing for {now.strftime('%A, %b %d at %H:%M')}. {diag} {tasks}"
            )

        # One-command Coding Mode routine (0 tokens)
        if lower in ("coding mode", "start coding mode", "dev mode"):
            self.system.execute("open vs code")
            self.system.execute("open github")
            timer_msg = self.timers.handle_query("pomodoro") or ""
            tasks = self.tools.list_tasks()
            return AssistantResponse(
                f"Coding mode engaged: opened VS Code & GitHub. {timer_msg} {tasks}"
            )

        # Clipboard AI Copilot (summarizes/explains/fixes clipboard without typing)
        if lower in ("summarize clipboard", "explain clipboard", "fix clipboard", "fix clipboard grammar"):
            clip = self.tools.read_clipboard(max_chars=1200)
            if clip in ("Clipboard is empty.",) or clip.startswith("Clipboard unavailable:"):
                return AssistantResponse(clip)
            action = (
                "Fix grammar and spelling concisely"
                if "fix" in lower
                else ("Explain this code/text concisely" if "explain" in lower else "Summarize concisely in 2-3 bullets")
            )
            reply = self.brain.ask(f"{action}:\n{clip}", use_cache=False)
            if reply.provider in ("none", "offline"):
                return AssistantResponse(f"Offline clipboard preview: {clip[:240]}")
            return AssistantResponse(text=reply.text, tokens_used=reply.tokens_used)

        return None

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
                return AssistantResponse("Online and listening.")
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

        friday_result = self._handle_friday_commands(lower)
        if friday_result is not None:
            return friday_result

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
            if tool_out.needs_synthesis and reply.provider not in ("none", "offline"):
                synth = self.brain.ask(
                    f"User asked: {query}\nTool output:\n{tool_out.text}\nAnswer concisely.",
                    use_cache=False,
                )
                total_tokens += synth.tokens_used
                final_text = synth.text if synth.provider not in ("none", "offline") else tool_out.text
            else:
                final_text = tool_out.text
            return AssistantResponse(text=final_text, tokens_used=total_tokens)

        return AssistantResponse(
            text=reply.text,
            tokens_used=total_tokens,
            cached=reply.cached,
        )


def run_text_cli(assistant: LunaAssistant) -> None:
    print("Luna AI (F.R.I.D.A.Y. Text Mode). Type 'quit' to exit.")
    assistant.timers.set_callback(lambda msg: print(f"\n[Luna Alert] {msg}\nYou: ", end="", flush=True))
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
    from luna.voice import VoiceIO

    voice = VoiceIO(enabled_tts=True)

    def say(message: str) -> None:
        print(f"Luna: {message}")
        voice.speak(message)

    assistant.timers.set_callback(say)
    say("Luna AI online. Systems nominal.")
    while True:
        print("Listening...")
        heard = voice.listen_once()
        if not heard.ok or not heard.text:
            continue

        print(f"You: {heard.text}")
        reply = assistant.handle_input(heard.text)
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
