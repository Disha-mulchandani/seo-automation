"""Unit tests for SSRF-safe robots.txt parsing and fetching."""

from __future__ import annotations

import socket
from unittest.mock import MagicMock, patch

import httpx
import pytest

from app.services.robots_service import fetch_and_parse_robots, parse_robots_txt


def _fake_getaddrinfo(*ips: str):
    records = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, 443)) for ip in ips]
    return MagicMock(return_value=records)


def test_parse_robots_txt_extracts_sitemaps_delay_and_longest_match_rules():
    content = """
    User-agent: *
    Disallow: /admin
    Allow: /admin/public
    Disallow: /private/*.pdf$
    Crawl-delay: 1.5
    Sitemap: /sitemap.xml
    """
    policy = parse_robots_txt(content, "https://example.com/robots.txt")
    assert policy.exists is True
    assert policy.crawl_delay_seconds == 1.5
    assert policy.sitemap_urls == ("https://example.com/sitemap.xml",)
    assert policy.is_url_allowed("https://example.com/blog") is True
    assert policy.is_url_allowed("https://example.com/admin/users") is False
    assert policy.is_url_allowed("https://example.com/admin/public") is True
    assert policy.is_url_allowed("https://example.com/private/doc.pdf") is False


@pytest.mark.asyncio
async def test_fetch_and_parse_robots_handles_404_and_blocks_private_redirects():
    transport_404 = httpx.MockTransport(lambda req: httpx.Response(404))
    with patch("socket.getaddrinfo", _fake_getaddrinfo("93.184.216.34")):
        rep = await fetch_and_parse_robots("https://example.com/page", transport=transport_404)
    assert rep.exists is False
    assert rep.reachable is True
    assert rep.is_url_allowed("https://example.com/anything") is True

    transport_ssrf = httpx.MockTransport(
        lambda req: httpx.Response(302, headers={"Location": "http://127.0.0.1/robots.txt"})
    )
    with patch("socket.getaddrinfo", _fake_getaddrinfo("93.184.216.34")):
        rep_ssrf = await fetch_and_parse_robots("https://example.com/page", transport=transport_ssrf)
    assert rep_ssrf.reachable is False
    assert rep_ssrf.error is not None
