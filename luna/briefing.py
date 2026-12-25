"""Local morning digest: clock schedule, compose helpers, TTS/HUD/toast delivery."""

from __future__ import annotations

from datetime import datetime, date, timedelta
from pathlib import Path
import re
import sqlite3
import threading
from typing import Callable, Optional

from luna.notify import show_windows_toast


_HHMM = re.compile(r"^(\d{1,2}):(\d{2})$")
_OFF = frozenset({"off", "none", "disable", "disabled", "0", "false", "no"})


def parse_briefing_at(raw: Optional[str]) -> Optional[tuple[int, int]]:
    """Parse `HH:MM` (24h). Empty / off / invalid returns None (digest disabled)."""
    text = (raw or "").strip()
    if not text or text.lower() in _OFF:
        return None
    match = _HHMM.match(text)
    if not match:
        return None
    hour, minute = int(match.group(1)), int(match.group(2))
    if hour > 23 or minute > 59:
        return None
    return hour, minute


def format_briefing_at(hour: int, minute: int) -> str:
    return f"{hour:02d}:{minute:02d}"


def should_fire_briefing(
    now: datetime, hour: int, minute: int, last_fired_date: Optional[date]
) -> bool:
    """True once per local day at or after the configured clock time."""
    if last_fired_date == now.date():
        return False
    target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    return now >= target


def next_briefing_at(
    now: datetime,
    hour: int,
    minute: int,
    last_fired_date: Optional[date] = None,
) -> datetime:
    """Wall-clock datetime of the next digest (today, immediate catch-up, or tomorrow)."""
    today_target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if last_fired_date == now.date():
        return today_target + timedelta(days=1)
    if now < today_target:
        return today_target
    return now


def greeting_for_hour(hour: int) -> str:
    if hour < 12:
        return "Good morning."
    if hour < 17:
        return "Good afternoon."
    return "Good evening."


class MorningDigest:
    """Fires a local briefing at `hour:minute` while LUNA is running."""

    def __init__(
        self,
        compose: Callable[[], str],
        hour: int = 7,
        minute: int = 30,
        enabled: bool = True,
        db_path: Optional[Path] = None,
        now_fn: Callable[[], datetime] = datetime.now,
        toaster: Optional[Callable[[str, str], bool]] = None,
        on_fire: Optional[Callable[[str], None]] = None,
    ) -> None:
        self._compose = compose
        self.hour = hour
        self.minute = minute
        self.enabled = enabled
        self._db_path = Path(db_path) if db_path else None
        self._now = now_fn
        self._toaster = toaster if toaster is not None else show_windows_toast
        self._on_fire = on_fire
        self._memory_day: Optional[date] = None
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()
        if self._db_path is not None:
            self._init_db()

    def set_callback(self, callback: Callable[[str], None]) -> None:
        self._on_fire = callback

    def start(self) -> None:
        if not self.enabled:
            return
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._stop.clear()
            self._thread = threading.Thread(target=self._run, name="luna-morning-digest", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        thread = self._thread
        if thread is not None and thread.is_alive():
            thread.join(timeout=2.0)

    def maybe_catch_up(self) -> bool:
        """Deliver today's digest if the clock time has passed and it has not fired yet."""
        if not self.enabled:
            return False
        now = self._now()
        if not should_fire_briefing(now, self.hour, self.minute, self.last_fired_date()):
            return False
        self._deliver()
        return True

    def last_fired_date(self) -> Optional[date]:
        if self._db_path is None:
            return self._memory_day
        with self._connect() as conn:
            row = conn.execute(
                "SELECT day FROM morning_digest ORDER BY day DESC LIMIT 1"
            ).fetchone()
        if row is None:
            return None
        try:
            return date.fromisoformat(str(row[0]))
        except ValueError:
            return None

    def _connect(self) -> sqlite3.Connection:
        assert self._db_path is not None
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        return sqlite3.connect(self._db_path)

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS morning_digest (
                    day TEXT PRIMARY KEY,
                    fired_at REAL NOT NULL
                )
                """
            )

    def _mark_fired(self, day: date, fired_at: datetime) -> None:
        self._memory_day = day
        if self._db_path is None:
            return
        with self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO morning_digest (day, fired_at) VALUES (?, ?)",
                (day.isoformat(), fired_at.timestamp()),
            )

    def _deliver(self) -> None:
        now = self._now()
        try:
            text = (self._compose() or "").strip()
        except Exception:
            text = greeting_for_hour(now.hour) + " Briefing unavailable."
        if not text:
            return
        try:
            self._toaster("ORION", text)
        except Exception:
            pass
        callback = self._on_fire
        if callback is not None:
            try:
                callback(text)
            except Exception:
                pass
        self._mark_fired(now.date(), now)

    def _run(self) -> None:
        while not self._stop.is_set():
            now = self._now()
            last = self.last_fired_date()
            if should_fire_briefing(now, self.hour, self.minute, last):
                self._deliver()
                continue
            nxt = next_briefing_at(now, self.hour, self.minute, last)
            delay = max(0.05, (nxt - now).total_seconds())
            self._stop.wait(delay)
