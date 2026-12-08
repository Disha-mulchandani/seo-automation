"""Internal and external hyperlink extraction from HTML anchor tags."""

from __future__ import annotations

from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup

from app.seo.models import CheckResult
from app.seo.utils import normalize_host

NON_NAVIGATIONAL_PREFIXES = ("#", "mailto:", "tel:", "javascript:", "data:")


def analyze_links(soup: BeautifulSoup, final_url: str) -> CheckResult:
    """Extract and classify internal and external HTTP(S) links without probing HTTP status."""
    base_host = normalize_host(urlsplit(final_url).hostname)
    anchor_tags = soup.find_all("a")

    internal_urls: list[str] = []
    external_urls: list[str] = []
    ignored_count = 0

    for tag in anchor_tags:
        raw_href = tag.get("href")
        if not isinstance(raw_href, str):
            ignored_count += 1
            continue

        href = raw_href.strip()
        if not href or href.lower().startswith(NON_NAVIGATIONAL_PREFIXES):
            ignored_count += 1
            continue

        resolved = urljoin(final_url, href)
        parsed = urlsplit(resolved)
        if parsed.scheme.lower() not in {"http", "https"} or not parsed.hostname:
            ignored_count += 1
            continue

        link_host = normalize_host(parsed.hostname)
        if base_host and link_host == base_host:
            internal_urls.append(resolved)
        else:
            external_urls.append(resolved)

    internal_count = len(internal_urls)
    external_count = len(external_urls)
    metrics = {
        "total_anchors": len(anchor_tags),
        "internal_links": internal_count,
        "external_links": external_count,
        "unique_internal_links": len(set(internal_urls)),
        "unique_external_links": len(set(external_urls)),
        "ignored_anchors": ignored_count,
    }
    value = {
        "internal": internal_urls[:50],
        "external": external_urls[:50],
    }

    if len(anchor_tags) == 0:
        return CheckResult(
            check_id="links",
            title="Internal & External Links",
            exists=False,
            value=value,
            metrics=metrics,
            status="warning",
            severity="low",
            explanation="No <a> hyperlink elements were found in the HTML.",
            recommendation="Add internal links to help users and crawlers discover related pages.",
        )

    if internal_count == 0:
        return CheckResult(
            check_id="links",
            title="Internal & External Links",
            exists=True,
            value=value,
            metrics=metrics,
            status="warning",
            severity="low",
            explanation=(
                f"Extracted {external_count} external link(s) and 0 internal links "
                f"({ignored_count} non-HTTP/empty anchors ignored). Note: presence in HTML does not "
                "verify HTTP reachability."
            ),
            recommendation="Include internal links to other relevant pages on the same domain.",
        )

    return CheckResult(
        check_id="links",
        title="Internal & External Links",
        exists=True,
        value=value,
        metrics=metrics,
        status="pass",
        severity="none",
        explanation=(
            f"Extracted {internal_count} internal and {external_count} external HTTP(S) link(s) "
            f"({ignored_count} non-HTTP/empty anchors ignored). Note: link presence does not "
            "confirm HTTP status codes."
        ),
        recommendation=None,
    )
