"""Zero-dependency pure-Python PDF 1.4 exporter for persisted SEO audit reports."""

from __future__ import annotations

import textwrap
from typing import Any, Protocol


class ExportableAudit(Protocol):
    """Minimal audit interface satisfied by SavedAuditDTO."""

    id: str
    final_url: str
    http_status_code: int
    overall_score: float | None
    is_scorable: bool
    category_scores: dict[str, Any]
    checks: dict[str, Any]
    recommendations: list[dict[str, Any]]
    created_at: Any


def _pdf_escape(text: str) -> str:
    """Escape PDF literal string delimiters and coerce safely to ASCII/Latin-1."""
    ascii_safe = text.encode("latin-1", errors="replace").decode("latin-1")
    return ascii_safe.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _wrap_lines(text: str, width: int = 86) -> list[str]:
    if not text:
        return [""]
    wrapped: list[str] = []
    for paragraph in text.splitlines() or [""]:
        chunks = textwrap.wrap(paragraph, width=width, break_long_words=True, break_on_hyphens=False)
        wrapped.extend(chunks if chunks else [""])
    return wrapped


def _build_pdf_bytes(lines: list[tuple[str, int, str]]) -> bytes:
    """Render styled text lines [(font_key, size, text), ...] into a valid PDF 1.4 document."""
    page_height = 792
    margin_top = 748
    margin_bottom = 52
    margin_left = 48

    pages_streams: list[bytes] = []
    current_ops: list[str] = []
    y = margin_top

    for font_key, size, raw_text in lines:
        line_step = size + 5
        if y - line_step < margin_bottom:
            pages_streams.append("\n".join(current_ops).encode("latin-1"))
            current_ops = []
            y = margin_top

        escaped = _pdf_escape(raw_text)
        current_ops.append(f"BT /{font_key} {size} Tf {margin_left} {y} Td ({escaped}) Tj ET")
        y -= line_step

    if current_ops or not pages_streams:
        pages_streams.append("\n".join(current_ops).encode("latin-1"))

    # Object allocation:
    # 1: Catalog, 2: Pages, 3: Helvetica, 4: Helvetica-Bold, then pairs of (Page, Content)
    objects: list[bytes] = [b""] * 5  # 1-indexed placeholder up to obj 4
    page_obj_ids: list[int] = []

    next_id = 5
    for stream_bytes in pages_streams:
        page_id = next_id
        content_id = next_id + 1
        next_id += 2
        page_obj_ids.append(page_id)

        page_dict = (
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 {page_height}] "
            f"/Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> "
            f"/Contents {content_id} 0 R >>"
        ).encode("latin-1")
        content_obj = (
            f"<< /Length {len(stream_bytes)} >>\nstream\n".encode("latin-1")
            + stream_bytes
            + b"\nendstream"
        )
        objects.append(page_dict)
        objects.append(content_obj)

    kids_str = " ".join(f"{pid} 0 R" for pid in page_obj_ids)
    objects[1] = b"<< /Type /Catalog /Pages 2 0 R >>"
    objects[2] = f"<< /Type /Pages /Kids [ {kids_str} ] /Count {len(page_obj_ids)} >>".encode("latin-1")
    objects[3] = b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"
    objects[4] = b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>"

    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets: list[int] = [0]

    for obj_id in range(1, len(objects)):
        offsets.append(len(out))
        out.extend(f"{obj_id} 0 obj\n".encode("latin-1"))
        out.extend(objects[obj_id])
        out.extend(b"\nendobj\n")

    xref_offset = len(out)
    out.extend(f"xref\n0 {len(objects)}\n".encode("latin-1"))
    out.extend(b"0000000000 65535 f \n")
    for obj_id in range(1, len(objects)):
        out.extend(f"{offsets[obj_id]:010d} 00000 n \n".encode("latin-1"))

    out.extend(
        (
            f"trailer\n<< /Size {len(objects)} /Root 1 0 R >>\n"
            f"startxref\n{xref_offset}\n%%EOF\n"
        ).encode("latin-1")
    )
    return bytes(out)


def generate_audit_pdf(audit: ExportableAudit) -> bytes:
    """Generate a structured, downloadable PDF report from a persisted audit record."""
    score_str = (
        f"{round(audit.overall_score, 2)} / 100"
        if audit.is_scorable and audit.overall_score is not None
        else "Not Scorable"
    )
    created_str = (
        audit.created_at.isoformat() if hasattr(audit.created_at, "isoformat") else str(audit.created_at)
    )

    lines: list[tuple[str, int, str]] = [
        ("F2", 16, "SEO Automation & Website Audit Report"),
        ("F1", 10, f"Audit ID: {audit.id}"),
        ("F1", 10, f"Generated: {created_str}"),
        ("F1", 10, f"HTTP Status: {audit.http_status_code}   |   Overall Score: {score_str}"),
    ]

    for chunk in _wrap_lines(f"Audited URL: {audit.final_url}", width=88):
        lines.append(("F1", 10, chunk))

    lines.append(("F1", 8, ""))
    lines.append(("F2", 13, "Category Score Breakdown"))
    for name, cat in audit.category_scores.items():
        if cat.get("is_scorable") and cat.get("earned_points") is not None:
            cat_text = f"- {name}: {cat['earned_points']} / {cat.get('max_points', cat.get('weight'))}"
        else:
            cat_text = f"- {name}: Not Applicable"
        lines.append(("F1", 10, cat_text))

    lines.append(("F1", 8, ""))
    lines.append(("F2", 13, "Check Findings"))
    for check_id, info in audit.checks.items():
        sev = info.get("severity", "NOT_CHECKED")
        title = info.get("title", check_id)
        pts = (
            f"{info['earned_points']}/{info['max_points']} pts"
            if info.get("is_applicable") and info.get("earned_points") is not None
            else "N/A"
        )
        lines.append(("F2", 10, f"[{sev}] {title} ({pts})"))
        reason = str(info.get("reason") or info.get("explanation") or "")
        for chunk in _wrap_lines(reason, width=84):
            lines.append(("F1", 9, f"  {chunk}"))

    lines.append(("F1", 8, ""))
    lines.append(("F2", 13, f"Prioritized Recommendations ({len(audit.recommendations)})"))
    if not audit.recommendations:
        lines.append(("F1", 10, "No remediation actions required."))
    else:
        for idx, rec in enumerate(audit.recommendations, start=1):
            sev = rec.get("severity", "INFO")
            title = rec.get("title") or rec.get("check_id", "")
            pts = rec.get("points_recoverable", 0)
            lines.append(("F2", 10, f"{idx}. [{sev}] {title} (+{pts} pts potential)"))
            action = str(rec.get("action", ""))
            for chunk in _wrap_lines(action, width=82):
                lines.append(("F1", 9, f"   {chunk}"))

    return _build_pdf_bytes(lines)
