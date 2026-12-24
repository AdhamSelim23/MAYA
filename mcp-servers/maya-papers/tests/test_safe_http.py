"""The hardened fetcher: schemes, addresses, redirects, rebinding, limits, redaction."""

from __future__ import annotations

import socket

import httpx
import pytest
from maya_papers_mcp import safe_http
from maya_papers_mcp.safe_http import (
    GuardedTransport,
    UnsafeUrlError,
    describe_error,
    is_public_address,
    redact_text,
    redact_url,
    safe_client,
    safe_download,
    validate_public_url,
)

PUBLIC_IP = "93.184.216.34"


def _dns(monkeypatch: pytest.MonkeyPatch, table: dict[str, list[list[str]]]) -> list[str]:
    """Fake resolver; each host has a list of successive answers (the last repeats)."""

    asked: list[str] = []

    def getaddrinfo(host, port, *_a, **_k):
        asked.append(host)
        try:
            socket.inet_pton(socket.AF_INET6 if ":" in host else socket.AF_INET, host)
            answer = [host]
        except OSError:
            answers = table[host]
            answer = answers.pop(0) if len(answers) > 1 else answers[0]
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port)) for ip in answer]

    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)
    return asked


def _serve(monkeypatch: pytest.MonkeyPatch, handler) -> list[httpx.Request]:
    """Replace the real network below the guard; returns the requests it received."""

    seen: list[httpx.Request] = []

    def record(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return handler(request)

    original = GuardedTransport.__init__
    monkeypatch.setattr(
        GuardedTransport,
        "__init__",
        lambda self, inner=None: original(self, inner or httpx.MockTransport(record)),
    )
    return seen


def _download(url: str, max_bytes: int = 1000) -> safe_http.Download:
    return safe_download(url, max_bytes=max_bytes, timeout=5, user_agent="test")


@pytest.mark.parametrize(
    "address",
    [
        "127.0.0.1",
        "127.9.9.9",
        "0.0.0.0",
        "10.0.0.5",
        "172.16.0.1",
        "192.168.1.1",
        "100.64.0.1",
        "169.254.169.254",
        "168.63.129.16",
        "224.0.0.1",
        "240.0.0.1",
        "255.255.255.255",
        "::",
        "::1",
        "fe80::1",
        "fe80::1%eth0",
        "fc00::1",
        "fd00:ec2::254",
        "ff02::1",
        "::ffff:127.0.0.1",
        "::ffff:169.254.169.254",
        "64:ff9b::7f00:1",
        "64:ff9b::a9fe:a9fe",
        "2002:7f00:1::",
        "not-an-ip",
    ],
)
def test_internal_addresses_are_not_public(address: str) -> None:
    assert is_public_address(address) is False


@pytest.mark.parametrize("address", [PUBLIC_IP, "1.1.1.1", "2606:4700:4700::1111"])
def test_public_addresses_are_accepted(address: str) -> None:
    assert is_public_address(address) is True


@pytest.mark.parametrize(
    "url",
    [
        "file:///etc/passwd",
        "file:///C:/Windows/win.ini#.pdf",
        "ftp://example.org/a.pdf",
        "gopher://example.org/",
        "data:application/pdf;base64,AAAA",
        "http:///a.pdf",
        "https://user:pass@example.org/a.pdf",
        "",
    ],
)
def test_bad_schemes_and_shapes_are_refused(url: str) -> None:
    with pytest.raises(UnsafeUrlError):
        _download(url)
    with pytest.raises(UnsafeUrlError):
        validate_public_url(url)


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1:8002/api/health",
        "http://[::1]/",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.1.2.3/a.pdf",
        "http://metadata.test/",
        "http://mixed.test/",
    ],
)
def test_internal_destinations_are_never_contacted(monkeypatch, url: str) -> None:
    _dns(
        monkeypatch,
        {"metadata.test": [["169.254.169.254"]], "mixed.test": [[PUBLIC_IP, "10.0.0.1"]]},
    )
    seen = _serve(monkeypatch, lambda _r: httpx.Response(200, content=b"secret"))
    with pytest.raises(UnsafeUrlError):
        _download(url)
    assert seen == []


@pytest.mark.parametrize("target", ["http://127.0.0.1/admin", "file:///etc/passwd"])
def test_redirect_to_internal_target_is_refused(monkeypatch, target: str) -> None:
    _dns(monkeypatch, {"papers.test": [[PUBLIC_IP]]})
    seen = _serve(monkeypatch, lambda _r: httpx.Response(302, headers={"location": target}))
    with pytest.raises((UnsafeUrlError, httpx.UnsupportedProtocol)):
        _download("https://papers.test/a.pdf")
    assert len(seen) == 1


def test_connection_is_pinned_to_the_checked_address(monkeypatch) -> None:
    """A second DNS answer (rebinding) is never used for the same request."""

    asked = _dns(monkeypatch, {"rebind.test": [[PUBLIC_IP], ["127.0.0.1"]]})
    seen = _serve(monkeypatch, lambda _r: httpx.Response(200, content=b"%PDF-1.4"))
    assert _download("https://rebind.test/a.pdf").data == b"%PDF-1.4"
    assert asked == ["rebind.test"]
    assert seen[0].url.host == PUBLIC_IP
    assert seen[0].headers["host"] == "rebind.test"
    assert seen[0].extensions["sni_hostname"] == "rebind.test"
    with pytest.raises(UnsafeUrlError):
        _download("https://rebind.test/a.pdf")


def test_guard_also_covers_plain_client_calls(monkeypatch) -> None:
    _dns(monkeypatch, {"api.test": [["192.168.0.10"]]})
    seen = _serve(monkeypatch, lambda _r: httpx.Response(200))
    with safe_client() as client, pytest.raises(UnsafeUrlError):
        client.get("https://api.test/works")
    assert seen == []


def test_size_cap_and_redirect_cap(monkeypatch) -> None:
    _dns(monkeypatch, {"big.test": [[PUBLIC_IP]], "loop.test": [[PUBLIC_IP]]})

    def handler(request: httpx.Request) -> httpx.Response:
        if request.headers["host"] == "loop.test":
            return httpx.Response(302, headers={"location": "https://loop.test/"})
        return httpx.Response(200, content=b"x" * 5000)

    _serve(monkeypatch, handler)
    with pytest.raises(ValueError, match="limit"):
        _download("https://big.test/")
    with pytest.raises(httpx.TooManyRedirects):
        _download("https://loop.test/")


def test_provider_clients_use_the_guard(monkeypatch) -> None:
    from maya_papers_mcp import fulltext

    with pytest.raises(UnsafeUrlError):
        fulltext.download_bytes("file:///etc/passwd")
    _dns(monkeypatch, {})
    with pytest.raises(UnsafeUrlError):
        fulltext.download_bytes("http://127.0.0.1/a.pdf")


@pytest.mark.parametrize(
    ("text", "secret"),
    [
        ("GET https://api.openalex.org/works?api_key=fakekey123&x=1 failed", "fakekey123"),
        ("Incorrect API key provided: sk-fake-1234567890abcd", "sk-fake"),
        ("{'api_key': 'fakekey123'}", "fakekey123"),
        ("Authorization: Bearer fakekey123", "fakekey123"),
        ("x-api-key=fakekey123", "fakekey123"),
        ("No such file: /home/maya/app/data/llm.json", "/home/maya"),
        (r"No such file: 'C:\Users\someone\maya\data.json'", "someone"),
        ("https://user:hunter2@example.org/a", "hunter2"),
    ],
)
def test_redaction_removes_secrets_and_paths(text: str, secret: str) -> None:
    assert secret not in redact_text(text)


def test_error_descriptions_have_no_urls() -> None:
    assert redact_url("https://h.test/a.pdf?api_key=fakekey123#f") == "https://h.test/a.pdf"
    request = httpx.Request("GET", "https://h.test/?api_key=fakekey123")
    error = httpx.HTTPStatusError("boom", request=request, response=httpx.Response(429))
    assert describe_error(error) == "HTTP 429 Too Many Requests"
    assert "test" not in describe_error(httpx.ConnectError("https://h.test/", request=request))
