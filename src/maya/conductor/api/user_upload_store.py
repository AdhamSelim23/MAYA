"""
Per-session storage for user-uploaded PDFs at G3.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from maya.teams.research.schemas.types import ScoredPaper
from maya.teams.results.schemas.types import FullPaperDocument

_PROJECT_ROOT = Path(__file__).resolve().parents[4]
_UPLOAD_ROOT = _PROJECT_ROOT / "data" / "user_uploads"


@dataclass
class StoredUserUpload:
    """One uploaded PDF tied to a conductor session."""

    candidate_id: str
    scored_paper: ScoredPaper
    document: FullPaperDocument
    pdf_path: Path


def session_upload_dir(session_id: str) -> Path:
    safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in session_id)
    return _UPLOAD_ROOT / safe


def save_upload(
    session_id: str,
    candidate_id: str,
    pdf_bytes: bytes,
) -> Path:
    """Write PDF bytes to disk; return path."""

    dest_dir = session_upload_dir(session_id)
    dest_dir.mkdir(parents=True, exist_ok=True)
    path = dest_dir / f"{candidate_id}.pdf"
    path.write_bytes(pdf_bytes)
    return path


def load_upload_pdf(session_id: str, candidate_id: str) -> bytes | None:
    path = session_upload_dir(session_id) / f"{candidate_id}.pdf"
    if path.is_file():
        return path.read_bytes()
    return None
