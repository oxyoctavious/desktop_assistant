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

_MATH_PATTERN = re.compile(
    r"^(?:what is|calculate|calc|compute|solve)?\s*([-+*/().\d\s%^]+)\??$"
)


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

        if lower in ("hi", "hello", "hey", "good morning", "good evening", "good afternoon"):
            return RouteResult(True, "greeting", "Hello! How can I help you?")

        if lower in ("how are you", "how are you doing", "how r u"):
            return RouteResult(True, "smalltalk", "I'm doing great and ready to help!")

        if lower in ("who are you", "what is your name", "introduce yourself"):
            return RouteResult(
                True,
                "identity",
                "I'm Luna, your F.R.I.D.A.Y.-inspired local desktop AI assistant.",
            )

        if "tell me a joke" in lower or lower == "joke":
            return RouteResult(
                True,
                "joke",
                "Why do programmers prefer dark mode? Because light attracts bugs.",
            )

        if lower in ("thanks", "thank you", "thank you luna", "thanks luna"):
            return RouteResult(True, "thanks", "You're welcome!")

        if lower in ("help", "what can you do", "commands"):
            return RouteResult(
                True,
                "help",
                (
                    "I can run live PC diagnostics, morning briefings, coding mode, timers/pomodoro, "
                    "clipboard AI, tasks/notes, math, app/web control, and open AI chat (Ollama/HF) "
                    "without OpenAI. Say 'usage' for token stats or 'reset chat' to clear."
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

        return RouteResult(False, "llm")

    @staticmethod
    def suggest_command(query: str) -> Optional[str]:
        """Suggest a close local command when running offline without an LLM."""
        known = [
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
        ]
        matches = difflib.get_close_matches(query.strip().lower(), known, n=1, cutoff=0.6)
        return matches[0] if matches else None
