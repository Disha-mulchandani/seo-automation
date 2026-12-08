"""Bounded, SSRF-safe, robots-aware internal link HTTP status checker."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Literal
from urllib.parse import urljoin

import httpx

from app.core.security import SecurityError, resolve_and_validate_target
from app.services.robots_service import RobotsReport

DEFAULT_MAX_LINKS_TO_CHECK = 10
HARD_MAX_LINKS_TO_CHECK = 25
LINK_CHECK_CONCURRENCY = 3
LINK_CHECK_TIMEOUT_SECONDS = 5.0
MAX_LINK_REDIRECTS = 3
REDIRECT_STATUS_CODES = frozenset({301, 302, 303, 307, 308})

LinkOutcome = Literal["ok", "broken", "blocked_by_robots", "ssrf_blocked", "error"]


@dataclass(frozen=True)
class LinkCheckItem:
    """HTTP status outcome for one checked internal link."""

    url: str
    final_url: str | None
    status_code: int | None
    outcome: LinkOutcome
    detail: str | None = None


@dataclass(frozen=True)
class LinkCheckSummary:
    """Aggregated bounded link-checking report."""

    requested_count: int
    checked_count: int
    skipped_limit_count: int
    ok_count: int
    broken_count: int
    blocked_by_robots_count: int
    error_count: int
    items: tuple[LinkCheckItem, ...]


async def _check_single_link(
    client: httpx.AsyncClient,
    raw_url: str,
    semaphore: asyncio.Semaphore,
    robots_report: RobotsReport | None,
) -> LinkCheckItem:
    if robots_report is not None and not robots_report.is_url_allowed(raw_url):
        return LinkCheckItem(
            url=raw_url,
            final_url=None,
            status_code=None,
            outcome="blocked_by_robots",
            detail="Skipped because robots.txt disallows crawling this path.",
        )

    async with semaphore:
        current_url = raw_url
        visited: set[str] = set()

        try:
            for hop in range(MAX_LINK_REDIRECTS + 1):
                target = await resolve_and_validate_target(current_url)
                if target.normalized_url in visited:
                    return LinkCheckItem(
                        url=raw_url,
                        final_url=target.normalized_url,
                        status_code=None,
                        outcome="error",
                        detail="Redirect loop detected.",
                    )
                visited.add(target.normalized_url)
                client.cookies.clear()

                response = await client.head(
                    target.pinned_url,
                    headers={"Host": target.host_header},
                    extensions={"sni_hostname": target.hostname},
                )
                if response.status_code in {405, 501}:
                    async with client.stream(
                        "GET",
                        target.pinned_url,
                        headers={"Host": target.host_header},
                        extensions={"sni_hostname": target.hostname},
                    ) as get_resp:
                        status_code = get_resp.status_code
                        location = get_resp.headers.get("location")
                else:
                    status_code = response.status_code
                    location = response.headers.get("location")

                if status_code in REDIRECT_STATUS_CODES:
                    if not location or hop >= MAX_LINK_REDIRECTS:
                        return LinkCheckItem(
                            url=raw_url,
                            final_url=target.normalized_url,
                            status_code=status_code,
                            outcome="error",
                            detail="Exceeded redirect limit.",
                        )
                    current_url = urljoin(target.normalized_url, location.strip())
                    continue

                if status_code >= 400:
                    return LinkCheckItem(
                        url=raw_url,
                        final_url=target.normalized_url,
                        status_code=status_code,
                        outcome="broken",
                        detail=f"Returned HTTP {status_code}.",
                    )

                return LinkCheckItem(
                    url=raw_url,
                    final_url=target.normalized_url,
                    status_code=status_code,
                    outcome="ok",
                )
        except SecurityError as exc:
            return LinkCheckItem(
                url=raw_url,
                final_url=None,
                status_code=None,
                outcome="ssrf_blocked",
                detail=str(exc),
            )
        except httpx.HTTPError as exc:
            return LinkCheckItem(
                url=raw_url,
                final_url=None,
                status_code=None,
                outcome="error",
                detail=str(exc),
            )

    return LinkCheckItem(
        url=raw_url,
        final_url=None,
        status_code=None,
        outcome="error",
        detail="Link check did not complete.",
    )


async def check_internal_links(
    urls: list[str],
    *,
    robots_report: RobotsReport | None = None,
    max_links: int = DEFAULT_MAX_LINKS_TO_CHECK,
    transport: httpx.AsyncBaseTransport | None = None,
) -> LinkCheckSummary:
    """Verify HTTP status for up to max_links deduplicated internal URLs safely."""
    bounded_limit = max(1, min(max_links, HARD_MAX_LINKS_TO_CHECK))
    unique_urls = list(dict.fromkeys(u.strip() for u in urls if isinstance(u, str) and u.strip()))
    to_check = unique_urls[:bounded_limit]
    skipped_limit = max(0, len(unique_urls) - len(to_check))

    if not to_check:
        return LinkCheckSummary(
            requested_count=0,
            checked_count=0,
            skipped_limit_count=0,
            ok_count=0,
            broken_count=0,
            blocked_by_robots_count=0,
            error_count=0,
            items=(),
        )

    semaphore = asyncio.Semaphore(LINK_CHECK_CONCURRENCY)
    timeout = httpx.Timeout(LINK_CHECK_TIMEOUT_SECONDS, connect=LINK_CHECK_TIMEOUT_SECONDS)

    async with httpx.AsyncClient(
        timeout=timeout,
        follow_redirects=False,
        verify=True,
        trust_env=False,
        transport=transport,
        headers={"User-Agent": "SEOAuditTool/1.0"},
    ) as client:
        results = await asyncio.gather(
            *[
                _check_single_link(client, url, semaphore, robots_report)
                for url in to_check
            ]
        )

    ok_count = sum(1 for r in results if r.outcome == "ok")
    broken_count = sum(1 for r in results if r.outcome == "broken")
    blocked_count = sum(1 for r in results if r.outcome == "blocked_by_robots")
    error_count = sum(1 for r in results if r.outcome in {"error", "ssrf_blocked"})

    return LinkCheckSummary(
        requested_count=len(unique_urls),
        checked_count=len(results),
        skipped_limit_count=skipped_limit,
        ok_count=ok_count,
        broken_count=broken_count,
        blocked_by_robots_count=blocked_count,
        error_count=error_count,
        items=tuple(results),
    )
