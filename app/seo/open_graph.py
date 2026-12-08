"""Open Graph social metadata extraction and completeness analysis."""

from __future__ import annotations

from urllib.parse import urljoin

from bs4 import BeautifulSoup

from app.seo.models import CheckResult
from app.seo.utils import normalize_whitespace

CORE_OG_PROPERTIES = ("og:title", "og:description", "og:image")
ALL_TRACKED_OG_PROPERTIES = ("og:title", "og:description", "og:image", "og:url", "og:type")


def analyze_open_graph(soup: BeautifulSoup, final_url: str) -> CheckResult:
    """Extract Open Graph metadata tags without treating social tags as ranking factors."""
    extracted: dict[str, str] = {}

    for tag in soup.find_all("meta"):
        prop = tag.get("property") or tag.get("name")
        if not isinstance(prop, str):
            continue
        prop_key = prop.strip().lower()
        if prop_key not in ALL_TRACKED_OG_PROPERTIES or prop_key in extracted:
            continue

        content = tag.get("content")
        if isinstance(content, str):
            cleaned = normalize_whitespace(content)
            if cleaned:
                if prop_key in {"og:image", "og:url"}:
                    cleaned = urljoin(final_url, cleaned)
                extracted[prop_key] = cleaned

    present_core = [key for key in CORE_OG_PROPERTIES if key in extracted]
    missing_core = [key for key in CORE_OG_PROPERTIES if key not in extracted]

    metrics = {
        "present_count": len(extracted),
        "core_present_count": len(present_core),
        "missing_core_tags": missing_core,
        "has_og_image": "og:image" in extracted,
    }

    if len(extracted) == 0:
        return CheckResult(
            check_id="open_graph",
            title="Open Graph Metadata",
            exists=False,
            value=None,
            metrics=metrics,
            status="info",
            severity="none",
            explanation=(
                "No Open Graph (og:*) metadata tags were found. Open Graph controls social link "
                "previews rather than directly affecting search rankings."
            ),
            recommendation="Add og:title, og:description, and og:image tags if social sharing previews matter.",
        )

    if missing_core:
        return CheckResult(
            check_id="open_graph",
            title="Open Graph Metadata",
            exists=True,
            value=extracted,
            metrics=metrics,
            status="warning",
            severity="low",
            explanation=(
                f"Found {len(extracted)} Open Graph tag(s), but missing core preview tag(s): "
                f"{', '.join(missing_core)}."
            ),
            recommendation=f"Add missing Open Graph tag(s): {', '.join(missing_core)}.",
        )

    return CheckResult(
        check_id="open_graph",
        title="Open Graph Metadata",
        exists=True,
        value=extracted,
        metrics=metrics,
        status="pass",
        severity="none",
        explanation=f"All core Open Graph tags present ({', '.join(extracted.keys())}).",
        recommendation=None,
    )
