"""Cross-process arXiv rate limiter (wall-clock slot file)."""

from __future__ import annotations

import time
from pathlib import Path

import pytest

from maya_papers_mcp import rate_limit as rl
from maya_papers_mcp.config import get_arxiv_min_interval_sec


@pytest.fixture()
def isolated_lock(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    lock = tmp_path / "arxiv.lock"
    monkeypatch.setattr(rl, "_LOCK_PATH", lock)
    return lock


def test_arxiv_rate_slot_uses_wall_clock_gap(isolated_lock: Path) -> None:
    t0 = time.time()
    with rl.arxiv_rate_slot():
        pass
    with rl.arxiv_rate_slot():
        pass
    elapsed = time.time() - t0
    assert elapsed >= get_arxiv_min_interval_sec() * 0.9


def test_bump_arxiv_cooldown_delays_next_slot(
    isolated_lock: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "maya_papers_mcp.config.get_arxiv_min_interval_sec", lambda: 0.5
    )
    with rl.arxiv_rate_slot():
        pass
    rl.bump_arxiv_cooldown(2.0)
    t0 = time.time()
    with rl.arxiv_rate_slot():
        pass
    assert time.time() - t0 >= 1.5
