"""In-memory, session-tied confirmation for sensitive tool actions."""

from __future__ import annotations

from dataclasses import dataclass, field
import secrets
import threading
import time
from typing import Any, Callable, Mapping, Optional


SECRET_FIELD_NAMES = {
    "pin",
    "password",
    "secret",
    "secrets",
    "token",
    "api_key",
    "api_keys",
    "credential",
    "credentials",
    "key",
}

ACTION_LABELS = {
    "open_application": "Open application",
    "lock_workstation": "Lock workstation",
    "shutdown_system": "Shut down this PC",
    "restart_system": "Restart this PC",
    "coding_mode": "Start coding mode",
    "write_office_document": "Write Office file",
    "prepare_office_document": "Prepare Office write",
}

DEFAULT_TIMEOUT_SECONDS = 45.0


def sanitize_details(arguments: Optional[Mapping[str, Any]]) -> dict[str, Any]:
    """Public confirmation details. Never include PIN or credential values."""
    clean: dict[str, Any] = {}
    if not arguments:
        return clean
    for key, value in arguments.items():
        name = str(key).strip().lower()
        if name in SECRET_FIELD_NAMES:
            continue
        if isinstance(value, str):
            text = value.strip()
            if len(text) > 80:
                text = text[:77] + "..."
            clean[str(key)] = text
        elif isinstance(value, (int, float, bool)):
            clean[str(key)] = value
        elif value is None:
            continue
        else:
            clean[str(key)] = type(value).__name__
    return clean


@dataclass
class PendingConfirmation:
    id: str
    session_id: str
    action: str
    summary: str
    details: dict[str, Any]
    created_at: float
    expires_at: float
    runner: Callable[[], str]
    arguments: dict[str, Any] = field(default_factory=dict)

    def public_dict(self, *, now: float | None = None) -> dict[str, Any]:
        current = time.time() if now is None else now
        remaining = max(0, int(round(self.expires_at - current)))
        return {
            "id": self.id,
            "session_id": self.session_id,
            "action": self.action,
            "label": ACTION_LABELS.get(self.action, self.action.replace("_", " ")),
            "summary": self.summary,
            "details": dict(self.details),
            "expires_in": remaining,
        }


class ConfirmationError(ValueError):
    """Raised when a confirmation cannot be decided."""


class ConfirmationGate:
    """One pending sensitive action per session. Callables stay in memory only."""

    def __init__(
        self,
        *,
        session_id: Optional[str] = None,
        timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
        now_fn: Callable[[], float] = time.time,
    ) -> None:
        self.session_id = session_id or secrets.token_hex(8)
        self.timeout_seconds = max(5.0, float(timeout_seconds))
        self._now = now_fn
        self._lock = threading.Lock()
        self._pending: Optional[PendingConfirmation] = None

    def expire_stale(self) -> Optional[PendingConfirmation]:
        with self._lock:
            pending = self._pending
            if pending is None:
                return None
            if self._now() >= pending.expires_at:
                self._pending = None
                return pending
            return None

    def current_public(self) -> Optional[dict[str, Any]]:
        expired = self.expire_stale()
        if expired is not None:
            return None
        with self._lock:
            if self._pending is None:
                return None
            return self._pending.public_dict(now=self._now())

    def create(
        self,
        *,
        action: str,
        runner: Callable[[], str],
        arguments: Optional[Mapping[str, Any]] = None,
        summary: Optional[str] = None,
    ) -> tuple[dict[str, Any], Optional[PendingConfirmation]]:
        details = sanitize_details(arguments)
        label = ACTION_LABELS.get(action, action.replace("_", " "))
        text = (summary or "").strip() or f"{label} requires confirmation."
        pending = PendingConfirmation(
            id=secrets.token_hex(8),
            session_id=self.session_id,
            action=action,
            summary=text,
            details=details,
            created_at=self._now(),
            expires_at=self._now() + self.timeout_seconds,
            runner=runner,
            arguments=dict(arguments or {}),
        )
        with self._lock:
            replaced = self._pending
            self._pending = pending
        return pending.public_dict(now=self._now()), replaced

    def confirm(self, confirmation_id: str, session_id: Optional[str] = None) -> PendingConfirmation:
        return self._take(confirmation_id, session_id, allow_expire=True)

    def cancel(self, confirmation_id: str, session_id: Optional[str] = None) -> PendingConfirmation:
        return self._take(confirmation_id, session_id, allow_expire=True)

    def _take(
        self,
        confirmation_id: str,
        session_id: Optional[str],
        *,
        allow_expire: bool,
    ) -> PendingConfirmation:
        wanted = (confirmation_id or "").strip()
        with self._lock:
            pending = self._pending
            if pending is None:
                raise ConfirmationError("No pending action to confirm.")
            if wanted and pending.id != wanted:
                raise ConfirmationError("That confirmation is no longer active.")
            if session_id and session_id != pending.session_id:
                raise ConfirmationError("Confirmation does not match this session.")
            if allow_expire and self._now() >= pending.expires_at:
                self._pending = None
                raise ConfirmationError("Confirmation expired. The action was not run.")
            self._pending = None
            return pending
