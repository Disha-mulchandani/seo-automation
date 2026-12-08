"""HTTPS transport check based on the final resolved page URL."""

from __future__ import annotations

from urllib.parse import urlsplit

from app.seo.models import CheckResult


def analyze_https(final_url: str) -> CheckResult:
    """Verify whether the final fetched URL is served over HTTPS."""
    scheme = urlsplit(final_url).scheme.lower()
    is_https = scheme == "https"

    if not is_https:
        return CheckResult(
            check_id="https",
            title="HTTPS Security",
            exists=bool(scheme),
            value=scheme or None,
            metrics={"is_https": False},
            status="fail",
            severity="high",
            explanation=f"Final URL uses '{scheme or 'unknown'}' rather than HTTPS.",
            recommendation="Serve the site over HTTPS and redirect HTTP traffic to HTTPS.",
        )

    return CheckResult(
        check_id="https",
        title="HTTPS Security",
        exists=True,
        value="https",
        metrics={"is_https": True},
        status="pass",
        severity="none",
        explanation="Final URL is served securely over HTTPS.",
        recommendation=None,
    )
