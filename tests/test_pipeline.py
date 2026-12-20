"""Unit tests for extraction, validation, confidence scoring, and OCR adapter."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from unittest.mock import patch

import pytest

from app.confidence import score_confidence
from app.ocr import OcrUnavailableError, ingest_document
from app.pipeline import process_invoice
from app.schemas import ExtractedField, LineItem
from app.validate import validate_invoice

ROOT = Path(__file__).resolve().parent.parent
PDF_DIR = ROOT / "samples" / "pdfs"
GROUND_TRUTH = json.loads((ROOT / "samples" / "ground_truth.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("sample", [s for s in GROUND_TRUTH if s["category"] == "clean"])
def test_clean_invoices_extract_accurately_across_layouts(sample: dict) -> None:
    result = process_invoice(PDF_DIR / sample["filename"], filename=sample["filename"])
    exp = sample["fields"]

    assert result.fields["invoice_number"].value == exp["invoice_number"]
    assert result.fields["invoice_date"].value == exp["invoice_date"]
    assert result.fields["vendor_name"].value == exp["vendor_name"]
    assert abs(result.fields["subtotal"].value - exp["subtotal"]) <= 0.01
    assert abs(result.fields["tax"].value - exp["tax"]) <= 0.01
    assert abs(result.fields["total"].value - exp["total"]) <= 0.01
    assert len(result.line_items) == len(exp["line_items"])
    assert not result.validation_issues
    assert not result.needs_review
    assert result.overall_confidence >= 0.85


def test_tricky_total_mismatch_is_caught_and_confidence_capped() -> None:
    result = process_invoice(PDF_DIR / "inv_21.pdf", filename="inv_21.pdf")
    codes = {i.code for i in result.validation_issues}
    assert "total_mismatch" in codes
    assert result.needs_review is True
    assert result.fields["total"].confidence <= 0.45
    assert result.fields["total"].needs_review is True


def test_tricky_subtotal_mismatch_is_caught_and_capped() -> None:
    result = process_invoice(PDF_DIR / "inv_22.pdf", filename="inv_22.pdf")
    codes = {i.code for i in result.validation_issues}
    assert "subtotal_mismatch" in codes
    assert result.needs_review is True
    assert result.fields["subtotal"].confidence <= 0.45
    assert result.line_items_needs_review is True


def test_tricky_garbled_number_and_invalid_date_flagged() -> None:
    result = process_invoice(PDF_DIR / "inv_23.pdf", filename="inv_23.pdf")
    codes = {i.code for i in result.validation_issues}
    assert "missing_required" in codes
    assert "invalid_date" in codes
    assert result.fields["invoice_number"].value is None
    assert result.fields["invoice_number"].confidence <= 0.25
    assert result.fields["invoice_date"].confidence <= 0.30
    assert result.needs_review is True


def test_tricky_missing_tax_and_garbled_total_flagged() -> None:
    result = process_invoice(PDF_DIR / "inv_24.pdf", filename="inv_24.pdf")
    assert result.fields["tax"].value is None
    assert result.fields["tax"].confidence == 0.0
    assert result.fields["total"].value is None
    assert result.fields["total"].confidence <= 0.25
    assert result.needs_review is True


def test_date_out_of_range_warning() -> None:
    fields = {
        "invoice_number": ExtractedField(name="invoice_number", value="INV-1992-001", pattern_strength=0.95),
        "invoice_date": ExtractedField(name="invoice_date", value="1992-05-10", pattern_strength=0.95),
        "vendor_name": ExtractedField(name="vendor_name", value="Acme Co", pattern_strength=0.95),
        "subtotal": ExtractedField(name="subtotal", value=100.0, pattern_strength=0.95),
        "tax": ExtractedField(name="tax", value=10.0, pattern_strength=0.95),
        "total": ExtractedField(name="total", value=110.0, pattern_strength=0.95),
    }
    items = [LineItem(description="Service", quantity=1, unit_price=100.0, amount=100.0)]
    issues = validate_invoice(fields, items)
    assert any(i.code == "date_out_of_range" for i in issues)

    score_confidence(fields, 0.95, issues)
    assert fields["invoice_date"].confidence <= 0.60
    assert fields["invoice_date"].needs_review is True


def test_image_ingestion_without_tesseract_raises_helpful_error(tmp_path: Path) -> None:
    img = tmp_path / "scan.png"
    img.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 32)
    with patch("app.ocr.get_tesseract_path", return_value=None):
        with pytest.raises(OcrUnavailableError) as exc_info:
            ingest_document(img, filename="scan.png")
    assert "Tesseract OCR is not installed" in exc_info.value.message


def test_image_ingestion_with_mocked_tesseract_succeeds(tmp_path: Path) -> None:
    img = tmp_path / "scan.png"
    img.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 32)
    fake_proc = subprocess.CompletedProcess(
        args=["tesseract"],
        returncode=0,
        stdout="Mock Vendor LLC\nInvoice Number: INV-2026-9999\nInvoice Date: 2026-04-01\n",
        stderr="",
    )
    with patch("app.ocr.get_tesseract_path", return_value="/usr/bin/tesseract"), patch(
        "app.ocr.subprocess.run", return_value=fake_proc
    ):
        doc = ingest_document(img, filename="scan.png")
    assert doc.source_type == "image_tesseract_ocr"
    assert len(doc.lines) == 3
