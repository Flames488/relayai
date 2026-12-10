from __future__ import annotations

import time
from collections import defaultdict, deque
from threading import Lock


class LoginRateLimiter:
    """In-memory sliding-window login throttle for Phase 1."""

    def __init__(self) -> None:
        self._failures: dict[str, deque[float]] = defaultdict(deque)
        self._locked_until: dict[str, float] = {}
        self._lock = Lock()

    def check_allowed(self, key: str, now: float | None = None) -> tuple[bool, int]:
        ts = time.monotonic() if now is None else now
        with self._lock:
            locked_until = self._locked_until.get(key, 0.0)
            if locked_until > ts:
                return False, max(1, int(locked_until - ts))
            if key in self._locked_until:
                del self._locked_until[key]
            return True, 0

    def record_failure(
        self,
        key: str,
        max_attempts: int,
        window_seconds: int,
        lockout_seconds: int,
        now: float | None = None,
    ) -> int:
        ts = time.monotonic() if now is None else now
        with self._lock:
            bucket = self._failures[key]
            cutoff = ts - window_seconds
            while bucket and bucket[0] < cutoff:
                bucket.popleft()
            bucket.append(ts)
            if len(bucket) >= max_attempts:
                self._locked_until[key] = ts + lockout_seconds
                bucket.clear()
                return lockout_seconds
            return 0

    def record_success(self, key: str) -> None:
        with self._lock:
            self._failures.pop(key, None)
            self._locked_until.pop(key, None)

    def reset(self) -> None:
        with self._lock:
            self._failures.clear()
            self._locked_until.clear()


class RequestRateLimiter:
    """In-memory sliding-window limiter for general API traffic."""

    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def check(
        self,
        key: str,
        *,
        limit: int,
        window_seconds: int = 60,
        now: float | None = None,
    ) -> tuple[bool, int]:
        ts = time.monotonic() if now is None else now
        cutoff = ts - window_seconds
        with self._lock:
            bucket = self._hits[key]
            while bucket and bucket[0] < cutoff:
                bucket.popleft()
            if len(bucket) >= limit:
                retry_after = max(1, int(window_seconds - (ts - bucket[0])))
                return False, retry_after
            bucket.append(ts)
            return True, 0

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


login_rate_limiter = LoginRateLimiter()
api_rate_limiter = RequestRateLimiter()
