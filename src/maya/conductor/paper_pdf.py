"""
Download open-access PDFs for the Conductor paper viewer.
"""

from __future__ import annotations

import logging
import re
import unicodedata

from maya_papers_mcp.safe_http import (
    UnsafeUrlError,
    describe_error,
    redact_text,
    redact_url,
    safe_download,
)

from maya.safe_errors import PublicError

_DEFAULT_MAX_BYTES = 25_000_000
_TIMEOUT_SEC = 90.0
_USER_AGENT = "Maya-Conductor/0.2 (academic literature tool)"

logger = logging.getLogger(__name__)


def safe_pdf_filename(title: str, candidate_id: str) -> str:
    """ASCII, filesystem- and header-safe base name for a PDF download."""

    def clean(value: str) -> str:
        ascii_text = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
        ascii_text = re.sub(r"[^A-Za-z0-9 ._()\-]+", "", ascii_text)
        return re.sub(r"\s+", "_", ascii_text).strip("._")[:120]

    return clean(title or "") or clean(candidate_id or "") or "paper"


def fetch_pdf_bytes(
    url: str,
    *,
    max_bytes: int = _DEFAULT_MAX_BYTES,
    source: str = "",
) -> bytes:
    """
    Fetch PDF bytes from ``url`` with a size cap.

    Errors carry a short category only. What the server found at the address goes to
    the log, never to the client: it could be the content of another system.
    """

    try:
        result = safe_download(
            url,
            max_bytes=max_bytes,
            timeout=_TIMEOUT_SEC,
            user_agent=_USER_AGENT,
        )
    except UnsafeUrlError as exc:
        logger.warning("PDF fetch refused (%s): %s url=%s", source, exc, redact_url(url))
        raise PublicError("This paper's link can not be downloaded.") from exc
    except Exception as exc:
        reason = describe_error(exc)
        logger.warning("PDF fetch failed (%s): %s url=%s", source, reason, redact_url(url))
        raise PublicError("The PDF could not be downloaded.") from exc

    if not result.data.startswith(b"%PDF"):
        logger.warning(
            "PDF fetch returned no PDF (%s): status=%s type=%s bytes=%d url=%s final=%s",
            source,
            result.status,
            redact_text(result.content_type)[:60],
            len(result.data),
            redact_url(url),
            redact_url(result.final_url),
        )
        raise PublicError("The source did not return a PDF file.")
    return result.data
