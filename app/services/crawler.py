"""Bounded, robots-aware, SSRF-safe multi-page website crawler."""

from __future__ import annotations

import asyncio
from collections import deque
from dataclasses import dataclass
from urllib.parse import urlsplit, urlunsplit

import httpx

from app.core.security import SecurityError, normalize_and_validate_url
from app.seo import run_seo_audit, score_audit_report
from app.seo.utils import normalize_host
from app.services.fetcher import FetchError, fetch_webpage
from app.services.robots_service import RobotsReport, fetch_and_parse_robots

DEFAULT_CRAWL_MAX_PAGES = 5
HARD_CRAWL_MAX_PAGES = 10
DEFAULT_CRAWL_MAX_DEPTH = 1
HARD_CRAWL_MAX_DEPTH = 2
MAX_CRAWL_DELAY_SECONDS = 1.0


@dataclass(frozen=True)
class CrawledPageSummary:
    """SEO summary for a single crawled page."""

    url: str
    depth: int
    status_code: int
    overall_score: float | None
    title: str | None
    h1_count: int
    word_count: int
    critical_count: int
    warning_count: int


@dataclass(frozen=True)
class CrawlErrorItem:
    """Recorded error for a skipped or failed crawl URL."""

    url: str
    depth: int
    reason: str


@dataclass(frozen=True)
class CrawlSummary:
    """Aggregated bounded multi-page crawl report."""

    seed_url: str
    pages_crawled: int
    max_pages_limit: int
    max_depth_limit: int
    average_score: float | None
    duplicate_titles: dict[str, list[str]]
    skipped_by_robots: tuple[str, ...]
    pages: tuple[CrawledPageSummary, ...]
    errors: tuple[CrawlErrorItem, ...]
    robots_exists: bool


def _canonical_crawl_key(url: str) -> str:
    """Normalize URL without fragment for crawl deduplication."""
    parsed = urlsplit(url)
    path = parsed.path or "/"
    return urlunsplit((parsed.scheme.lower(), parsed.netloc.lower(), path, parsed.query, ""))


async def crawl_website(
    seed_url: str,
    *,
    max_pages: int = DEFAULT_CRAWL_MAX_PAGES,
    max_depth: int = DEFAULT_CRAWL_MAX_DEPTH,
    transport: httpx.AsyncBaseTransport | None = None,
) -> CrawlSummary:
    """Perform a strictly bounded same-domain BFS crawl respecting robots.txt and SSRF rules."""
    bounded_pages = max(1, min(max_pages, HARD_CRAWL_MAX_PAGES))
    bounded_depth = max(0, min(max_depth, HARD_CRAWL_MAX_DEPTH))
    normalized_seed = normalize_and_validate_url(seed_url).normalized_url

    robots: RobotsReport = await fetch_and_parse_robots(normalized_seed, transport=transport)
    delay = (
        min(robots.crawl_delay_seconds, MAX_CRAWL_DELAY_SECONDS)
        if robots.crawl_delay_seconds is not None
        else 0.0
    )

    seed_key = _canonical_crawl_key(normalized_seed)
    seed_host = normalize_host(urlsplit(normalized_seed).hostname)

    queue: deque[tuple[str, int]] = deque([(normalized_seed, 0)])
    queued_or_visited: set[str] = {seed_key}
    skipped_robots: list[str] = []
    crawled_pages: list[CrawledPageSummary] = []
    errors: list[CrawlErrorItem] = []

    while queue and len(crawled_pages) < bounded_pages:
        current_url, depth = queue.popleft()

        if not robots.is_url_allowed(current_url):
            skipped_robots.append(current_url)
            continue

        if crawled_pages and delay > 0:
            await asyncio.sleep(delay)

        try:
            fetch_result = await fetch_webpage(current_url, transport=transport)
        except (SecurityError, FetchError) as exc:
            errors.append(CrawlErrorItem(url=current_url, depth=depth, reason=str(exc)))
            continue

        final_key = _canonical_crawl_key(fetch_result.final_url)
        queued_or_visited.add(final_key)

        report = run_seo_audit(html=fetch_result.html, final_url=fetch_result.final_url)
        scoring = score_audit_report(report)

        title_val = report.checks["title"].value
        crawled_pages.append(
            CrawledPageSummary(
                url=fetch_result.final_url,
                depth=depth,
                status_code=fetch_result.status_code,
                overall_score=scoring.overall_score,
                title=str(title_val) if title_val else None,
                h1_count=report.summary_metrics.get("h1_count", 0),
                word_count=report.summary_metrics.get("word_count", 0),
                critical_count=scoring.severity_counts.get("CRITICAL", 0),
                warning_count=scoring.severity_counts.get("WARNING", 0),
            )
        )

        if depth < bounded_depth:
            internal_links = report.checks["links"].value.get("internal", [])
            for link in internal_links:
                link_host = normalize_host(urlsplit(link).hostname)
                if link_host != seed_host:
                    continue
                link_key = _canonical_crawl_key(link)
                if link_key not in queued_or_visited:
                    queued_or_visited.add(link_key)
                    queue.append((link, depth + 1))

    scores = [p.overall_score for p in crawled_pages if p.overall_score is not None]
    avg_score = round(sum(scores) / len(scores), 2) if scores else None

    title_map: dict[str, list[str]] = {}
    for page in crawled_pages:
        if page.title:
            title_map.setdefault(page.title, []).append(page.url)
    duplicate_titles = {t: urls for t, urls in title_map.items() if len(urls) > 1}

    return CrawlSummary(
        seed_url=seed_url,
        pages_crawled=len(crawled_pages),
        max_pages_limit=bounded_pages,
        max_depth_limit=bounded_depth,
        average_score=avg_score,
        duplicate_titles=duplicate_titles,
        skipped_by_robots=tuple(skipped_robots),
        pages=tuple(crawled_pages),
        errors=tuple(errors),
        robots_exists=robots.exists,
    )
