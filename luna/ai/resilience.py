"""Bounded retry rules for provider requests."""

from dataclasses import dataclass
from typing import Iterable, Optional


RETRYABLE_STATUS_CODES = {408, 429, 500, 502, 503, 504}


@dataclass(frozen=True)
class ProviderRetryPolicy:
    max_attempts: int = 2
    backoff_seconds: float = 0.25

    def __post_init__(self) -> None:
        if self.max_attempts < 1:
            raise ValueError("max_attempts must be at least one")
        if self.backoff_seconds < 0:
            raise ValueError("backoff_seconds cannot be negative")

    @staticmethod
    def is_retryable(exc: BaseException) -> bool:
        if isinstance(exc, (TimeoutError, ConnectionError)):
            return True

        status = getattr(exc, "status_code", None)
        if status is None:
            status = getattr(exc, "status", None)
        if status in RETRYABLE_STATUS_CODES:
            return True

        response = getattr(exc, "response", None)
        status = getattr(response, "status_code", None)
        if status in RETRYABLE_STATUS_CODES:
            return True

        text = str(exc).lower()
        return any(
            marker in text
            for marker in (
                "timeout",
                "timed out",
                "connection",
                "temporarily unavailable",
                "rate limit",
                "429",
                "502",
                "503",
                "504",
            )
        )

    def delay_for_attempt(self, attempt: int) -> float:
        if attempt <= 1:
            return 0.0
        return self.backoff_seconds * (2 ** (attempt - 2))
