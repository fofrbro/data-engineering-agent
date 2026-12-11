"""Bounded retry for read operations explicitly marked as transient."""

import math
from collections.abc import Callable
from dataclasses import dataclass
from typing import TypeVar

T = TypeVar("T")


@dataclass(frozen=True)
class RetryPolicy:
    max_attempts: int = 3
    timeout_seconds: float = 15.0
    initial_delay_seconds: float = 1.0

    def __post_init__(self) -> None:
        if type(self.max_attempts) is not int or self.max_attempts < 1:
            raise ValueError("max_attempts must be a positive integer")
        if not math.isfinite(self.timeout_seconds) or self.timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be finite and positive")
        if not math.isfinite(self.initial_delay_seconds) or self.initial_delay_seconds <= 0:
            raise ValueError("initial_delay_seconds must be finite and positive")


class TransientReadError(OSError):
    """A read failure eligible for retry, optionally with a minimum delay."""

    def __init__(
        self, message: str = "Transient read failure", *, retry_after_seconds: float | None = None
    ) -> None:
        if retry_after_seconds is not None and (
            not math.isfinite(retry_after_seconds) or retry_after_seconds < 0
        ):
            raise ValueError("retry_after_seconds must be finite and nonnegative")
        super().__init__(message)
        self.retry_after_seconds = retry_after_seconds


def retry_read(
    operation: Callable[[], T],
    *,
    policy: RetryPolicy,
    clock: Callable[[], float],
    sleep: Callable[[float], None],
) -> T:
    """Retry reads within a monotonic time budget.

    The budget prevents new attempts and rejects late results. The callable
    itself must enforce any timeout needed to interrupt a blocking read.
    """
    deadline = clock() + policy.timeout_seconds
    backoff = policy.initial_delay_seconds
    for attempt in range(1, policy.max_attempts + 1):
        if clock() >= deadline:
            raise TimeoutError("Read time budget exhausted before the attempt")
        try:
            result = operation()
        except TransientReadError as error:
            delay = max(backoff, error.retry_after_seconds or 0.0)
            if attempt == policy.max_attempts or delay >= deadline - clock():
                raise
            sleep(delay)
            backoff = min(backoff * 2, policy.timeout_seconds)
        else:
            if clock() >= deadline:
                raise TimeoutError("Read completed after the time budget")
            return result
    raise AssertionError("The retry loop must return or raise")
