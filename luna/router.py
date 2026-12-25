"""Zero-token local intent router for deterministic commands and quick replies."""

import ast
from dataclasses import dataclass
import datetime
import difflib
import operator
import re
from typing import Callable, Optional


_SAFE_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}

_SAFE_UNARY = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}

KNOWN_LOCAL_COMMANDS = [
    "what is the time",
    "what is the date",
    "list tasks",
    "add task",
    "list notes",
    "open youtube",
    "open notepad",
    "increase volume",
    "decrease volume",
    "help",
    "usage",
    "reset chat",
    "who are you",
    "what can you do",
]

_SENSITIVE_PATTERN = re.compile(
    r"\b(pin|password|passcode|authenticate|lock screen|shut ?down|voice.?pin|secret)\b",
    re.IGNORECASE,
)

_PERSONAL_PATTERN = re.compile(
    r"\b(my|mine|i|i'm|i've|me|prefer|remember)\b",
    re.IGNORECASE,
)

_HARD_PREFIXES = (
    "who is ",
    "who was ",
    "who invented",
    "who created",
    "who won",
    "what is ",
    "what are ",
    "what's ",
    "whats ",
    "why ",
    "why is ",
    "why are ",
    "how does ",
    "how did ",
    "how do ",
    "explain ",
    "define ",
    "where is ",
    "when did ",
    "when was ",
)

_HARD_KEYWORDS = (
    "news",
    "latest",
    "headline",
    "current events",
    "breaking",
    "wikipedia",
)

_MATH_PATTERN = re.compile(
    r"^(?:what is|calculate|calc|compute|solve)?\s*([-+*/().\d\s%^]+)\??$"
)

_UNIT_PATTERN = re.compile(
    r"^(?:convert\s+)?(-?\d+(?:\.\d+)?)\s*"
    r"(km|kilometers?|mi|miles?|kg|kilograms?|lb|lbs|pounds?|c|celsius|f|fahrenheit|gb|mb|tb|hr|hrs|hours?|min|mins|minutes?)"
    r"\s+(?:to|in)\s+"
    r"(km|kilometers?|mi|miles?|kg|kilograms?|lb|lbs|pounds?|c|celsius|f|fahrenheit|gb|mb|tb|hr|hrs|hours?|min|mins|minutes?)\??$"
)


def _norm_unit(u: str) -> str:
    u = u.lower()
    if u.startswith("km") or u.startswith("kilometer"):
        return "km"
    if u.startswith("mi"):
        return "mi"
    if u.startswith("kg") or u.startswith("kilogram"):
        return "kg"
    if u.startswith("lb") or u.startswith("pound"):
        return "lb"
    if u in ("c", "celsius"):
        return "c"
    if u in ("f", "fahrenheit"):
        return "f"
    if u in ("gb", "mb", "tb"):
        return u
    if u.startswith("hr") or u.startswith("hour"):
        return "hr"
    if u.startswith("min"):
        return "min"
    return u


def matches_fuzzy_phrase(query: str, phrases: tuple[str, ...], cutoff: float = 0.8) -> bool:
    """Match a short phrase with minor spelling or speech-recognition errors."""
    normalized = re.sub(r"[^\w\s]", "", query.lower()).split()
    if not normalized:
        return False
    candidate = " ".join(normalized)
    return any(
        len(normalized) == len(phrase.split())
        and difflib.SequenceMatcher(None, candidate, phrase).ratio() >= cutoff
        for phrase in phrases
    )


def convert_units(expr: str) -> Optional[str]:
    """Deterministic unit conversions with 0 LLM tokens."""
    m = _UNIT_PATTERN.match(expr.strip().lower())
    if not m:
        return None
    val = float(m.group(1))
    src = _norm_unit(m.group(2))
    dst = _norm_unit(m.group(3))
    if src == dst:
        return f"{val:g} {dst}"

    linear = {
        ("km", "mi"): val * 0.621371,
        ("mi", "km"): val * 1.60934,
        ("kg", "lb"): val * 2.20462,
        ("lb", "kg"): val * 0.453592,
        ("gb", "mb"): val * 1024.0,
        ("mb", "gb"): val / 1024.0,
        ("tb", "gb"): val * 1024.0,
        ("gb", "tb"): val / 1024.0,
        ("hr", "min"): val * 60.0,
        ("min", "hr"): val / 60.0,
        ("c", "f"): (val * 9.0 / 5.0) + 32.0,
        ("f", "c"): (val - 32.0) * 5.0 / 9.0,
    }
    res = linear.get((src, dst))
    if res is None:
        return None
    return f"{val:g} {src} = {res:.4g} {dst}"


def _eval_ast(node: ast.AST) -> float:
    if isinstance(node, ast.Expression):
        return _eval_ast(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return float(node.value)
    if isinstance(node, ast.BinOp) and type(node.op) in _SAFE_OPS:
        left = _eval_ast(node.left)
        right = _eval_ast(node.right)
        if isinstance(node.op, ast.Pow) and abs(right) > 100:
            raise ValueError("Exponent too large")
        return float(_SAFE_OPS[type(node.op)](left, right))
    if isinstance(node, ast.UnaryOp) and type(node.op) in _SAFE_UNARY:
        return float(_SAFE_UNARY[type(node.op)](_eval_ast(node.operand)))
    raise ValueError("Unsupported expression")


def safe_calculate(expr: str) -> Optional[str]:
    """Evaluate simple arithmetic safely without eval() or LLM tokens."""
    cleaned = expr.strip().replace("^", "**")
    if not any(op in cleaned for op in ("+", "-", "*", "/", "%")):
        return None
    try:
        tree = ast.parse(cleaned, mode="eval")
        result = _eval_ast(tree)
    except Exception:
        return None

    if result.is_integer():
        return str(int(result))
    return f"{result:.6g}"


@dataclass(frozen=True)
class RouteResult:
    handled: bool
    intent: str
    response: str = ""


class LocalRouter:
    """Handles zero-token local intents before falling back to an LLM."""

    def __init__(self, now_fn: Callable[[], datetime.datetime] = datetime.datetime.now) -> None:
        self._now = now_fn

    def route(self, query: str) -> RouteResult:
        text = query.strip()
        lower = text.lower().rstrip(".!?")
        identity_phrases = (
            "who are you",
            "what is your name",
            "what's your name",
            "whats your name",
            "introduce yourself",
            "what is your usecase",
            "what's your usecase",
            "whats your usecase",
            "what is your use case",
            "what's your use case",
            "what is your use-case",
        )

        if lower in ("hi", "hello", "hey", "good morning", "good evening", "good afternoon"):
            return RouteResult(True, "greeting", "Hello! How can I help you?")

        if lower in ("how are you", "how are you doing", "how r u"):
            return RouteResult(True, "smalltalk", "I'm doing great and ready to help!")

        if lower in identity_phrases or matches_fuzzy_phrase(text, identity_phrases):
            return RouteResult(
                True,
                "identity",
                "I'm ORION, Operational Reasoning & Intelligent Operations Network — "
                "your local desktop AI. I handle local PC tasks, notes, timers, and "
                "diagnostics, and I look things up online when a question is hard.",
            )

        if "tell me a joke" in lower or lower == "joke":
            return RouteResult(
                True,
                "joke",
                "Why do programmers prefer dark mode? Because light attracts bugs.",
            )

        if lower in (
            "thanks",
            "thank you",
            "thank you luna",
            "thanks luna",
            "thank you orion",
            "thanks orion",
        ):
            return RouteResult(True, "thanks", "You're welcome!")

        if lower in ("help", "what can you do", "commands"):
            return RouteResult(
                True,
                "help",
                (
                    "I can run live PC diagnostics, a clock-based morning briefing, coding mode, timers/pomodoro, "
                    "clipboard AI, tasks/notes, math, app/web control, remembered facts, and local "
                    "Ollama chat when it is running. Say 'usage' for token stats or 'reset chat' to clear."
                ),
            )

        if "the time" in lower or lower in ("time", "what time is it", "current time"):
            return RouteResult(True, "time", f"The time is {self._now().strftime('%H:%M')}.")

        if "the date" in lower or lower in ("date", "today's date", "what is the date", "today"):
            return RouteResult(
                True,
                "date",
                f"Today is {self._now().strftime('%A, %B %d, %Y')}.",
            )

        if lower in ("reset chat", "clear chat", "clear history"):
            return RouteResult(True, "reset_chat")

        if lower in ("usage", "token usage", "tokens", "stats"):
            return RouteResult(True, "usage")

        math_match = _MATH_PATTERN.match(lower)
        if math_match:
            ans = safe_calculate(math_match.group(1))
            if ans is not None:
                return RouteResult(True, "math", f"The answer is {ans}.")

        unit_ans = convert_units(lower)
        if unit_ans is not None:
            return RouteResult(True, "convert", unit_ans)

        return RouteResult(False, "llm")

    @staticmethod
    def suggest_command(query: str) -> Optional[str]:
        """Suggest a close local command when running offline without an LLM."""
        matches = difflib.get_close_matches(
            query.strip().lower(), KNOWN_LOCAL_COMMANDS, n=1, cutoff=0.6
        )
        return matches[0] if matches else None


def is_sensitive_query(query: str) -> bool:
    """True when the text looks like a PIN, password, or destructive PC command."""
    return bool(_SENSITIVE_PATTERN.search(query or ""))


def is_hard_query(query: str) -> bool:
    """True for open-ended / current-event / unknown-fact questions that need the web.

    Local time, math, tasks, identity, close typos of local commands, personal
    memory, and sensitive PIN/lock/shutdown phrases stay off this path.
    """
    text = (query or "").strip()
    if not text:
        return False
    if is_sensitive_query(text):
        return False
    if _PERSONAL_PATTERN.search(text):
        return False
    routed = LocalRouter().route(text)
    if routed.handled:
        return False
    lower = text.lower().rstrip(".!?")
    if difflib.get_close_matches(lower, KNOWN_LOCAL_COMMANDS, n=1, cutoff=0.72):
        return False
    if any(keyword in lower for keyword in _HARD_KEYWORDS):
        return True
    if lower.startswith(_HARD_PREFIXES):
        return True
    words = lower.split()
    hard_starters = (
        "who is", "who are", "who was", "who were", "who invented",
        "who created", "who won", "what is", "what are", "what's", "whats",
        "why", "how does", "how did", "how do", "explain", "define",
        "where is", "when did", "when was",
    )
    for count in (1, 2):
        if len(words) >= count and matches_fuzzy_phrase(
            " ".join(words[:count]),
            tuple(starter for starter in hard_starters if len(starter.split()) == count),
            cutoff=0.76,
        ):
            return True
    if "?" in text and len(words) >= 3:
        return True
    return False
