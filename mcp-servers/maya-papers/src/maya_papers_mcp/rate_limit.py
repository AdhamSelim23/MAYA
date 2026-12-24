"""
Rate limiting for arXiv API (recommended >= 3s between requests).

Uses a cross-process lock file with **wall-clock** timestamps so parallel
Maya Searcher nodes (separate MCP stdio processes) do not hammer arXiv.
"""

from __future__ import annotations

import os
import tempfile
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from maya_papers_mcp.config import (
    get_arxiv_min_interval_sec,
    get_semantic_scholar_min_interval_sec,
)

_LOCK_PATH = Path(
    os.environ.get(
        "MAYA_ARXIV_LOCK_PATH",
        str(Path(tempfile.gettempdir()) / "maya_arxiv_rate.lock"),
    )
)


class ArxivRateLimiter:
    """Serialize arXiv HTTP calls with a minimum interval (in-process fallback)."""

    def __init__(self, min_interval_sec: float | None = None) -> None:
        self._min_interval = (
            min_interval_sec if min_interval_sec is not None else get_arxiv_min_interval_sec()
        )
        self._lock = threading.Lock()
        self._next_allowed = 0.0  # wall clock

    def wait_turn(self) -> None:
        with self._lock:
            now = time.time()
            if now < self._next_allowed:
                time.sleep(self._next_allowed - now)
                now = time.time()
            self._next_allowed = now + self._min_interval

    @contextmanager
    def hold_slot(self) -> Iterator[None]:
        """Reserve interval and keep the lock until the HTTP call finishes."""

        with self._lock:
            now = time.time()
            if now < self._next_allowed:
                time.sleep(self._next_allowed - now)
                now = time.time()
            self._next_allowed = now + self._min_interval
            yield


_ARXIV_LIMITER = ArxivRateLimiter()


def _acquire_file_lock() -> int | None:
    """Return an open file handle with an exclusive lock, or None if unavailable."""

    _LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
    handle = open(_LOCK_PATH, "a+b")
    try:
        if os.name == "nt":
            import msvcrt

            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl

            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        return handle
    except OSError:
        handle.close()
        return None


def _release_file_lock(handle: int | None) -> None:
    if handle is None:
        return
    try:
        if os.name == "nt":
            import msvcrt

            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    except OSError:
        pass
    finally:
        handle.close()


def _read_next_allowed(handle) -> float:
    handle.seek(0)
    raw = handle.read().strip()
    if not raw:
        return 0.0
    try:
        return float(raw)
    except ValueError:
        return 0.0


def _write_next_allowed(handle, when: float) -> None:
    handle.seek(0)
    handle.truncate()
    handle.write(f"{when:.6f}".encode())
    handle.flush()


def bump_arxiv_cooldown(extra_sec: float) -> None:
    """
    Push back the global next-allowed time after HTTP 429 / 503.

    Other processes see the penalty when they acquire the lock file.
    """

    if extra_sec <= 0:
        return
    penalized = time.time() + extra_sec
    handle = _acquire_file_lock()
    if handle is None:
        time.sleep(extra_sec)
        return
    try:
        current = _read_next_allowed(handle)
        _write_next_allowed(handle, max(current, penalized))
    finally:
        _release_file_lock(handle)


@contextmanager
def arxiv_rate_slot() -> Iterator[None]:
    """
    Reserve one arXiv request slot (cross-process when lock file works).

    Writes the wall-clock time when the *next* caller may proceed, then
    yields so the HTTP request runs after the slot is reserved.
    """

    interval = get_arxiv_min_interval_sec()
    handle = _acquire_file_lock()
    if handle is None:
        with _ARXIV_LIMITER.hold_slot():
            yield
        return

    try:
        next_allowed = _read_next_allowed(handle)
        now = time.time()
        if now < next_allowed:
            time.sleep(next_allowed - now)
            now = time.time()
        _write_next_allowed(handle, now + interval)
        yield
    finally:
        _release_file_lock(handle)


def wait_for_arxiv() -> None:
    """Block until this process may call arXiv (shared across MCP subprocesses)."""

    with arxiv_rate_slot():
        return


_S2_LOCK_PATH = Path(
    os.environ.get(
        "MAYA_S2_LOCK_PATH",
        str(Path(tempfile.gettempdir()) / "maya_s2_rate.lock"),
    )
)

_S2_LIMITER = ArxivRateLimiter(min_interval_sec=get_semantic_scholar_min_interval_sec())


def bump_semantic_scholar_cooldown(extra_sec: float) -> None:
    """Push back global S2 next-allowed time after HTTP 429."""

    if extra_sec <= 0:
        return
    penalized = time.time() + extra_sec
    handle = _acquire_file_lock_for(_S2_LOCK_PATH)
    if handle is None:
        time.sleep(extra_sec)
        return
    try:
        current = _read_next_allowed(handle)
        _write_next_allowed(handle, max(current, penalized))
    finally:
        _release_file_lock(handle)


def _acquire_file_lock_for(lock_path: Path) -> int | None:
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    handle = open(lock_path, "a+b")
    try:
        if os.name == "nt":
            import msvcrt

            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl

            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        return handle
    except OSError:
        handle.close()
        return None


@contextmanager
def semantic_scholar_rate_slot(max_wait: float | None = None) -> Iterator[None]:
    """
    Reserve one Semantic Scholar request slot (cross-process when lock works).

    With ``max_wait``, raises ``TimeoutError`` instead of waiting out a longer cooldown.
    """

    interval = get_semantic_scholar_min_interval_sec()
    handle = _acquire_file_lock_for(_S2_LOCK_PATH)
    if handle is None:
        _S2_LIMITER._min_interval = get_semantic_scholar_min_interval_sec()
        with _S2_LIMITER.hold_slot():
            yield
        return

    try:
        next_allowed = _read_next_allowed(handle)
        now = time.time()
        if max_wait is not None and next_allowed - now > max(max_wait, interval):
            raise TimeoutError("Semantic Scholar is rate limited; skipped.")
        if now < next_allowed:
            time.sleep(next_allowed - now)
            now = time.time()
        _write_next_allowed(handle, now + interval)
        yield
    finally:
        _release_file_lock(handle)
