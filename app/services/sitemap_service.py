"""SSRF-safe XML sitemap fetcher and parser supporting urlset and sitemapindex."""

from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit
import xml.etree.ElementTree as ET

import httpx

from app.core.security import SecurityError, normalize_and_validate_url, resolve_and_validate_target
from app.services.robots_service import RobotsReport

MAX_SITEMAP_BYTES = 2 * 1024 * 1024  # 2 MB
MAX_SITEMAP_REDIRECTS = 3
MAX_CHILD_SITEMAPS = 3
SITEMAP_TIMEOUT_SECONDS = 7.0
REDIRECT_STATUS_CODES = frozenset({301, 302, 303, 307, 308})


@dataclass(frozen=True)
class SitemapReport:
    """Summary of XML sitemap discovery and parsing."""

    checked_urls: tuple[str, ...]
    exists: bool
    is_valid_xml: bool
    is_sitemap_index: bool
    total_urls: int
    invalid_loc_count: int
    sample_urls: tuple[str, ...]
    error: str | None = None


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower() if "}" in tag else tag.lower()


def parse_sitemap_xml(raw_xml: str) -> tuple[bool, list[str], list[str], int]:
    """Parse sitemap XML into (is_index, page_urls, child_sitemaps, invalid_loc_count)."""
    root = ET.fromstring(raw_xml)
    root_name = _local_name(root.tag)
    page_urls: list[str] = []
    child_sitemaps: list[str] = []
    invalid_count = 0

    if root_name == "sitemapindex":
        for elem in root.iter():
            if _local_name(elem.tag) == "loc" and elem.text:
                loc = elem.text.strip()
                parsed = urlsplit(loc)
                if parsed.scheme.lower() in {"http", "https"} and parsed.hostname:
                    child_sitemaps.append(loc)
                else:
                    invalid_count += 1
        return True, page_urls, child_sitemaps, invalid_count

    if root_name == "urlset":
        for elem in root.iter():
            if _local_name(elem.tag) == "loc" and elem.text:
                loc = elem.text.strip()
                parsed = urlsplit(loc)
                if parsed.scheme.lower() in {"http", "https"} and parsed.hostname:
                    page_urls.append(loc)
                else:
                    invalid_count += 1
        return False, page_urls, child_sitemaps, invalid_count

    raise ET.ParseError(f"Unexpected sitemap root element <{root_name}>.")


async def _fetch_xml_document(
    client: httpx.AsyncClient,
    raw_url: str,
) -> tuple[str | None, int | None, str, str | None]:
    """Fetch a single XML URL safely with SSRF checks on every redirect."""
    current_url = raw_url
    visited: set[str] = set()

    for hop in range(MAX_SITEMAP_REDIRECTS + 1):
        target = await resolve_and_validate_target(current_url)
        if target.normalized_url in visited:
            return None, None, target.normalized_url, "Redirect loop in sitemap."
        visited.add(target.normalized_url)
        client.cookies.clear()

        async with client.stream(
            "GET",
            target.pinned_url,
            headers={"Host": target.host_header},
            extensions={"sni_hostname": target.hostname},
        ) as response:
            if response.status_code in REDIRECT_STATUS_CODES:
                location = response.headers.get("location")
                if not location or hop >= MAX_SITEMAP_REDIRECTS:
                    return None, response.status_code, target.normalized_url, "Exceeded sitemap redirect limit."
                current_url = urljoin(target.normalized_url, location.strip())
                continue

            if response.status_code in {404, 410}:
                return None, response.status_code, target.normalized_url, None

            if response.status_code >= 400:
                return None, response.status_code, target.normalized_url, f"Sitemap returned HTTP {response.status_code}."

            buffer = bytearray()
            async for chunk in response.aiter_bytes():
                if len(buffer) + len(chunk) > MAX_SITEMAP_BYTES:
                    return None, response.status_code, target.normalized_url, "Sitemap exceeded 2 MB limit."
                buffer.extend(chunk)

            text = bytes(buffer).decode(response.encoding or "utf-8", errors="replace")
            return text, response.status_code, target.normalized_url, None

    return None, None, raw_url, "Exceeded sitemap redirect limit."


async def fetch_and_analyze_sitemap(
    base_url: str,
    *,
    robots_report: RobotsReport | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> SitemapReport:
    """Discover, safely fetch, and analyze XML sitemaps (bounded child sitemaps)."""
    try:
        normalized = normalize_and_validate_url(base_url)
    except SecurityError as exc:
        return SitemapReport(
            checked_urls=(),
            exists=False,
            is_valid_xml=False,
            is_sitemap_index=False,
            total_urls=0,
            invalid_loc_count=0,
            sample_urls=(),
            error=str(exc),
        )

    default_sitemap = f"{normalized.scheme}://{normalized.host_header}/sitemap.xml"
    candidates = (
        list(robots_report.sitemap_urls[:MAX_CHILD_SITEMAPS])
        if robots_report and robots_report.sitemap_urls
        else [default_sitemap]
    )

    checked_urls: list[str] = []
    collected_pages: list[str] = []
    invalid_locs = 0
    is_index = False
    found_any = False

    timeout = httpx.Timeout(SITEMAP_TIMEOUT_SECONDS, connect=SITEMAP_TIMEOUT_SECONDS)
    try:
        async with httpx.AsyncClient(
            timeout=timeout,
            follow_redirects=False,
            verify=True,
            trust_env=False,
            transport=transport,
            headers={"User-Agent": "SEOAuditTool/1.0"},
        ) as client:
            for candidate in candidates:
                xml_text, _status, final_sitemap_url, err = await _fetch_xml_document(client, candidate)
                checked_urls.append(final_sitemap_url)
                if err:
                    return SitemapReport(
                        checked_urls=tuple(checked_urls),
                        exists=found_any,
                        is_valid_xml=False,
                        is_sitemap_index=is_index,
                        total_urls=len(collected_pages),
                        invalid_loc_count=invalid_locs,
                        sample_urls=tuple(collected_pages[:20]),
                        error=err,
                    )
                if xml_text is None:
                    continue

                found_any = True
                try:
                    idx, pages, children, bad = parse_sitemap_xml(xml_text)
                except ET.ParseError as exc:
                    return SitemapReport(
                        checked_urls=tuple(checked_urls),
                        exists=True,
                        is_valid_xml=False,
                        is_sitemap_index=is_index,
                        total_urls=len(collected_pages),
                        invalid_loc_count=invalid_locs,
                        sample_urls=tuple(collected_pages[:20]),
                        error=f"Malformed sitemap XML: {exc}",
                    )

                invalid_locs += bad
                if idx:
                    is_index = True
                    for child_url in children[:MAX_CHILD_SITEMAPS]:
                        child_text, _cs, child_final, child_err = await _fetch_xml_document(client, child_url)
                        checked_urls.append(child_final)
                        if child_err or child_text is None:
                            continue
                        try:
                            _c_idx, c_pages, _c_children, c_bad = parse_sitemap_xml(child_text)
                            collected_pages.extend(c_pages)
                            invalid_locs += c_bad
                        except ET.ParseError:
                            invalid_locs += 1
                else:
                    collected_pages.extend(pages)
    except (SecurityError, httpx.HTTPError) as exc:
        return SitemapReport(
            checked_urls=tuple(checked_urls),
            exists=found_any,
            is_valid_xml=False,
            is_sitemap_index=is_index,
            total_urls=len(collected_pages),
            invalid_loc_count=invalid_locs,
            sample_urls=tuple(collected_pages[:20]),
            error=str(exc),
        )

    unique_pages = list(dict.fromkeys(collected_pages))
    return SitemapReport(
        checked_urls=tuple(checked_urls),
        exists=found_any,
        is_valid_xml=found_any,
        is_sitemap_index=is_index,
        total_urls=len(unique_pages),
        invalid_loc_count=invalid_locs,
        sample_urls=tuple(unique_pages[:20]),
    )
