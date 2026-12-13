"""A simple per-IP rate limit for the search page and the JSON API.

Each client address gets a token bucket that holds ``per_minute`` tokens
and refills at ``per_minute`` a minute, so a person clicking around never
notices it while a script hammering /search or /api is slowed to that rate.
State is per process and in memory, which is enough for one Render
instance.

Render's proxy adds the address it saw as the last X-Forwarded-For entry,
so that entry is used: earlier entries come from the client and can be
forged. Without the header (local runs, tests) the socket address is used.
"""
from __future__ import annotations

import math
import threading
import time
from typing import Callable, Optional

from starlette.requests import Request

LIMITED_PREFIXES = ("/search", "/api/")
_IDLE_S = 600  # forget an address after ten quiet minutes


def client_address(request: Request) -> str:
    """The address the nearest proxy saw, or the socket address."""
    forwarded = request.headers.get("x-forwarded-for", "")
    hops = [h.strip() for h in forwarded.split(",") if h.strip()]
    if hops:
        return hops[-1]
    return request.client.host if request.client else "unknown"


def is_limited_path(path: str) -> bool:
    """True for /search and /api/* (pages and static files are not limited)."""
    return path == "/search" or path.startswith(LIMITED_PREFIXES[1])


class RateLimiter:
    """Token bucket per client address."""

    def __init__(self, per_minute: int, clock: Callable[[], float] = time.monotonic) -> None:
        self.per_minute = per_minute
        self._clock = clock
        self._buckets: dict[str, tuple[float, float]] = {}
        self._lock = threading.Lock()
        self._last_sweep = clock()

    def reset(self) -> None:
        """Forget every address."""
        with self._lock:
            self._buckets.clear()

    def check(self, address: str) -> Optional[int]:
        """Take one token for *address*.

        Returns None when the request may go ahead, otherwise the number of
        seconds until a token is free (for Retry-After).
        """
        if self.per_minute <= 0:
            return None
        rate = self.per_minute / 60.0
        now = self._clock()
        with self._lock:
            self._sweep(now)
            tokens, last = self._buckets.get(address, (float(self.per_minute), now))
            tokens = min(float(self.per_minute), tokens + (now - last) * rate)
            if tokens >= 1.0:
                self._buckets[address] = (tokens - 1.0, now)
                return None
            self._buckets[address] = (tokens, now)
            return max(1, math.ceil((1.0 - tokens) / rate))

    def _sweep(self, now: float) -> None:
        """Drop buckets idle long enough to be full again (bounded memory)."""
        if now - self._last_sweep < _IDLE_S:
            return
        self._last_sweep = now
        stale = [a for a, (_, last) in self._buckets.items() if now - last > _IDLE_S]
        for address in stale:
            del self._buckets[address]
