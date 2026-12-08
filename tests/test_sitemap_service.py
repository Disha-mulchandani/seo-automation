"""Unit tests for SSRF-safe XML sitemap discovery and parsing."""

from __future__ import annotations

import socket
from unittest.mock import MagicMock, patch

import httpx
import pytest

from app.services.robots_service import RobotsReport
from app.services.sitemap_service import fetch_and_analyze_sitemap, parse_sitemap_xml


def _fake_getaddrinfo(*ips: str):
    records = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, 443)) for ip in ips]
    return MagicMock(return_value=records)


def test_parse_sitemap_xml_urlset_and_invalid_locs():
    xml = """<?xml version="1.0" encoding="UTF-8"?>
    <urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
      <url><loc>https://example.com/</loc></url>
      <url><loc>https://example.com/blog</loc></url>
      <url><loc>javascript:alert(1)</loc></url>
    </urlset>
    """
    is_idx, pages, children, invalid = parse_sitemap_xml(xml)
    assert is_idx is False
    assert pages == ["https://example.com/", "https://example.com/blog"]
    assert children == []
    assert invalid == 1


@pytest.mark.asyncio
async def test_fetch_and_analyze_sitemap_handles_sitemapindex_and_bounds_children():
    index_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
      <sitemap><loc>https://example.com/sitemap-posts.xml</loc></sitemap>
      <sitemap><loc>https://example.com/sitemap-pages.xml</loc></sitemap>
    </sitemapindex>
    """
    posts_xml = '<urlset><url><loc>https://example.com/post-1</loc></url></urlset>'
    pages_xml = '<urlset><url><loc>https://example.com/about</loc></url></urlset>'

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/custom-map.xml":
            return httpx.Response(200, content=index_xml.encode("utf-8"))
        if req.url.path == "/sitemap-posts.xml":
            return httpx.Response(200, content=posts_xml.encode("utf-8"))
        if req.url.path == "/sitemap-pages.xml":
            return httpx.Response(200, content=pages_xml.encode("utf-8"))
        return httpx.Response(404)

    robots = RobotsReport(
        robots_url="https://example.com/robots.txt",
        exists=True,
        reachable=True,
        status_code=200,
        sitemap_urls=("https://example.com/custom-map.xml",),
    )

    with patch("socket.getaddrinfo", _fake_getaddrinfo("93.184.216.34")):
        rep = await fetch_and_analyze_sitemap(
            "https://example.com/",
            robots_report=robots,
            transport=httpx.MockTransport(handler),
        )

    assert rep.exists is True
    assert rep.is_valid_xml is True
    assert rep.is_sitemap_index is True
    assert rep.total_urls == 2
    assert set(rep.sample_urls) == {"https://example.com/post-1", "https://example.com/about"}


@pytest.mark.asyncio
async def test_fetch_sitemap_blocks_private_redirect():
    transport = httpx.MockTransport(
        lambda req: httpx.Response(302, headers={"Location": "http://169.254.169.254/latest/"})
    )
    with patch("socket.getaddrinfo", _fake_getaddrinfo("93.184.216.34")):
        rep = await fetch_and_analyze_sitemap("https://example.com/", transport=transport)
    assert rep.is_valid_xml is False
    assert rep.error is not None
