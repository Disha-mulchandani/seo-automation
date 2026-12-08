"""Unit tests for bounded, robots-aware multi-page crawling."""

from __future__ import annotations

import socket
from unittest.mock import MagicMock, patch

import httpx
import pytest

from app.services.crawler import HARD_CRAWL_MAX_PAGES, crawl_website


def _fake_getaddrinfo(*ips: str):
    records = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, 443)) for ip in ips]
    return MagicMock(return_value=records)


@pytest.mark.asyncio
async def test_crawl_website_respects_robots_bounds_pages_and_detects_duplicate_titles():
    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/robots.txt":
            return httpx.Response(200, content=b"User-agent: *\nDisallow: /blocked\n")
        if req.url.path == "/":
            html = """
            <html><head><title>Duplicate Page Title Example For Testing</title></head>
            <body>
              <h1>Home</h1>
              <a href="/about">About</a>
              <a href="/blocked">Blocked</a>
              <a href="https://external.org/">External</a>
            </body></html>
            """
            return httpx.Response(200, headers={"Content-Type": "text/html"}, content=html.encode())
        if req.url.path == "/about":
            html = """
            <html><head><title>Duplicate Page Title Example For Testing</title></head>
            <body><h1>About</h1><a href="/deep">Deep</a></body></html>
            """
            return httpx.Response(200, headers={"Content-Type": "text/html"}, content=html.encode())
        return httpx.Response(200, headers={"Content-Type": "text/html"}, content=b"<html><title>Deep</title><h1>Deep</h1></html>")

    with patch("socket.getaddrinfo", _fake_getaddrinfo("93.184.216.34")):
        summary = await crawl_website(
            "https://example.com/",
            max_pages=20,  # Should clamp to HARD_CRAWL_MAX_PAGES
            max_depth=1,   # Should visit / and /about, skip /blocked, and not visit /deep (depth 2)
            transport=httpx.MockTransport(handler),
        )

    assert summary.max_pages_limit == HARD_CRAWL_MAX_PAGES
    assert summary.pages_crawled == 2
    assert summary.skipped_by_robots == ("https://example.com/blocked",)
    assert "Duplicate Page Title Example For Testing" in summary.duplicate_titles
    assert len(summary.duplicate_titles["Duplicate Page Title Example For Testing"]) == 2
