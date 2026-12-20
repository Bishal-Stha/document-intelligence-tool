"""End-to-end extraction pipeline: ingest -> extract -> validate -> score."""

from __future__ import annotations

from pathlib import Path

from app.confidence import score_confidence
from app.extract import extract_invoice
from app.ocr import ingest_document
from app.schemas import ExtractionResult
from app.validate import validate_invoice


def process_invoice(path: Path, filename: str | None = None) -> ExtractionResult:
    """Run the full document intelligence pipeline on a local file path."""
    doc = ingest_document(path, filename=filename)
    raw = extract_invoice(doc)
    issues = validate_invoice(raw.fields, raw.line_items)
    li_conf, li_review, overall_conf = score_confidence(
        raw.fields,
        raw.line_items_pattern_strength,
        issues,
    )

    needs_review = (
        any(f.needs_review for f in raw.fields.values())
        or li_review
        or any(i.severity == "error" for i in issues)
    )

    preview = "\n".join(line.text for line in doc.lines[:20])
    return ExtractionResult(
        filename=doc.filename,
        source_type=doc.source_type,
        page_count=doc.page_count,
        line_count=len(doc.lines),
        fields=raw.fields,
        line_items=raw.line_items,
        line_items_confidence=li_conf,
        line_items_needs_review=li_review,
        validation_issues=issues,
        overall_confidence=overall_conf,
        needs_review=needs_review,
        raw_text_preview=preview,
    )
