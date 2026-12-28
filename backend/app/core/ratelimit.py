"""A small in-memory sliding-window rate limiter.

It protects the admin login and the public booking form from bursts. The counts live in
the memory of one process, so with several workers each worker counts on its own. Put a
shared limiter (for example in Redis or at the proxy) in front when you scale out.
"""

import threading
import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request, status

from app.core.config import settings


class RateLimiter:
    def __init__(self, limit: int, window_seconds: int, scope: str):
        self.limit = limit
        self.window = window_seconds
        self.scope = scope
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def _key(self, request: Request) -> str:
        client = request.client.host if request.client else "unknown"
        return f"{self.scope}:{client}"

    def hit(self, request: Request) -> None:
        now = time.monotonic()
        key = self._key(request)
        with self._lock:
            hits = self._hits[key]
            while hits and hits[0] <= now - self.window:
                hits.popleft()
            if len(hits) >= self.limit:
                retry = int(self.window - (now - hits[0])) + 1
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail="Too many attempts. Please wait a few minutes and try again.",
                    headers={"Retry-After": str(retry)},
                )
            hits.append(now)
            if len(self._hits) > 10_000:  # drop idle keys so memory stays bounded
                for k in [k for k, v in self._hits.items() if not v]:
                    del self._hits[k]

    def forgive(self, request: Request) -> None:
        """Take back this caller's latest hit. A correct login is not an attack, and a hotel's computers share one address."""
        with self._lock:
            hits = self._hits.get(self._key(request))
            if hits:
                hits.pop()

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()

    async def __call__(self, request: Request) -> None:
        self.hit(request)


# Strict on a real server. While you develop on your own computer the limits are loose, so testing does not lock you out.
_loose = settings.environment == "development"
login_limiter = RateLimiter(limit=100 if _loose else 10, window_seconds=300, scope="login")
booking_limiter = RateLimiter(limit=200 if _loose else 10, window_seconds=3600, scope="booking")
# Choosing how to pay. Separate from booking, because one booking needs a few of these (and retries after a failed payment).
# Finding a booking by reference and email: slowed down so nobody can guess references one after another.
lookup_limiter = RateLimiter(limit=300 if _loose else 20, window_seconds=600, scope="lookup")
payment_limiter = RateLimiter(limit=500 if _loose else 60, window_seconds=3600, scope="payment")
