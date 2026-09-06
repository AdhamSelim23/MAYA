"""
Download open-access PDFs for the Conductor paper viewer.
"""

from __future__ import annotations

import logging
import re
import urllib.error
import urllib.request
from typing import Any

_DEFAULT_MAX_BYTES = 25_000_000
_USER_AGENT = "Maya-Conductor/0.1 (academic literature tool)"

logger = logging.getLogger(__name__)


def safe_pdf_filename(title: str, candidate_id: str) -> str:
    """Filesystem-safe base name for a PDF download."""

    base = (title or candidate_id or "paper").strip()
    base = re.sub(r'[<>:"/\\|?*]+', "", base)
    base = re.sub(r"\s+", "_", base).strip("._")[:120]
    return base or "paper"


def _body_kind(data: bytes) -> str:
    if not data:
        return "empty"
    if data.startswith(b"%PDF"):
        return "pdf"
    preview = data[:512].lstrip()
    if preview.startswith(b"{") or preview.startswith(b"["):
        return "json"
    lower = preview[:200].lower()
    if lower.startswith(b"<!doctype") or lower.startswith(b"<html") or b"<html" in lower[:100]:
        return "html"
    if preview.startswith(b"<?xml") or preview.startswith(b"<"):
        return "xml_or_markup"
    return "unknown_binary"


def _preview_text(data: bytes, *, limit: int = 120) -> str:
    text = data[:limit].decode("utf-8", errors="replace").replace("\n", " ").strip()
    return text[:limit]


def _magic_hex(data: bytes, *, nbytes: int = 8) -> str:
    return data[:nbytes].hex() if data else ""


def _format_fetch_trace(
    *,
    url: str,
    final_url: str | None,
    status: int | None,
    content_type: str | None,
    byte_count: int,
    body_kind: str,
    data: bytes,
    context: dict[str, Any] | None = None,
) -> str:
    parts = [
        f"url={url}",
    ]
    if final_url and final_url != url:
        parts.append(f"final_url={final_url}")
    if status is not None:
        parts.append(f"status={status}")
    if content_type:
        parts.append(f"content_type={content_type}")
    parts.append(f"bytes={byte_count}")
    parts.append(f"body_kind={body_kind}")
    parts.append(f"magic={_magic_hex(data)}")
    preview = _preview_text(data)
    if preview:
        parts.append(f"preview={preview!r}")
    if context:
        ctx_bits = [
            f"{key}={value}"
            for key, value in context.items()
            if value is not None and str(value).strip()
        ]
        if ctx_bits:
            parts.append("context=" + ", ".join(ctx_bits))
    return "; ".join(parts)


def _failure_message(body_kind: str) -> str:
    if body_kind == "json":
        return (
            "PDF download returned JSON instead of a PDF "
            "(the URL may be a landing page, not a direct PDF link)"
        )
    if body_kind == "html":
        return (
            "PDF download returned HTML instead of a PDF "
            "(the URL may be a landing page, paywall, or redirect page)"
        )
    if body_kind == "xml_or_markup":
        return (
            "PDF download returned XML/markup instead of a PDF "
            "(the URL may be a metadata or error page)"
        )
    if body_kind == "empty":
        return "PDF download returned empty body"
    return "PDF download did not return a valid PDF file"


def fetch_pdf_bytes(
    url: str,
    *,
    max_bytes: int = _DEFAULT_MAX_BYTES,
    context: dict[str, Any] | None = None,
) -> bytes:
    """Fetch PDF bytes from ``url`` with a size cap."""

    req = urllib.request.Request(
        url,
        headers={"User-Agent": _USER_AGENT},
    )
    status: int | None = None
    final_url = url
    content_type = ""
    try:
        with urllib.request.urlopen(req, timeout=90) as resp:
            status = getattr(resp, "status", None)
            final_url = getattr(resp, "url", url) or url
            content_type = resp.headers.get("Content-Type", "") or ""
            chunks: list[bytes] = []
            total = 0
            while True:
                block = resp.read(65536)
                if not block:
                    break
                total += len(block)
                if total > max_bytes:
                    trace = _format_fetch_trace(
                        url=url,
                        final_url=final_url,
                        status=status,
                        content_type=content_type,
                        byte_count=total,
                        body_kind="too_large",
                        data=b"",
                        context=context,
                    )
                    logger.warning("PDF fetch failed (too large): %s", trace)
                    raise ValueError(f"PDF exceeds {max_bytes} byte limit [{trace}]")
                chunks.append(block)
    except urllib.error.HTTPError as exc:
        trace = _format_fetch_trace(
            url=url,
            final_url=getattr(exc, "url", None) or url,
            status=exc.code,
            content_type=exc.headers.get("Content-Type", "") if exc.headers else "",
            byte_count=0,
            body_kind="http_error",
            data=b"",
            context=context,
        )
        logger.warning("PDF fetch failed (HTTP %s): %s", exc.code, trace)
        raise ValueError(f"PDF download failed: HTTP {exc.code} [{trace}]") from exc
    except urllib.error.URLError as exc:
        trace = _format_fetch_trace(
            url=url,
            final_url=url,
            status=None,
            content_type="",
            byte_count=0,
            body_kind="url_error",
            data=b"",
            context=context,
        )
        logger.warning("PDF fetch failed (URL error %s): %s", exc.reason, trace)
        raise ValueError(f"PDF download failed: {exc.reason} [{trace}]") from exc

    data = b"".join(chunks)
    body_kind = _body_kind(data)
    if body_kind == "pdf":
        return data

    trace = _format_fetch_trace(
        url=url,
        final_url=final_url,
        status=status,
        content_type=content_type,
        byte_count=len(data),
        body_kind=body_kind,
        data=data,
        context=context,
    )
    message = _failure_message(body_kind)
    logger.warning("PDF fetch failed (%s): %s", body_kind, trace)
    raise ValueError(f"{message} [{trace}]")
