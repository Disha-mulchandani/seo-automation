"""Structured data (JSON-LD, Microdata, RDFa) extraction and validation."""

from __future__ import annotations

import json
from typing import Any

from bs4 import BeautifulSoup

from app.seo.models import CheckResult


def _collect_jsonld_types(node: Any, types: list[str]) -> None:
    if isinstance(node, list):
        for item in node:
            _collect_jsonld_types(item, types)
        return
    if not isinstance(node, dict):
        return

    raw_type = node.get("@type")
    if isinstance(raw_type, str) and raw_type.strip():
        types.append(raw_type.strip())
    elif isinstance(raw_type, list):
        for entry in raw_type:
            if isinstance(entry, str) and entry.strip():
                types.append(entry.strip())

    graph = node.get("@graph")
    if graph is not None:
        _collect_jsonld_types(graph, types)


def analyze_structured_data(soup: BeautifulSoup) -> CheckResult:
    """Detect JSON-LD, Microdata, and RDFa structured data without altering fetching or scoring."""
    jsonld_scripts = []
    for script in soup.find_all("script"):
        script_type = script.get("type")
        if isinstance(script_type, str):
            mime = script_type.split(";", 1)[0].strip().lower()
            if mime == "application/ld+json":
                jsonld_scripts.append(script)

    valid_jsonld_count = 0
    malformed_jsonld_count = 0
    jsonld_types: list[str] = []

    for script in jsonld_scripts:
        raw_text = (script.string or script.get_text() or "").strip()
        if not raw_text:
            malformed_jsonld_count += 1
            continue
        try:
            parsed = json.loads(raw_text)
        except json.JSONDecodeError:
            malformed_jsonld_count += 1
            continue
        valid_jsonld_count += 1
        _collect_jsonld_types(parsed, jsonld_types)

    microdata_tags = soup.find_all(attrs={"itemscope": True})
    microdata_types: list[str] = []
    for tag in microdata_tags:
        itemtype = tag.get("itemtype")
        if isinstance(itemtype, str) and itemtype.strip():
            microdata_types.append(itemtype.strip())

    rdfa_tags = soup.find_all(attrs={"typeof": True})
    rdfa_types: list[str] = []
    for tag in rdfa_tags:
        typeof_val = tag.get("typeof")
        if isinstance(typeof_val, str) and typeof_val.strip():
            rdfa_types.append(typeof_val.strip())

    unique_jsonld_types = list(dict.fromkeys(jsonld_types))
    unique_microdata_types = list(dict.fromkeys(microdata_types))
    unique_rdfa_types = list(dict.fromkeys(rdfa_types))

    total_detected = valid_jsonld_count + len(microdata_tags) + len(rdfa_tags)
    exists = len(jsonld_scripts) > 0 or len(microdata_tags) > 0 or len(rdfa_tags) > 0

    metrics = {
        "jsonld_count": len(jsonld_scripts),
        "valid_jsonld_count": valid_jsonld_count,
        "malformed_jsonld_count": malformed_jsonld_count,
        "microdata_count": len(microdata_tags),
        "rdfa_count": len(rdfa_tags),
        "detected_types_count": len(unique_jsonld_types)
        + len(unique_microdata_types)
        + len(unique_rdfa_types),
    }
    value = (
        {
            "jsonld_types": unique_jsonld_types,
            "microdata_types": unique_microdata_types,
            "rdfa_types": unique_rdfa_types,
        }
        if exists
        else None
    )

    if malformed_jsonld_count > 0:
        return CheckResult(
            check_id="structured_data",
            title="Structured Data (Schema.org)",
            exists=True,
            value=value,
            metrics=metrics,
            status="warning",
            severity="low",
            explanation=(
                f"Detected {malformed_jsonld_count} malformed JSON-LD <script> block(s) "
                f"alongside {valid_jsonld_count} valid JSON-LD block(s)."
            ),
            recommendation="Fix JSON syntax errors in application/ld+json blocks so crawlers can parse schema markup.",
        )

    if total_detected == 0:
        return CheckResult(
            check_id="structured_data",
            title="Structured Data (Schema.org)",
            exists=False,
            value=None,
            metrics=metrics,
            status="info",
            severity="none",
            explanation=(
                "No JSON-LD, Microdata, or RDFa structured data was detected. Structured data is "
                "optional and supports rich-result eligibility rather than acting as a direct ranking signal."
            ),
            recommendation="Consider adding Schema.org JSON-LD markup where rich snippets apply (e.g., Article, Product, FAQ).",
        )

    return CheckResult(
        check_id="structured_data",
        title="Structured Data (Schema.org)",
        exists=True,
        value=value,
        metrics=metrics,
        status="pass",
        severity="none",
        explanation=(
            f"Detected valid structured data ({valid_jsonld_count} JSON-LD, "
            f"{len(microdata_tags)} Microdata, {len(rdfa_tags)} RDFa)."
        ),
        recommendation=None,
    )
