"""Visible text extraction and word count analysis (non-mutating)."""

from __future__ import annotations

from collections.abc import Iterator
import re

from bs4 import BeautifulSoup, NavigableString, Tag

from app.seo.models import CheckResult, SEOThresholds
from app.seo.utils import is_element_hidden_or_non_content, normalize_whitespace

_WORD_RE = re.compile(r"\b[^\W_]+(?:['’-][^\W_]+)*\b", re.UNICODE)


def _iter_visible_strings(node: Tag) -> Iterator[str]:
    """Yield visible text nodes in O(N) while pruning hidden/non-content subtrees."""
    stack: list[object] = list(reversed(node.contents))
    while stack:
        current = stack.pop()
        if isinstance(current, Tag):
            if is_element_hidden_or_non_content(current):
                continue
            stack.extend(reversed(current.contents))
        elif type(current) is NavigableString:
            cleaned = normalize_whitespace(str(current))
            if cleaned:
                yield cleaned


def extract_visible_text(soup: BeautifulSoup) -> str:
    """Extract visible body text while ignoring scripts, styles, doctypes, comments, and hidden nodes."""
    root = soup.body if soup.body is not None else soup
    return " ".join(_iter_visible_strings(root))


def analyze_word_count(
    soup: BeautifulSoup,
    thresholds: SEOThresholds = SEOThresholds(),
) -> CheckResult:
    """Count visible words on the page without mutating the parsed BeautifulSoup tree."""
    visible_text = extract_visible_text(soup)
    words = _WORD_RE.findall(visible_text)
    word_count = len(words)
    char_count = len(visible_text)
    preview = visible_text[:160] if visible_text else None

    metrics = {
        "word_count": word_count,
        "visible_character_count": char_count,
    }

    if word_count == 0:
        return CheckResult(
            check_id="word_count",
            title="Visible Text Word Count",
            exists=False,
            value=None,
            metrics=metrics,
            status="fail",
            severity="medium",
            explanation="No visible text content was found (excluding scripts, styles, and hidden elements).",
            recommendation="Ensure meaningful, crawlable text is rendered directly in the HTML.",
        )

    if word_count < thresholds.min_word_count:
        return CheckResult(
            check_id="word_count",
            title="Visible Text Word Count",
            exists=True,
            value=preview,
            metrics=metrics,
            status="warning",
            severity="low",
            explanation=(
                f"Extracted {word_count} visible word(s), below the configurable "
                f"{thresholds.min_word_count}-word heuristic."
            ),
            recommendation="Add deeper helpful content if appropriate for the page's intent.",
        )

    return CheckResult(
        check_id="word_count",
        title="Visible Text Word Count",
        exists=True,
        value=preview,
        metrics=metrics,
        status="pass",
        severity="none",
        explanation=f"Extracted {word_count} visible word(s) across {char_count} visible characters.",
        recommendation=None,
    )
