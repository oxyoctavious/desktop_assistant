"""Voice/text PIN authentication with expiry and attempt limiting."""

from dataclasses import dataclass
import hmac
import time
from typing import Callable, Optional


@dataclass(frozen=True)
class AuthResult:
    """Result of handling an authentication command."""

    handled: bool
    granted: bool
    message: str


class AuthManager:
    """Manages session authentication for sensitive system commands."""

    def __init__(
        self,
        pin: Optional[str],
        timeout_seconds: int = 300,
        max_attempts: int = 3,
        lockout_seconds: int = 60,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._pin = pin.strip().lower() if pin and pin.strip() else None
        self._timeout_seconds = timeout_seconds
        self._max_attempts = max_attempts
        self._lockout_seconds = lockout_seconds
        self._clock = clock

        self._authenticated_at: Optional[float] = None
        self._failed_attempts: int = 0
        self._locked_until: Optional[float] = None

    @property
    def has_pin_configured(self) -> bool:
        return self._pin is not None

    @property
    def is_authenticated(self) -> bool:
        if self._authenticated_at is None:
            return False
        if (self._clock() - self._authenticated_at) > self._timeout_seconds:
            self._authenticated_at = None
            return False
        return True

    def reset(self) -> str:
        self._authenticated_at = None
        return "Access revoked."

    def status_message(self) -> str:
        if self.is_authenticated:
            return "You are currently authenticated."
        return "You are not authenticated."

    def verify_pin(self, candidate: str) -> AuthResult:
        if not self._pin:
            return AuthResult(
                handled=True,
                granted=False,
                message="Voice PIN is not configured in .env.",
            )

        now = self._clock()
        if self._locked_until is not None and now < self._locked_until:
            remaining = int(self._locked_until - now) + 1
            return AuthResult(
                handled=True,
                granted=False,
                message=f"Too many failed attempts. Try again in {remaining} seconds.",
            )

        normalized = candidate.strip().lower()
        if hmac.compare_digest(normalized, self._pin):
            self._authenticated_at = now
            self._failed_attempts = 0
            self._locked_until = None
            return AuthResult(handled=True, granted=True, message="Access granted.")

        self._authenticated_at = None
        self._failed_attempts += 1
        if self._failed_attempts >= self._max_attempts:
            self._locked_until = now + self._lockout_seconds
            self._failed_attempts = 0
            return AuthResult(
                handled=True,
                granted=False,
                message=f"Incorrect PIN. Access locked for {self._lockout_seconds} seconds.",
            )

        attempts_left = self._max_attempts - self._failed_attempts
        return AuthResult(
            handled=True,
            granted=False,
            message=f"Incorrect PIN. {attempts_left} attempt(s) remaining.",
        )

    def handle_query(self, query: str) -> AuthResult:
        """Parse and execute authentication-related user queries."""
        text = query.strip().lower()

        if "reset access" in text or "reset acess" in text:
            return AuthResult(handled=True, granted=False, message=self.reset())

        if "what is my access" in text or "access status" in text:
            return AuthResult(
                handled=True,
                granted=self.is_authenticated,
                message=self.status_message(),
            )

        if text.startswith("authenticate"):
            candidate = text[len("authenticate") :].strip()
            if not candidate:
                return AuthResult(
                    handled=True,
                    granted=False,
                    message="Please provide your PIN, e.g. 'authenticate 1234'.",
                )
            return self.verify_pin(candidate)

        if self._pin and hmac.compare_digest(text, self._pin):
            return self.verify_pin(text)

        return AuthResult(handled=False, granted=self.is_authenticated, message="")
