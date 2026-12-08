"""Robots meta tag extraction and directive inspection."""

from __future__ import annotations

from bs4 import BeautifulSoup

from app.seo.models import CheckResult
from app.seo.utils import extract_meta_tag_contents


def analyze_robots_meta(soup: BeautifulSoup) -> CheckResult:
    """Inspect <meta name='robots'> directives; absence is treated as normal/indexable."""
    raw_values = extract_meta_tag_contents(soup, "robots")

    if not raw_values:
        return CheckResult(
            check_id="robots_meta",
            title="Robots Meta Directives",
            exists=False,
            value=None,
            metrics={"tag_count": 0, "directives": [], "allows_indexing": True, "allows_following": True},
            status="pass",
            severity="none",
            explanation=(
                "No <meta name='robots'> tag is present. Absent robots meta tags are normal "
                "and default to 'index, follow' for search crawlers."
            ),
            recommendation=None,
        )

    directives: list[str] = []
    for content in raw_values:
        if content:
            for token in content.split(","):
                cleaned = token.strip().lower()
                if cleaned and cleaned not in directives:
                    directives.append(cleaned)

    allows_indexing = "noindex" not in directives and "none" not in directives
    allows_following = "nofollow" not in directives and "none" not in directives
    raw_joined = ", ".join(v for v in raw_values if v is not None)

    metrics = {
        "tag_count": len(raw_values),
        "directives": directives,
        "allows_indexing": allows_indexing,
        "allows_following": allows_following,
    }

    if not allows_indexing or not allows_following:
        return CheckResult(
            check_id="robots_meta",
            title="Robots Meta Directives",
            exists=True,
            value=raw_joined,
            metrics=metrics,
            status="warning",
            severity="medium",
            explanation=f"Robots meta directive restricts crawling/indexing: '{raw_joined}'.",
            recommendation="Confirm that 'noindex'/'nofollow' is intentional for this page.",
        )

    return CheckResult(
        check_id="robots_meta",
        title="Robots Meta Directives",
        exists=True,
        value=raw_joined,
        metrics=metrics,
        status="pass",
        severity="none",
        explanation=f"Robots meta tag found ('{raw_joined}'); indexing and link following are allowed.",
        recommendation=None,
    )
