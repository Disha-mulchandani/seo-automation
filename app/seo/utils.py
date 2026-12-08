"""Pure HTML/URL helper functions shared across SEO modules without mutating soup."""

from __future__ import annotations

import re
from bs4 import BeautifulSoup, Tag

NON_VISIBLE_TAGS = frozenset({"script", "style", "noscript", "svg", "template", "head"})
_HIDDEN_STYLE_RE = re.compile(
    r"(?:^|;)\s*(?:display\s*:\s*none|visibility\s*:\s*hidden)(?:\s*!important)?\s*(?:;|$)",
    re.IGNORECASE,
)


def normalize_whitespace(text: str) -> str:
    """Collapse consecutive whitespace characters and trim ends."""
    return " ".join(text.split())


def normalize_host(hostname: str | None) -> str:
    """Normalize hostname for internal/external comparison."""
    if not hostname:
        return ""
    host = hostname.strip().lower().rstrip(".")
    return host[4:] if host.startswith("www.") else host


def extract_meta_tag_contents(soup: BeautifulSoup, meta_name: str) -> list[str | None]:
    """Return content values for all <meta name='<meta_name>'> tags (case-insensitive)."""
    target = meta_name.lower()
    contents: list[str | None] = []
    for tag in soup.find_all("meta"):
        name_attr = tag.get("name")
        if isinstance(name_attr, str) and name_attr.strip().lower() == target:
            raw_content = tag.get("content")
            if isinstance(raw_content, str):
                contents.append(normalize_whitespace(raw_content))
            else:
                contents.append(None)
    return contents


def is_element_hidden_or_non_content(tag: Tag) -> bool:
    """Return True if tag itself is non-visible or explicitly hidden via attributes/CSS."""
    if not tag.name:
        return False
    if tag.name.lower() in NON_VISIBLE_TAGS:
        return True
    if tag.has_attr("hidden"):
        return True
    aria_hidden = tag.get("aria-hidden")
    if isinstance(aria_hidden, str) and aria_hidden.strip().lower() == "true":
        return True
    style_attr = tag.get("style")
    if isinstance(style_attr, str) and _HIDDEN_STYLE_RE.search(style_attr):
        return True
    return False


def has_hidden_ancestor(node: object) -> bool:
    """Return True if any parent Tag of a BeautifulSoup node is hidden or non-content."""
    parent = getattr(node, "parent", None)
    while isinstance(parent, Tag):
        if is_element_hidden_or_non_content(parent):
            return True
        parent = parent.parent
    return False
