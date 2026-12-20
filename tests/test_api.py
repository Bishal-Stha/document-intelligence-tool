"""API integration tests including privacy temp-file cleanup and export."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.main import app

ROOT = Path(__file__).resolve().parent.parent
PDF_DIR = ROOT / "samples" / "pdfs"

client = TestClient(app)


def test_health_endpoint() -> None:
    res = client.get("/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["sample_count"] == 24
    assert isinstance(body["tesseract_available"], bool)


def test_samples_list_and_extract() -> None:
    res = client.get("/samples")
    assert res.status_code == 200
    samples = res.json()
    assert len(samples) == 24
    assert sum(1 for s in samples if s["category"] == "tricky") == 4

    ext = client.post("/samples/inv_01/extract")
    assert ext.status_code == 200
    data = ext.json()
    assert data["filename"] == "inv_01.pdf"
    assert data["needs_review"] is False
    assert data["fields"]["vendor_name"]["value"] == "Alderbrook Cloud Systems"


def test_sample_path_traversal_and_not_found() -> None:
    assert client.post("/samples/..%2Fsecret/extract").status_code in (400, 404)
    assert client.post("/samples/bad!id/extract").status_code == 400
    assert client.post("/samples/inv_99/extract").status_code == 404


def test_extract_upload_and_temp_file_cleanup(tmp_path: Path, monkeypatch) -> None:
    temp_dir = tmp_path / "uploads"
    monkeypatch.setenv("TEMP_UPLOAD_DIR", str(temp_dir))

    pdf_bytes = (PDF_DIR / "inv_02.pdf").read_bytes()
    res = client.post(
        "/extract",
        files={"file": ("inv_02.pdf", pdf_bytes, "application/pdf")},
    )
    assert res.status_code == 200
    assert res.headers.get("X-Temp-Deleted") == "true"
    assert res.json()["fields"]["total"]["value"] is not None
    # Verify temporary directory contains zero leftover files
    assert list(temp_dir.iterdir()) == []


def test_extract_cleans_up_temp_file_on_corrupt_pdf(tmp_path: Path, monkeypatch) -> None:
    temp_dir = tmp_path / "uploads"
    monkeypatch.setenv("TEMP_UPLOAD_DIR", str(temp_dir))

    res = client.post(
        "/extract",
        files={"file": ("broken.pdf", b"%PDF-1.4 corrupted garbage bytes", "application/pdf")},
    )
    assert res.status_code == 422
    assert list(temp_dir.iterdir()) == []


def test_wrong_file_type_rejected_415() -> None:
    res = client.post(
        "/extract",
        files={"file": ("notes.txt", b"hello world", "text/plain")},
    )
    assert res.status_code == 415


def test_oversized_upload_rejected_413(monkeypatch) -> None:
    monkeypatch.setenv("MAX_UPLOAD_MB", "0.001")  # ~1 KB limit
    res = client.post(
        "/extract",
        files={"file": ("big.pdf", b"%PDF-1.4" + b"0" * 4096, "application/pdf")},
    )
    assert res.status_code == 413


def test_image_upload_without_tesseract_returns_503() -> None:
    png_bytes = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
    with patch("app.ocr.get_tesseract_path", return_value=None):
        res = client.post(
            "/extract",
            files={"file": ("receipt.png", png_bytes, "image/png")},
        )
    assert res.status_code == 503
    assert "Tesseract" in res.json()["detail"]


def test_export_csv_includes_fields_and_neutralizes_formulas() -> None:
    payload = {
        "filename": "inv_01.pdf",
        "fields": {
            "invoice_number": {"value": "INV-2025-1040", "confidence": 0.97},
            "invoice_date": {"value": "2025-01-01", "confidence": 0.96},
            "vendor_name": {"value": "=CMD('calc')", "confidence": 0.93},
            "subtotal": {"value": 100.0, "confidence": 0.96},
            "tax": {"value": 8.0, "confidence": 0.96},
            "total": {"value": 108.0, "confidence": 0.96},
        },
        "line_items": [
            {"description": "Hosting", "quantity": 2, "unit_price": 50.0, "amount": 100.0}
        ],
        "validation_issues": [],
        "needs_review": False,
        "overall_confidence": 0.955,
    }
    res = client.post("/export/csv", json=payload)
    assert res.status_code == 200
    assert "text/csv" in res.headers["content-type"]
    text = res.text
    assert "INV-2025-1040" in text
    assert "Hosting" in text
    assert "'=CMD('calc')" in text
