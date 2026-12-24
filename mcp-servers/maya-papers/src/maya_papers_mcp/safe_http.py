"""
Hardened HTTP access for every outbound request MAYA makes to paper sources.

URLs come from literature databases, uploads and user settings, so none of them
is trusted. ``GuardedTransport`` resolves the host itself, refuses any address
that is not publicly routable, and connects to the exact address it checked. It
runs for every request including each redirect hop, so neither a redirect nor a
DNS answer that changes between check and connect can reach an internal host.

``MAYA_PAPERS_USE_PROXY=1`` (local mode only) sends requests through the user's
HTTP proxy instead. The proxy then resolves names itself, so the address can be
checked but not pinned.
"""

from __future__ import annotations

import functools
import ipaddress
import logging
import os
import re
import socket
import ssl
import time
from dataclasses import dataclass
from urllib.parse import urlsplit
from urllib.request import getproxies, proxy_bypass

import httpx

logger = logging.getLogger("maya_papers_mcp.http")

MAX_REDIRECTS = 5
DEFAULT_DOWNLOAD_DEADLINE_SEC = 180.0
PROXY_ENV = "MAYA_PAPERS_USE_PROXY"

_ALLOWED_SCHEMES = frozenset({"http", "https"})
_NAT64 = ipaddress.ip_network("64:ff9b::/96")
# Not covered by ``is_global``: tunnels that embed an IPv4 address, and Azure's
# metadata/wire server, which sits on a public address.
_EXTRA_BLOCKED = tuple(
    ipaddress.ip_network(net)
    for net in ("2002::/16", "2001::/32", "64:ff9b:1::/48", "168.63.129.16/32")
)


class UnsafeUrlError(ValueError):
    """The URL may not be fetched (scheme, credentials or destination address)."""


def is_public_address(value: str) -> bool:
    """True when ``value`` is a publicly routable unicast address."""

    try:
        ip = ipaddress.ip_address(value.split("%", 1)[0])
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped is not None:
            return is_public_address(str(ip.ipv4_mapped))
        if ip in _NAT64:
            return is_public_address(str(ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)))
    if any(ip.version == net.version and ip in net for net in _EXTRA_BLOCKED):
        return False
    return ip.is_global and not (
        ip.is_multicast
        or ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_reserved
        or ip.is_unspecified
    )


def _check_url_shape(url: httpx.URL) -> None:
    if url.scheme not in _ALLOWED_SCHEMES:
        raise UnsafeUrlError("only http and https links can be fetched")
    if not url.host:
        raise UnsafeUrlError("link has no host")
    if url.userinfo:
        raise UnsafeUrlError("links with embedded credentials are not allowed")


def resolve_public_addresses(host: str, port: int) -> list[str]:
    """
    Resolve ``host`` and return its addresses, or raise ``UnsafeUrlError``.

    One non-public answer rejects the host: a mixed answer is a rebinding attempt
    or a misconfiguration, and neither should be fetched.
    """

    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError) as exc:
        raise httpx.ConnectError("could not resolve host") from exc
    addresses = list(dict.fromkeys(str(info[4][0]) for info in infos))
    if not addresses:
        raise httpx.ConnectError("could not resolve host")
    if not all(is_public_address(address) for address in addresses):
        raise UnsafeUrlError("link points to an address that is not allowed")
    return addresses


def validate_public_url(url: str) -> str:
    """Check scheme, shape and resolved addresses; return the URL unchanged."""

    try:
        parsed = httpx.URL(str(url).strip())
    except (httpx.InvalidURL, TypeError) as exc:
        raise UnsafeUrlError("link is not a valid URL") from exc
    _check_url_shape(parsed)
    resolve_public_addresses(parsed.host, parsed.port or _default_port(parsed))
    return str(url).strip()


def _default_port(url: httpx.URL) -> int:
    return 443 if url.scheme == "https" else 80


@functools.lru_cache(maxsize=1)
def _ssl_context() -> ssl.SSLContext:
    return httpx.create_ssl_context()


class GuardedTransport(httpx.BaseTransport):
    """Resolve, check, then connect to the checked address."""

    def __init__(self, inner: httpx.BaseTransport | None = None) -> None:
        # No keep-alive: connections are pinned to an IP, so reusing one for a
        # different host name on the same IP would skip certificate checks.
        self._inner = inner or httpx.HTTPTransport(
            verify=_ssl_context(),
            limits=httpx.Limits(max_keepalive_connections=0),
        )

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        url = request.url
        _check_url_shape(url)
        addresses = resolve_public_addresses(url.host, url.port or _default_port(url))

        last_exc: httpx.ConnectError | httpx.ConnectTimeout | None = None
        for address in addresses[:4]:
            pinned = httpx.Request(
                request.method,
                url.copy_with(host=address),
                headers=request.headers,  # keeps the original Host header
                stream=request.stream,
                extensions={**request.extensions, "sni_hostname": url.host},
            )
            try:
                return self._inner.handle_request(pinned)
            except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
                last_exc = exc
        assert last_exc is not None
        raise last_exc

    def close(self) -> None:
        self._inner.close()


# Names that only mean something inside a network; a proxy might know them.
_INTERNAL_SUFFIXES = frozenset(
    {"localhost", "local", "internal", "intranet", "private", "corp", "home", "lan", "arpa"}
)


def _check_proxied_host(host: str, port: int) -> None:
    """
    Refuse internal destinations before handing a request to a proxy.

    Behind a proxy, public names often do not resolve locally. That alone is no
    reason to refuse, unless the name itself looks internal or like an address.
    """

    try:
        resolve_public_addresses(host, port)
        return
    except httpx.ConnectError:
        pass
    labels = host.rstrip(".").lower().split(".")
    if (
        len(labels) < 2
        or ":" in host
        or labels[-1] in _INTERNAL_SUFFIXES
        or not labels[-1][:1].isalpha()
    ):
        raise UnsafeUrlError("link points to an address that is not allowed")


def proxy_enabled() -> bool:
    return (os.environ.get(PROXY_ENV) or "").strip().lower() in {"1", "true", "yes", "on"}


def _proxy_for(url: httpx.URL) -> httpx.Proxy | None:
    """The configured proxy for ``url``, or ``None`` to connect directly."""

    proxies = getproxies()
    address = proxies.get(url.scheme) or proxies.get("all")
    if not address or proxy_bypass(url.host):
        return None
    if "://" not in address:
        address = f"http://{address}"
    if urlsplit(address).scheme not in _ALLOWED_SCHEMES:
        raise httpx.ProxyError("only http and https proxies are supported")
    return httpx.Proxy(address)


class ProxyTransport(httpx.BaseTransport):
    """Send requests through the user's proxy; excluded hosts stay guarded and direct."""

    def __init__(self) -> None:
        self._direct = GuardedTransport()
        self._proxied: dict[str, httpx.HTTPTransport] = {}

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        url = request.url
        _check_url_shape(url)
        proxy = _proxy_for(url)
        if proxy is None:
            return self._direct.handle_request(request)
        _check_proxied_host(url.host, url.port or _default_port(url))
        if url.scheme not in self._proxied:
            self._proxied[url.scheme] = httpx.HTTPTransport(verify=_ssl_context(), proxy=proxy)
        return self._proxied[url.scheme].handle_request(request)

    def close(self) -> None:
        self._direct.close()
        for transport in self._proxied.values():
            transport.close()


def safe_client(**kwargs) -> httpx.Client:
    """An ``httpx.Client`` whose every request, redirects included, is guarded."""

    kwargs.setdefault("max_redirects", MAX_REDIRECTS)
    transport = ProxyTransport() if proxy_enabled() else GuardedTransport()
    return httpx.Client(transport=transport, **kwargs)


@dataclass(frozen=True)
class Download:
    data: bytes
    status: int
    content_type: str
    final_url: str


def safe_download(
    url: str,
    *,
    max_bytes: int,
    timeout: float,
    user_agent: str,
    deadline_sec: float = DEFAULT_DOWNLOAD_DEADLINE_SEC,
) -> Download:
    """GET ``url`` with a size cap, a per-read timeout and an overall deadline."""

    try:
        parsed = httpx.URL(str(url).strip())
    except (httpx.InvalidURL, TypeError) as exc:
        raise UnsafeUrlError("link is not a valid URL") from exc
    _check_url_shape(parsed)

    deadline = time.monotonic() + deadline_sec
    with safe_client(
        timeout=timeout,
        headers={"User-Agent": user_agent},
        follow_redirects=True,
    ) as client:
        with client.stream("GET", parsed) as response:
            response.raise_for_status()
            chunks: list[bytes] = []
            total = 0
            for chunk in response.iter_bytes():
                total += len(chunk)
                if total > max_bytes:
                    raise ValueError(f"download exceeds the {max_bytes} byte limit")
                if time.monotonic() > deadline:
                    raise httpx.ReadTimeout("download took too long", request=response.request)
                chunks.append(chunk)
            return Download(
                data=b"".join(chunks),
                status=response.status_code,
                content_type=response.headers.get("content-type", ""),
                final_url=str(response.url),
            )


# --- Redaction -------------------------------------------------------------

_REDACTIONS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"(https?://)[^/\s@'\"]+@", re.I), r"\1"),
    (re.compile(r"(https?://[^\s'\"?#<>]+)[?#][^\s'\"<>)\]]*", re.I), r"\1"),
    (re.compile(r"\bBearer\s+[^\s'\",]+", re.I), "Bearer [redacted]"),
    (re.compile(r"\bsk-[A-Za-z0-9_\-*]{4,}"), "[redacted]"),
    (
        re.compile(
            r"(['\"]?(?:x-)?(?:api[_-]?key|owner[_-]?token|authorization|password|secret)"
            r"['\"]?\s*[:=]\s*)['\"]?(?!\[redacted\])[^\s'\",;&)}]+",
            re.I,
        ),
        r"\1[redacted]",
    ),
    (re.compile(r"(?<![A-Za-z])[A-Za-z]:[\\/][^'\"<>|\r\n]*"), "[path]"),
    (
        re.compile(
            r"(?<![\w./:-])/(?:app|bin|etc|home|mnt|opt|private|proc|root|run|srv|tmp|usr|var|Users)"
            r"/[^\s'\"<>]*"
        ),
        "[path]",
    ),
)


def redact_text(text: object) -> str:
    """Remove API keys, URL query strings and server file paths from ``text``."""

    out = str(text or "")
    for pattern, replacement in _REDACTIONS:
        out = pattern.sub(replacement, out)
    return out


def redact_url(url: object) -> str:
    """``scheme://host/path`` only — query strings may hold API keys."""

    try:
        parts = urlsplit(str(url))
        return f"{parts.scheme}://{parts.hostname or ''}{parts.path}"
    except ValueError:
        return "[invalid url]"


def describe_error(exc: BaseException) -> str:
    """Short description of a fetch failure that is safe to show and to log."""

    if isinstance(exc, httpx.HTTPStatusError):
        code = exc.response.status_code
        return "HTTP 429 Too Many Requests" if code == 429 else f"HTTP {code}"
    if isinstance(exc, httpx.TimeoutException):
        return "request timeout"
    if isinstance(exc, httpx.ProxyError):
        return "proxy error"
    if isinstance(exc, httpx.ConnectError):
        return "connection failed"
    if isinstance(exc, httpx.HTTPError):
        return "network error"
    if isinstance(exc, (ValueError, LookupError, TimeoutError)):
        return redact_text(exc)
    return f"unexpected error ({type(exc).__name__})"
