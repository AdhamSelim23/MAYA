"""Session owner token prevents cross-browser access."""

from __future__ import annotations

import pytest

from maya.conductor.api import sessions
from maya.safe_errors import SessionNotFoundError


def test_assert_session_owner_rejects_wrong_token() -> None:
    session_id = "sess-owner-test"
    sessions._SESSIONS[session_id] = sessions.ConductorSession(
        session_id=session_id,
        state=sessions._placeholder_state(session_id, "q"),
        progress=sessions._initial_progress(),
        owner_token="correct-owner-token",
    )
    try:
        sessions.assert_session_owner(session_id, "correct-owner-token")
        with pytest.raises(PermissionError):
            sessions.assert_session_owner(session_id, "other-browser")
        with pytest.raises(PermissionError):
            sessions.assert_session_owner(session_id, None)
    finally:
        sessions._SESSIONS.pop(session_id, None)


def test_assert_session_owner_unknown_session_is_denied() -> None:
    with pytest.raises(SessionNotFoundError):
        sessions.assert_session_owner("does-not-exist", None)
