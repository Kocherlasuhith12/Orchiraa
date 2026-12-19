"""In-memory request limits. They reset when the backend restarts."""
from collections import deque
from contextlib import contextmanager
from math import ceil
from time import monotonic

from app.core.errors import RunLimit

MAX_CLIENTS = 10_000


class RateLimit:
    """A token bucket per client: a steady rate with bursts up to one minute's allowance."""

    def __init__(self, per_minute: int, clock=monotonic):
        self.capacity = per_minute
        self.rate = per_minute / 60
        self.clock = clock
        self.buckets: dict[str, tuple[float, float]] = {}

    def check(self, client: str) -> int:
        """Spend one request. Returns 0 when allowed, otherwise the seconds to wait."""
        now = self.clock()
        tokens, last = self.buckets.get(client, (self.capacity, now))
        tokens = min(self.capacity, tokens + (now - last) * self.rate)
        if tokens < 1:
            self.buckets[client] = (tokens, now)
            return max(1, ceil((1 - tokens) / self.rate))
        if len(self.buckets) >= MAX_CLIENTS and client not in self.buckets:
            # A full bucket is the same as no entry, so dropping those loses nothing.
            self.buckets = {key: value for key, value in self.buckets.items()
                            if value[0] + (now - value[1]) * self.rate < self.capacity}
        self.buckets[client] = (tokens - 1, now)
        return 0


class SignInGuard:
    """Counts wrong tokens per client. Too many lock that client out of token checks for a while."""

    def __init__(self, attempts: int, window_seconds: int, clock=monotonic):
        self.attempts = attempts
        self.window = window_seconds
        self.clock = clock
        self.failures: dict[str, deque[float]] = {}

    def wait(self, client: str) -> int:
        """Seconds until this client may try a token again, or 0."""
        recent = self._recent(client)
        if len(recent) < self.attempts:
            return 0
        return max(1, ceil(recent[0] + self.window - self.clock()))

    def failed(self, client: str) -> None:
        if len(self.failures) >= MAX_CLIENTS and client not in self.failures:
            for key in list(self.failures):
                if not self._recent(key):
                    del self.failures[key]
        self._recent(client).append(self.clock())

    def _recent(self, client: str) -> deque[float]:
        recent = self.failures.setdefault(client, deque())
        while recent and recent[0] <= self.clock() - self.window:
            recent.popleft()
        while len(recent) > self.attempts:
            recent.popleft()
        if not recent:
            self.failures.pop(client, None)
            recent = self.failures.setdefault(client, recent)
        return recent


class VisitorQuota:
    """Model work each non-admin account may start in a rolling hour. Zero turns it off.

    Saved runs, the direct model routes and uploads all count, because each holds the one local model for a while.
    """

    WINDOW = 3600

    def __init__(self, per_hour: int, clock=monotonic):
        self.per_hour = per_hour
        self.clock = clock
        self.started: dict[str, deque[float]] = {}

    def wait(self, account: str) -> int:
        """Seconds until this account may start more work, or 0."""
        if not self.per_hour:
            return 0
        recent = self._recent(account)
        if len(recent) < self.per_hour:
            return 0
        return max(1, ceil(recent[0] + self.WINDOW - self.clock()))

    def spend(self, account: str) -> None:
        if self.per_hour:
            if len(self.started) >= MAX_CLIENTS and account not in self.started:
                self.started = {key: times for key, times in self.started.items() if self._recent(key)}
            self._recent(account).append(self.clock())

    def _recent(self, account: str) -> deque[float]:
        recent = self.started.setdefault(account, deque())
        while recent and recent[0] <= self.clock() - self.WINDOW:
            recent.popleft()
        return recent


class ModelSlots:
    """Saved runs and model routes share these slots, because they share one local model."""

    def __init__(self, size: int):
        self.size = size
        self.used = 0

    def take(self) -> None:
        if self.used >= self.size:
            raise RunLimit()
        self.used += 1

    def give_back(self) -> None:
        self.used -= 1

    @contextmanager
    def hold(self):
        self.take()
        try:
            yield
        finally:
            self.give_back()
