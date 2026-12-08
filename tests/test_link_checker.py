"""Unit tests for bounded SSRF-safe internal link status checking."""

from __future__ import annotations

import socket
from unittest.mock import MagicMock, patch

import httpx
import pytest

from app.services.link_checker import HARD_MAX_LINKS_TO_CHECK, check_internal_links
from app.services.robots_service import parse_robots_txt


def _fake_getaddrinfo(*ips: str):
    records = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, 443)) for ip in ips]
    return MagicMock(return_value=records)


@pytest.mark.asyncio
async def test_check_internal_links_respects_robots_head_fallback_and_ssrf_blocks():
    robots = parse_robots_txt("User-agent: *\nDisallow: /private", "https://example.com/robots.txt")

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/ok":
            return httpx.Response(200)
        if req.url.path == "/head-not-allowed":
            if req.method == "HEAD":
                return httpx.Response(405)
            return httpx.Response(200)
        if req.url.path == "/missing":
            return httpx.Response(404)
        if req.url.path == "/ssrf-redir":
            return httpx.Response(302, headers={"Location": "http://127.0.0.1/secret"})
        return httpx.Response(200)

    urls = [
        "https://example.com/ok",
        "https://example.com/head-not-allowed",
        "https://example.com/missing",
        "https://example.com/private/page",
        "https://example.com/ssrf-redir",
    ]

    with patch("socket.getaddrinfo", _fake_getaddrinfo("93.184.216.34")):
        summary = await check_internal_links(
            urls,
            robots_report=robots,
            max_links=10,
            transport=httpx.MockTransport(handler),
        )

    assert summary.checked_count == 5
    assert summary.ok_count == 2
    assert summary.broken_count == 1
    assert summary.blocked_by_robots_count == 1
    assert summary.error_count == 1
    outcomes = {item.url: item.outcome for item in summary.items}
    assert outcomes["https://example.com/ssrf-redir"] == "ssrf_blocked"


@pytest.mark.asyncio
async def test_check_internal_links_enforces_hard_cap():
    urls = [f"https://example.com/p/{i}" for i in range(40)]
    transport = httpx.MockTransport(lambda req: httpx.Response(200))
    with patch("socket.getaddrinfo", _fake_getaddrinfo("93.184.216.34")):
        summary = await check_internal_links(urls, max_links=100, transport=transport)

    assert summary.requested_count == 40
    assert summary.checked_count == HARD_MAX_LINKS_TO_CHECK
    assert summary.skipped_limit_count == 40 - HARD_MAX_LINKS_TO_CHECK
