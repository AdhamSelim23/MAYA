"""Shared fixtures: provider tests never reach the network."""

from __future__ import annotations

import socket

import pytest


@pytest.fixture(autouse=True)
def _no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fail fast instead of calling live providers (slow, flaky and rate limited)."""

    def refuse(*_args: object, **_kwargs: object):
        raise socket.gaierror("network access is disabled in tests")

    monkeypatch.setattr(socket, "getaddrinfo", refuse)
