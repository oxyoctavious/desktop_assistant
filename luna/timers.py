"""Background timers and reminders: relative, clock-time, optional SQLite persistence."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
import re
import sqlite3
import threading
import time
from typing import Callable, Dict, Optional

from luna.notify import show_windows_toast


@dataclass
class ActiveTimer:
    timer_id: int
    label: str
    duration_seconds: int
    ends_at: float
    handle: Optional[object] = None
    fire_at_unix: Optional[float] = None


_RELATIVE = re.compile(
    r"^(?:set\s+(?:a\s+)?timer\s+(?:for\s+)?|timer\s+|remind\s+me\s+in\s+)"
    r"(\d+)\s*(s|sec|secs|second|seconds|m|min|mins|minute|minutes|h|hr|hrs|hour|hours)"
    r"(?:\s+(?:to|for)\s+(.+))?$",
    re.IGNORECASE,
)

_TOMORROW = re.compile(
    r"^remind\s+me\s+tomorrow(?:\s+at\s+(\d{1,2})(?::(\d{2}))?\s*(am|pm)?)?"
    r"(?:\s+(?:to|for)\s+(.+))?$",
    re.IGNORECASE,
)


def _combine_label(explicit: Optional[str], default: str = "Reminder") -> str:
    clean = (explicit or "").strip()
    return clean or default


def _parse_hour_minute(hour: str, minute: Optional[str], ampm: Optional[str]) -> tuple[int, int]:
    hours = int(hour)
    mins = int(minute or 0)
    meridian = (ampm or "").lower()
    if meridian == "pm" and hours < 12:
        hours += 12
    if meridian == "am" and hours == 12:
        hours = 0
    if not meridian and hours == 24:
        hours = 0
    if hours > 23 or mins > 59:
        raise ValueError("invalid clock time")
    return hours, mins


def parse_timer_request(
    query: str, now: Optional[datetime] = None
) -> Optional[tuple[int, str]]:
    """Parse relative or clock-time reminders into (seconds from now, label)."""
    text = query.strip()
    lower = text.lower()
    current = now or datetime.now()

    if lower in ("pomodoro", "start pomodoro", "focus timer"):
        return (25 * 60, "Pomodoro focus session")

    relative = _RELATIVE.match(text)
    if relative:
        amount = int(relative.group(1))
        unit = relative.group(2).lower()
        label = _combine_label(relative.group(3), "Timer")
        if amount <= 0:
            return None
        if unit.startswith("s"):
            seconds = amount
        elif unit.startswith("m"):
            seconds = amount * 60
        else:
            seconds = amount * 3600
        return (seconds, label)

    tomorrow = _TOMORROW.match(text)
    if tomorrow:
        label = _combine_label(tomorrow.group(4), "Reminder")
        if tomorrow.group(1):
            try:
                hours, mins = _parse_hour_minute(tomorrow.group(1), tomorrow.group(2), tomorrow.group(3))
            except ValueError:
                return None
        else:
            hours, mins = 9, 0
        target = (current + timedelta(days=1)).replace(
            hour=hours, minute=mins, second=0, microsecond=0
        )
        seconds = max(1, int((target - current).total_seconds()))
        return (seconds, label)

    if " at " in f" {lower} " or lower.startswith("at ") or re.search(r"\d{1,2}\s*(am|pm)", lower):
        at_match = re.search(
            r"(tomorrow\s+)?at\s+(\d{1,2})(?::(\d{2}))?\s*(am|pm)?"
            r"(?:\s+(?:to|for)\s+(.+))?$",
            text,
            re.IGNORECASE,
        )
        if at_match:
            try:
                hours, mins = _parse_hour_minute(at_match.group(2), at_match.group(3), at_match.group(4))
            except ValueError:
                return None
            label = _combine_label(at_match.group(5), "Reminder")
            target = current.replace(hour=hours, minute=mins, second=0, microsecond=0)
            if at_match.group(1) or target <= current:
                target = target + timedelta(days=1)
            seconds = max(1, int((target - current).total_seconds()))
            return (seconds, label)

    return None


class TimerManager:
    """Manages daemon timers with callback notifications and optional SQLite persistence."""

    def __init__(
        self,
        on_trigger: Optional[Callable[[str], None]] = None,
        clock: Callable[[], float] = time.monotonic,
        db_path: Optional[Path] = None,
        now_fn: Callable[[], datetime] = datetime.now,
        wall_clock: Callable[[], float] = time.time,
        toaster: Optional[Callable[[str, str], bool]] = None,
    ) -> None:
        self._on_trigger = on_trigger
        self._clock = clock
        self._now = now_fn
        self._wall = wall_clock
        self._db_path = Path(db_path) if db_path else None
        self._toaster = toaster if toaster is not None else show_windows_toast
        self._timers: Dict[int, ActiveTimer] = {}
        self._next_id = 1
        self._lock = threading.Lock()
        if self._db_path is not None:
            self._init_db()
            self._load_pending()

    def _connect(self) -> sqlite3.Connection:
        assert self._db_path is not None
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        return sqlite3.connect(self._db_path)

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS reminders (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    label TEXT NOT NULL,
                    fire_at REAL NOT NULL,
                    created_at REAL NOT NULL,
                    fired INTEGER NOT NULL DEFAULT 0
                )
                """
            )

    def _load_pending(self) -> None:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, label, fire_at FROM reminders WHERE fired = 0 ORDER BY id"
            ).fetchall()
        if rows:
            self._next_id = max(int(row[0]) for row in rows) + 1
        now_unix = self._wall()
        for rid, label, fire_at in rows:
            remaining = float(fire_at) - now_unix
            duration = max(1, int(remaining)) if remaining > 0 else 1
            ends_at = self._clock() + max(0.05, remaining)
            entry = ActiveTimer(
                timer_id=int(rid),
                label=str(label),
                duration_seconds=duration,
                ends_at=ends_at,
                fire_at_unix=float(fire_at),
            )
            self._timers[entry.timer_id] = entry
        if self._on_trigger is not None:
            self._arm_loaded()

    def _arm_loaded(self) -> None:
        now = self._clock()
        with self._lock:
            items = list(self._timers.values())
        for entry in items:
            if entry.handle is None:
                self._arm(entry, max(0.05, entry.ends_at - now))

    def set_callback(self, callback: Callable[[str], None]) -> None:
        self._on_trigger = callback
        self._arm_loaded()

    def _arm(self, entry: ActiveTimer, delay: float) -> None:
        handle = threading.Timer(max(0.05, delay), self._fire, args=(entry.timer_id,))
        handle.daemon = True
        entry.handle = handle
        handle.start()

    def add_timer(self, seconds: int, label: str = "Timer") -> ActiveTimer:
        delay = max(1, int(seconds))
        fire_at = self._wall() + delay
        with self._lock:
            if self._db_path is not None:
                with self._connect() as conn:
                    cur = conn.execute(
                        "INSERT INTO reminders (label, fire_at, created_at, fired) VALUES (?, ?, ?, 0)",
                        (label, fire_at, self._wall()),
                    )
                    tid = int(cur.lastrowid)
                self._next_id = max(self._next_id, tid + 1)
            else:
                tid = self._next_id
                self._next_id += 1
            entry = ActiveTimer(
                timer_id=tid,
                label=label,
                duration_seconds=delay,
                ends_at=self._clock() + delay,
                fire_at_unix=fire_at,
            )
            self._timers[tid] = entry
        self._arm(entry, delay)
        return entry

    def _mark_fired(self, timer_id: int) -> None:
        if self._db_path is None:
            return
        with self._connect() as conn:
            conn.execute("UPDATE reminders SET fired = 1 WHERE id = ?", (timer_id,))

    def _fire(self, timer_id: int) -> None:
        with self._lock:
            entry = self._timers.pop(timer_id, None)
        if entry is None:
            return
        self._mark_fired(timer_id)
        missed = bool(
            entry.fire_at_unix is not None and entry.fire_at_unix < self._wall() - 15
        )
        prefix = "Missed reminder" if missed else "Alert"
        message = f"{prefix}: {entry.label} complete."
        try:
            self._toaster("ORION", message)
        except Exception:
            pass
        if self._on_trigger is not None:
            self._on_trigger(message)

    def due_today_summary(self, now: Optional[datetime] = None) -> str:
        """Pending reminders whose fire time falls on the local calendar day of `now`."""
        current = now or self._now()
        start = current.replace(hour=0, minute=0, second=0, microsecond=0)
        end = start + timedelta(days=1)
        start_ts = start.timestamp()
        end_ts = end.timestamp()
        with self._lock:
            items = list(self._timers.values())
        due = []
        for item in items:
            fire_at = item.fire_at_unix
            if fire_at is None:
                continue
            if start_ts <= fire_at < end_ts:
                when = datetime.fromtimestamp(fire_at).strftime("%H:%M")
                due.append(f"#{item.timer_id} {item.label} ({when})")
        if not due:
            return "No reminders due today."
        return "Reminders due today: " + "; ".join(due) + "."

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
            hours, mins = divmod(mins, 60)
            if hours:
                remain = f"{hours}h {mins}m"
            else:
                remain = f"{mins}m {secs}s"
            lines.append(f"#{item.timer_id} {item.label}: {remain} remaining")
        return "Active timers:\n" + "\n".join(lines)

    def cancel_all(self) -> str:
        with self._lock:
            count = len(self._timers)
            ids = list(self._timers.keys())
            for item in self._timers.values():
                if item.handle is not None and hasattr(item.handle, "cancel"):
                    item.handle.cancel()
            self._timers.clear()
        if self._db_path is not None and ids:
            with self._connect() as conn:
                conn.executemany(
                    "UPDATE reminders SET fired = 1 WHERE id = ?",
                    [(tid,) for tid in ids],
                )
        return f"Cancelled {count} timer(s)." if count else "No active timers to cancel."

    def handle_query(self, query: str) -> Optional[str]:
        lower = query.strip().lower()
        if lower in ("list timers", "show timers", "active timers", "timers", "list reminders"):
            return self.list_timers()
        if lower in (
            "cancel timers",
            "cancel all timers",
            "stop timers",
            "cancel reminders",
        ):
            return self.cancel_all()

        parsed = parse_timer_request(query, now=self._now())
        if parsed is None:
            return None
        seconds, label = parsed
        entry = self.add_timer(seconds, label)
        when = self._now() + timedelta(seconds=entry.duration_seconds)
        when_str = when.strftime("%a %H:%M")
        if seconds >= 3600:
            dur_str = f"{seconds // 3600} hour(s)"
        elif seconds >= 60 and seconds % 60 == 0:
            dur_str = f"{seconds // 60} minute(s)"
        else:
            dur_str = f"{seconds} second(s)"
        return f"Timer #{entry.timer_id} set for {dur_str} ({label}) — {when_str}."
