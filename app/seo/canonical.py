"""Canonical <link rel='canonical'> extraction and URL resolution analysis."""

from __future__ import annotations

from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup

from app.seo.models import CheckResult


def _find_canonical_tags(soup: BeautifulSoup) -> list[str | None]:
    canonicals: list[str | None] = []
    for tag in soup.find_all("link"):
        rel = tag.get("rel")
        if isinstance(rel, list):
            rel_tokens = [item.strip().lower() for item in rel if isinstance(item, str)]
        elif isinstance(rel, str):
            rel_tokens = [item.strip().lower() for item in rel.split()]
        else:
            rel_tokens = []

        if "canonical" in rel_tokens:
            href = tag.get("href")
            canonicals.append(href.strip() if isinstance(href, str) else None)
    return canonicals


def analyze_canonical(soup: BeautifulSoup, final_url: str) -> CheckResult:
    """Extract canonical link tags, resolve relative targets, and flag conflicts."""
    raw_canonicals = _find_canonical_tags(soup)
    tag_count = len(raw_canonicals)

    if tag_count == 0:
        return CheckResult(
            check_id="canonical",
            title="Canonical URL",
            exists=False,
            value=None,
            metrics={"tag_count": 0, "is_self_referencing": False},
            status="warning",
            severity="low",
            explanation="No <link rel='canonical'> tag was found.",
            recommendation="Add a self-referencing canonical URL to prevent duplicate-content ambiguity.",
        )

    first_raw = raw_canonicals[0]
    if not first_raw:
        return CheckResult(
            check_id="canonical",
            title="Canonical URL",
            exists=True,
            value="" if first_raw == "" else None,
            metrics={"tag_count": tag_count, "is_self_referencing": False},
            status="warning",
            severity="medium",
            explanation="A <link rel='canonical'> tag exists, but its href attribute is missing or empty.",
            recommendation="Set href to a valid absolute canonical URL.",
        )

    resolved_canonical = urljoin(final_url, first_raw)
    parsed_can = urlsplit(resolved_canonical)
    parsed_fin = urlsplit(final_url)
    is_self_referencing = (
        parsed_can.scheme.lower() == parsed_fin.scheme.lower()
        and parsed_can.netloc.lower() == parsed_fin.netloc.lower()
        and (parsed_can.path or "/") == (parsed_fin.path or "/")
        and parsed_can.query == parsed_fin.query
    )
    metrics = {"tag_count": tag_count, "is_self_referencing": is_self_referencing}

    if tag_count > 1:
        return CheckResult(
            check_id="canonical",
            title="Canonical URL",
            exists=True,
            value=resolved_canonical,
            metrics=metrics,
            status="warning",
            severity="medium",
            explanation=f"Found {tag_count} canonical link tags; search engines may ignore conflicting signals.",
            recommendation="Keep a single <link rel='canonical'> tag per page.",
        )

    return CheckResult(
        check_id="canonical",
        title="Canonical URL",
        exists=True,
        value=resolved_canonical,
        metrics=metrics,
        status="pass",
        severity="none",
        explanation=(
            f"Canonical URL resolves to '{resolved_canonical}' "
            f"({'self-referencing' if is_self_referencing else 'points to another URL'})."
        ),
        recommendation=None,
    )
