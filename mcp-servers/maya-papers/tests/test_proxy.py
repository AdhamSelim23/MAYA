"""The opt-in proxy for local use: off by default, and still no internal addresses."""

from __future__ import annotations

import socket
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import httpx
import pytest
from maya_papers_mcp import safe_http
from maya_papers_mcp.safe_http import UnsafeUrlError, safe_client, safe_download

PUBLIC_IP = "93.184.216.34"
_PROXY_NAMES = ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY")


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in (*_PROXY_NAMES, safe_http.PROXY_ENV):
        monkeypatch.delenv(name, raising=False)
        monkeypatch.delenv(name.lower(), raising=False)


@pytest.fixture()
def proxy(monkeypatch: pytest.MonkeyPatch):
    """A real HTTP proxy on loopback; returns the request targets it was sent."""

    seen: list[str] = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            seen.append(self.path)
            if "redirect" in self.path:
                self.send_response(302)
                self.send_header("Location", "http://169.254.169.254/latest")
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Length", "5")
            self.end_headers()
            self.wfile.write(b"proxy")

        def do_CONNECT(self) -> None:
            seen.append(self.path)
            self.send_error(502)

        def log_message(self, *_args: object) -> None:
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    address = f"127.0.0.1:{server.server_port}"
    monkeypatch.setenv("HTTP_PROXY", f"http://{address}")
    monkeypatch.setenv("HTTPS_PROXY", address)  # the scheme is often left out
    yield seen
    server.shutdown()
    server.server_close()


def _resolve(monkeypatch: pytest.MonkeyPatch, table: dict[str, str]) -> None:
    def getaddrinfo(host, port, *_a, **_k):
        if host in table or host.replace(".", "").isdigit():
            ip = table.get(host, host)
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port))]
        raise socket.gaierror("unknown host")

    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)


def _get(url: str) -> bytes:
    return safe_download(url, max_bytes=100, timeout=5, user_agent="t").data


def test_proxy_is_ignored_unless_enabled(monkeypatch, proxy) -> None:
    _resolve(monkeypatch, {})
    with pytest.raises(httpx.ConnectError):
        _get("http://papers.example/a.pdf")
    assert proxy == []


def test_enabled_proxy_is_used_even_when_names_do_not_resolve_locally(monkeypatch, proxy) -> None:
    monkeypatch.setenv(safe_http.PROXY_ENV, "1")
    _resolve(monkeypatch, {"known.example": PUBLIC_IP, "127.0.0.1": "127.0.0.1"})
    assert _get("http://papers.example/a.pdf") == b"proxy"
    assert _get("http://known.example/b.pdf") == b"proxy"
    with pytest.raises(httpx.ProxyError):
        _get("https://papers.example/c.pdf")
    assert proxy == [
        "http://papers.example/a.pdf",
        "http://known.example/b.pdf",
        "papers.example:443",
    ]


@pytest.mark.parametrize(
    "url",
    [
        "file:///etc/passwd",
        "http://127.0.0.1/x",
        "http://169.254.169.254/latest",
        "http://[::1]/x",
        "http://2130706433/x",
        "http://0x7f.1/x",
        "http://intranet.example/x",
        "http://localhost/x",
        "http://foo.localhost./x",
        "http://intranet/x",
        "http://metadata.google.internal/x",
        "http://printer.local/x",
    ],
)
def test_internal_addresses_stay_blocked_with_a_proxy(monkeypatch, proxy, url: str) -> None:
    monkeypatch.setenv(safe_http.PROXY_ENV, "1")
    _resolve(monkeypatch, {"intranet.example": "10.0.0.5"})
    with pytest.raises(UnsafeUrlError):
        _get(url)
    assert proxy == []


def test_redirects_are_checked_with_a_proxy(monkeypatch, proxy) -> None:
    monkeypatch.setenv(safe_http.PROXY_ENV, "1")
    _resolve(monkeypatch, {})
    with pytest.raises(UnsafeUrlError):
        _get("http://papers.example/redirect")
    assert proxy == ["http://papers.example/redirect"]


def test_no_proxy_hosts_use_the_guarded_direct_connection(monkeypatch, proxy) -> None:
    monkeypatch.setenv(safe_http.PROXY_ENV, "1")
    monkeypatch.setenv("NO_PROXY", "direct.example")
    _resolve(monkeypatch, {"direct.example": "10.0.0.5"})
    with safe_client(timeout=5) as client, pytest.raises(UnsafeUrlError):
        client.get("http://direct.example/x")
    assert proxy == []


def test_unsupported_proxy_fails_instead_of_going_direct(monkeypatch) -> None:
    monkeypatch.setenv(safe_http.PROXY_ENV, "1")
    monkeypatch.setenv("HTTP_PROXY", "socks5://127.0.0.1:1")
    _resolve(monkeypatch, {"known.example": PUBLIC_IP})
    with pytest.raises(httpx.ProxyError):
        _get("http://known.example/x")
