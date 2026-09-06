"""In-process rate-limit counter behavior."""

from __future__ import annotations

from maya.conductor.api.rate_limit import _WindowCounter


def test_window_counter_blocks_after_limit() -> None:
    counter = _WindowCounter()
    assert counter.hit("k", limit=2, window_sec=60.0)[0] is True
    assert counter.hit("k", limit=2, window_sec=60.0)[0] is True
    allowed, remaining, retry = counter.hit("k", limit=2, window_sec=60.0)
    assert allowed is False
    assert remaining == 0
    assert retry >= 1


def test_window_counter_isolates_keys() -> None:
    counter = _WindowCounter()
    assert counter.hit("a", limit=1, window_sec=60.0)[0] is True
    assert counter.hit("b", limit=1, window_sec=60.0)[0] is True
    assert counter.hit("a", limit=1, window_sec=60.0)[0] is False
