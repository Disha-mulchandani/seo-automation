"""Unit tests for app.core.security and app.services.fetcher."""

from __future__ import annotations

import socket
import ssl
from unittest.mock import MagicMock, patch

import httpx
import pytest

from app.core.security import (
    DNSResolutionError,
    SSRFProtectionError,
    URLValidationError,
    is_public_ip,
    normalize_and_validate_url,
    resolve_and_validate_target,
)
from app.services.fetcher import (
    FetchConnectionError,
    FetchHTTPError,
    FetchSSLError,
    FetchTimeoutError,
    RedirectLimitError,
    ResponseTooLargeError,
    UnsupportedContentTypeError,
    fetch_webpage,
)


def _fake_getaddrinfo(*ips: str):
    """Build a mock replacement for socket.getaddrinfo returning given IPs."""
    records = [
        (socket.AF_INET6 if ":" in ip else socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, 443))
        for ip in ips
    ]
    return MagicMock(return_value=records)


def test_normalize_adds_https_and_strips_fragment():
    res = normalize_and_validate_url("  Example.COM/page?a=1#section  ")
    assert res.normalized_url == "https://example.com/page?a=1"
    assert res.hostname == "example.com"
    assert res.port == 443


@pytest.mark.parametrize(
    "bad_url",
    [
        "",
        "   ",
        "ftp://example.com",
        "file:///etc/passwd",
        "javascript:alert(1)",
        "data:text/html,<h1>hi</h1>",
        "https://user:pass@example.com/",
        "https://evil.com\\@127.0.0.1/",
        "https://example.com/has space",
        "https://localhost-only",
    ],
)
def test_rejects_invalid_urls(bad_url: str):
    with pytest.raises(URLValidationError):
        normalize_and_validate_url(bad_url)


@pytest.mark.parametrize(
    "ip,expected",
    [
        ("93.184.216.34", True),
        ("2606:2800:220:1:248:1893:25c8:1946", True),
        ("127.0.0.1", False),
        ("10.0.0.1", False),
        ("172.16.5.4", False),
        ("192.168.1.1", False),
        ("169.254.169.254", False),
        ("100.64.0.1", False),
        ("224.0.0.1", False),
        ("::1", False),
        ("::ffff:127.0.0.1", False),
        ("fe80::1%eth0", False),
        ("fc00::1", False),
    ],
)
def test_is_public_ip(ip: str, expected: bool):
    assert is_public_ip(ip) is expected


@pytest.mark.asyncio
async def test_blocks_localhost_and_internal_suffixes():
    for url in ("http://localhost/admin", "https://api.internal/health", "http://db.local"):
        with pytest.raises((SSRFProtectionError, URLValidationError)):
            await resolve_and_validate_target(url)


@pytest.mark.asyncio
async def test_blocks_mixed_dns_with_one_private_ip():
    with patch("socket.getaddrinfo", _fake_getaddrinfo("93.184.216.34", "10.0.0.5")):
        with pytest.raises(SSRFProtectionError):
            await resolve_and_validate_target("https://rebind.example.com/")


@pytest.mark.asyncio
async def test_dns_failure_raises_dns_resolution_error():
    with patch("socket.getaddrinfo", MagicMock(side_effect=socket.gaierror("fail"))):
        with pytest.raises(DNSResolutionError):
            await resolve_and_validate_target("https://nonexistent.example.com/")


@pytest.mark.asyncio
async def test_fetch_valid_public_html_with_dns_pinning():
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["host"] = request.headers.get("host")
        captured["sni"] = request.extensions.get("sni_hostname")
        return httpx.Response(
            200,
            headers={"Content-Type": "text/html; charset=utf-8"},
            content=b"<html><head><title>OK</title></head><body>Hello</body></html>",
        )

    transport = httpx.MockTransport(handler)
    with patch("socket.getaddrinfo", _fake_getaddrinfo("93.184.216.34")):
        result = await fetch_webpage("https://example.com/test?q=1", transport=transport)

    assert captured["url"] == "https://93.184.216.34/test?q=1"
    assert captured["host"] == "example.com"
    assert captured["sni"] == "example.com"
    assert result.final_url == "https://example.com/test?q=1"
    assert result.status_code == 200
    assert "<title>OK</title>" in result.html


@pytest.mark.asyncio
async def test_blocks_redirect_to_private_ip():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"Location": "http://169.254.169.254/latest/meta-data/"})

    transport = httpx.MockTransport(handler)
    with patch("socket.getaddrinfo", _fake_getaddrinfo("93.184.216.34")):
        with pytest.raises(SSRFProtectionError):
            await fetch_webpage("https://example.com/start", transport=transport)


@pytest.mark.asyncio
async def test_follows_safe_relative_redirect_and_tracks_chain():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/old":
            return httpx.Response(301, headers={"Location": "/new"})
        return httpx.Response(
            200,
            headers={"Content-Type": "text/html"},
            content=b"<h1>New Page</h1>",
        )

    transport = httpx.MockTransport(handler)
    with patch("socket.getaddrinfo", _fake_getaddrinfo("93.184.216.34")):
        result = await fetch_webpage("https://example.com/old", transport=transport)

    assert result.requested_url == "https://example.com/old"
    assert result.final_url == "https://example.com/new"
    assert result.redirect_chain == ("https://example.com/old",)


@pytest.mark.asyncio
async def test_rejects_redirect_loop():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"Location": "/loop"})

    transport = httpx.MockTransport(handler)
    with patch("socket.getaddrinfo", _fake_getaddrinfo("93.184.216.34")):
        with pytest.raises(RedirectLimitError):
            await fetch_webpage("https://example.com/loop", transport=transport)


@pytest.mark.asyncio
@pytest.mark.parametrize("ctype", ["application/pdf", "application/json", "image/png", ""])
async def test_rejects_non_html_content_types(ctype: str):
    headers = {"Content-Type": ctype} if ctype else {}
    transport = httpx.MockTransport(lambda req: httpx.Response(200, headers=headers, content=b"%PDF-1.4"))
    with patch("socket.getaddrinfo", _fake_getaddrinfo("93.184.216.34")):
        with pytest.raises(UnsupportedContentTypeError):
            await fetch_webpage("https://example.com/file", transport=transport)


@pytest.mark.asyncio
async def test_rejects_oversized_response_by_streaming():
    transport = httpx.MockTransport(
        lambda req: httpx.Response(200, headers={"Content-Type": "text/html"}, content=b"x" * 200)
    )
    with patch("socket.getaddrinfo", _fake_getaddrinfo("93.184.216.34")):
        with pytest.raises(ResponseTooLargeError):
            await fetch_webpage("https://example.com/big", transport=transport, max_bytes=100)


@pytest.mark.asyncio
async def test_raises_http_error_on_404():
    transport = httpx.MockTransport(
        lambda req: httpx.Response(404, headers={"Content-Type": "text/html"}, content=b"Not Found")
    )
    with patch("socket.getaddrinfo", _fake_getaddrinfo("93.184.216.34")):
        with pytest.raises(FetchHTTPError) as exc_info:
            await fetch_webpage("https://example.com/missing", transport=transport)
    assert exc_info.value.status_code == 404


@pytest.mark.asyncio
async def test_maps_timeout_ssl_and_connection_errors():
    def raise_timeout(req: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=req)

    def raise_ssl(req: httpx.Request) -> httpx.Response:
        try:
            raise ssl.SSLCertVerificationError("bad cert")
        except ssl.SSLError as ssl_exc:
            raise httpx.ConnectError("tls fail", request=req) from ssl_exc

    def raise_conn(req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=req)

    with patch("socket.getaddrinfo", _fake_getaddrinfo("93.184.216.34")):
        with pytest.raises(FetchTimeoutError):
            await fetch_webpage("https://example.com/", transport=httpx.MockTransport(raise_timeout))
        with pytest.raises(FetchSSLError):
            await fetch_webpage("https://example.com/", transport=httpx.MockTransport(raise_ssl))
        with pytest.raises(FetchConnectionError):
            await fetch_webpage("https://example.com/", transport=httpx.MockTransport(raise_conn))


@pytest.mark.asyncio
async def test_redirect_clears_cookies_between_hops():
    seen_cookies: list[str | None] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_cookies.append(request.headers.get("cookie"))
        if request.url.path == "/start":
            return httpx.Response(
                302,
                headers={"Location": "https://other.example.com/end", "Set-Cookie": "session=secret123; Path=/"},
            )
        return httpx.Response(200, headers={"Content-Type": "text/html"}, content=b"<p>Done</p>")

    transport = httpx.MockTransport(handler)
    with patch("socket.getaddrinfo", _fake_getaddrinfo("93.184.216.34")):
        await fetch_webpage("https://example.com/start", transport=transport)

    assert seen_cookies == [None, None]
