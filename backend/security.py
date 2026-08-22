from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass
from threading import Lock
import ipaddress
import os
import time

from fastapi import HTTPException, Request


@dataclass(frozen=True)
class RatePolicy:
    requests: int
    window_seconds: int


POLICIES = {
    "project": RatePolicy(20, 3600),
    "upload": RatePolicy(12, 600),
    "geocode": RatePolicy(20, 600),
    "open_data": RatePolicy(8, 600),
    "execution": RatePolicy(12, 600),
    "ai": RatePolicy(30, 600),
}


class InMemoryRateLimiter:
    """A bounded single-instance limiter for the anonymous research service."""

    def __init__(self) -> None:
        self._events: dict[tuple[str, str], deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def enforce(self, key: str, bucket: str) -> None:
        policy = POLICIES[bucket]
        now = time.monotonic()
        cutoff = now - policy.window_seconds
        lookup = (bucket, key)
        with self._lock:
            events = self._events[lookup]
            while events and events[0] <= cutoff:
                events.popleft()
            if len(events) >= policy.requests:
                retry_after = max(1, int(events[0] + policy.window_seconds - now))
                raise HTTPException(
                    status_code=429,
                    detail="Request limit reached for this public research service. Please try again later.",
                    headers={"Retry-After": str(retry_after)},
                )
            events.append(now)


RATE_LIMITER = InMemoryRateLimiter()


def client_identifier(request: Request) -> str:
    # Uvicorn/Starlette normalizes request.client when the immediate proxy is
    # included in FORWARDED_ALLOW_IPS. Do not read X-Forwarded-For directly:
    # a client could otherwise choose its own rate-limit identity.
    candidate = request.client.host if request.client else "unknown"
    try:
        return str(ipaddress.ip_address(candidate))
    except ValueError:
        return "unknown"


def enforce_rate_limit(request: Request, bucket: str) -> None:
    RATE_LIMITER.enforce(client_identifier(request), bucket)


def project_token(request: Request) -> str | None:
    return request.headers.get("x-project-token")


def allowed_hosts() -> list[str]:
    raw = os.getenv("ALLOWED_HOSTS", "*")
    hosts = [item.strip() for item in raw.split(",") if item.strip()]
    return hosts or ["*"]
