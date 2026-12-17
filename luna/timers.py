"""Non-blocking background timers and smart reminders."""

from dataclasses import dataclass
import re
import threading
import time
from typing import Callable, Dict, Optional


@dataclass
class ActiveTimer:
    timer_id: int
    label: str
    duration_seconds: int
    ends_at: float
    handle: Optional[object] = None


def parse_timer_request(query: str) -> Optional[tuple[int, str]]:
    """Parse natural timer/reminder phrasing into (seconds, label)."""
    text = query.strip()
    lower = text.lower()

    if lower in ("pomodoro", "start pomodoro", "focus timer"):
        return (25 * 60, "Pomodoro focus session")

    pattern = re.match(
        r"^(?:set\s+(?:a\s+)?timer\s+(?:for\s+)?|timer\s+|remind\s+me\s+in\s+)"
        r"(\d+)\s*(s|sec|secs|second|seconds|m|min|mins|minute|minutes|h|hr|hrs|hour|hours)"
        r"(?:\s+(?:to|for)\s+(.+))?$",
        text,
        re.IGNORECASE,
    )
    if not pattern:
        return None

    amount = int(pattern.group(1))
    unit = pattern.group(2).lower()
    label = (pattern.group(3) or "Timer").strip()

    if amount <= 0:
        return None
    if unit.startswith("s"):
        seconds = amount
    elif unit.startswith("m"):
        seconds = amount * 60
    else:
        seconds = amount * 3600
    return (seconds, label)


class TimerManager:
    """Manages daemon timers with callback notifications."""

    def __init__(
        self,
        on_trigger: Optional[Callable[[str], None]] = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._on_trigger = on_trigger
        self._clock = clock
        self._timers: Dict[int, ActiveTimer] = {}
        self._next_id = 1
        self._lock = threading.Lock()

    def set_callback(self, callback: Callable[[str], None]) -> None:
        self._on_trigger = callback

    def add_timer(self, seconds: int, label: str = "Timer") -> ActiveTimer:
        with self._lock:
            tid = self._next_id
            self._next_id += 1
            entry = ActiveTimer(
                timer_id=tid,
                label=label,
                duration_seconds=seconds,
                ends_at=self._clock() + seconds,
            )
            handle = threading.Timer(seconds, self._fire, args=(tid,))
            handle.daemon = True
            entry.handle = handle
            self._timers[tid] = entry
            handle.start()
            return entry

    def _fire(self, timer_id: int) -> None:
        with self._lock:
            entry = self._timers.pop(timer_id, None)
        if entry is None:
            return
        if self._on_trigger is not None:
            self._on_trigger(f"Alert: {entry.label} complete.")

    def list_timers(self) -> str:
        now = self._clock()
        with self._lock:
            items = list(self._timers.values())
        if not items:
            return "No active timers."
        lines = []
        for item in items:
            rem = max(0, int(item.ends_at - now))
            mins, secs = divmod(rem, 60)
            lines.append(f"#{item.timer_id} {item.label}: {mins}m {secs}s remaining")
        return "Active timers:\n" + "\n".join(lines)

    def cancel_all(self) -> str:
        with self._lock:
            count = len(self._timers)
            for item in self._timers.values():
                if item.handle is not None and hasattr(item.handle, "cancel"):
                    item.handle.cancel()
            self._timers.clear()
        return f"Cancelled {count} timer(s)." if count else "No active timers to cancel."

    def handle_query(self, query: str) -> Optional[str]:
        lower = query.strip().lower()
        if lower in ("list timers", "show timers", "active timers", "timers"):
            return self.list_timers()
        if lower in ("cancel timers", "cancel all timers", "stop timers"):
            return self.cancel_all()

        parsed = parse_timer_request(query)
        if parsed is None:
            return None
        seconds, label = parsed
        entry = self.add_timer(seconds, label)
        if seconds >= 60 and seconds % 60 == 0:
            dur_str = f"{seconds // 60} minute(s)"
        else:
            dur_str = f"{seconds} second(s)"
        return f"Timer #{entry.timer_id} set for {dur_str} ({label})."
