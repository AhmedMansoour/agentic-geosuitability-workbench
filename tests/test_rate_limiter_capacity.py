import pytest
from fastapi import HTTPException
from backend import security


def test_active_keys_not_evicted_and_expired_keys_reclaimed(monkeypatch):
    now = [0.0]
    monkeypatch.setattr(security.time, "monotonic", lambda: now[0])
    limiter = security.InMemoryRateLimiter(max_keys=2)
    for _ in range(security.POLICIES["ai"].requests):
        limiter.enforce("first", "ai")
    limiter.enforce("second", "ai")
    with pytest.raises(HTTPException) as exc:
        limiter.enforce("third", "ai")
    assert exc.value.status_code == 503
    assert len(limiter._events) == 2
    with pytest.raises(HTTPException) as exc:
        limiter.enforce("first", "ai")
    assert exc.value.status_code == 429
    now[0] = 601
    limiter.enforce("third", "ai")
    assert set(limiter._events) == {("ai", "third")}


def test_sweep_respects_different_policy_windows(monkeypatch):
    now = [0.0]
    monkeypatch.setattr(security.time, "monotonic", lambda: now[0])
    limiter = security.InMemoryRateLimiter(max_keys=3)
    limiter.enforce("one", "project")
    limiter.enforce("two", "ai")
    now[0] = 601
    limiter.enforce("three", "ai")
    assert ("project", "one") in limiter._events
    assert ("ai", "two") not in limiter._events
