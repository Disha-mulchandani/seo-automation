"""Mobile viewport meta tag inspection."""

from __future__ import annotations

from bs4 import BeautifulSoup

from app.seo.models import CheckResult
from app.seo.utils import extract_meta_tag_contents


def analyze_viewport(soup: BeautifulSoup) -> CheckResult:
    """Check <meta name='viewport'> presence and mobile width=device-width configuration."""
    viewports = extract_meta_tag_contents(soup, "viewport")

    if not viewports:
        return CheckResult(
            check_id="viewport",
            title="Mobile Viewport",
            exists=False,
            value=None,
            metrics={"has_device_width": False},
            status="fail",
            severity="medium",
            explanation="No <meta name='viewport'> tag was found.",
            recommendation="Add <meta name='viewport' content='width=device-width, initial-scale=1.0'>.",
        )

    first_value = viewports[0]
    if not first_value:
        return CheckResult(
            check_id="viewport",
            title="Mobile Viewport",
            exists=True,
            value="" if first_value == "" else None,
            metrics={"has_device_width": False},
            status="warning",
            severity="medium",
            explanation="A <meta name='viewport'> tag exists, but its content attribute is empty.",
            recommendation="Set content='width=device-width, initial-scale=1.0'.",
        )

    tokens = [part.strip().lower().replace(" ", "") for part in first_value.split(",")]
    has_device_width = "width=device-width" in tokens

    if not has_device_width:
        return CheckResult(
            check_id="viewport",
            title="Mobile Viewport",
            exists=True,
            value=first_value,
            metrics={"has_device_width": False},
            status="warning",
            severity="low",
            explanation=f"Viewport meta tag found ('{first_value}'), but 'width=device-width' is missing.",
            recommendation="Include 'width=device-width' in the viewport content for responsive mobile scaling.",
        )

    return CheckResult(
        check_id="viewport",
        title="Mobile Viewport",
        exists=True,
        value=first_value,
        metrics={"has_device_width": True},
        status="pass",
        severity="none",
        explanation=f"Responsive mobile viewport meta tag configured ('{first_value}').",
        recommendation=None,
    )
