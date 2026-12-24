"""
Per-session storage for user-uploaded PDFs at G3.

Files live only as long as the run that uses them: they are removed when it ends
or expires, and anything left behind by a crash is wiped at startup.
"""

from __future__ import annotations

import hashlib
import logging
import re
import shutil
from dataclasses import dataclass
from pathlib import Path

from maya.teams.research.schemas.types import ScoredPaper
from maya.teams.results.schemas.types import FullPaperDocument

logger = logging.getLogger("maya.uploads")

_PROJECT_ROOT = Path(__file__).resolve().parents[4]
_UPLOAD_ROOT = _PROJECT_ROOT / "data" / "user_uploads"
_UPLOAD_ID_RE = re.compile(r"upload_[0-9a-f]{12}\Z")


@dataclass
class StoredUserUpload:
    """One uploaded PDF tied to a conductor session."""

    candidate_id: str
    scored_paper: ScoredPaper
    document: FullPaperDocument
    pdf_path: Path


def session_upload_dir(session_id: str) -> Path:
    """Directory for one session (hashed, so ids can not collide or traverse)."""

    return _UPLOAD_ROOT / hashlib.sha256(session_id.encode("utf-8")).hexdigest()[:32]


def save_upload(
    session_id: str,
    candidate_id: str,
    pdf_bytes: bytes,
) -> Path:
    """Write PDF bytes to disk; return path."""

    if not _UPLOAD_ID_RE.match(candidate_id):
        raise ValueError("unexpected upload id")
    dest_dir = session_upload_dir(session_id)
    dest_dir.mkdir(parents=True, exist_ok=True)
    path = dest_dir / f"{candidate_id}.pdf"
    path.write_bytes(pdf_bytes)
    return path


def delete_session_uploads(session_id: str) -> None:
    """Remove every PDF stored for one session."""

    _remove_tree(session_upload_dir(session_id))


def wipe_all_uploads() -> None:
    """Remove uploads left by an earlier process (sessions do not survive it)."""

    if not _UPLOAD_ROOT.is_dir():
        return
    for child in _UPLOAD_ROOT.iterdir():
        if child.is_dir() and not child.is_symlink():
            _remove_tree(child)
        else:
            child.unlink(missing_ok=True)


def _remove_tree(path: Path) -> None:
    shutil.rmtree(path, ignore_errors=True)
    if path.exists():
        logger.warning("could not remove an upload directory; it will be retried at startup")
