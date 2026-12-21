"""FastAPI service for invoice extraction, sample testing, and CSV export."""

from __future__ import annotations

import csv
import io
import json
import os
import re
import tempfile
from pathlib import Path
from typing import Any

from fastapi import APIRouter, FastAPI, File, HTTPException, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse

from app.ocr import (
    DocumentIngestionError,
    get_max_upload_bytes,
    is_tesseract_available,
    validate_upload_metadata,
)
from app.pipeline import process_invoice
from app.schemas import ExportPayload, ExtractionResult, SampleInfo

ROOT = Path(__file__).resolve().parent.parent
SAMPLES_DIR = ROOT / "samples"
PDF_DIR = SAMPLES_DIR / "pdfs"
GROUND_TRUTH_PATH = SAMPLES_DIR / "ground_truth.json"

SAFE_SAMPLE_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{1,40}$")

app = FastAPI(
    title="Document Intelligence Tool",
    version="0.1.0",
    description=(
        "Invoice extraction API with embedded PDF text extraction, pluggable Tesseract OCR hook, "
        "validation rules, calibrated per-field confidence, and immediate temp-file deletion."
    ),
)

allowed_origins_env = os.getenv(
    "ALLOWED_ORIGINS",
    "http://localhost:5173,http://127.0.0.1:5173",
)
allowed_origins = [o.strip() for o in allowed_origins_env.split(",") if o.strip()]

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
    expose_headers=["X-Temp-Deleted", "Content-Disposition"],
)


def _load_sample_index() -> list[dict[str, Any]]:
    if not GROUND_TRUTH_PATH.exists():
        return []
    return json.loads(GROUND_TRUTH_PATH.read_text(encoding="utf-8"))


def _get_temp_dir() -> str:
    custom = os.getenv("TEMP_UPLOAD_DIR", "").strip()
    if custom:
        try:
            Path(custom).mkdir(parents=True, exist_ok=True)
            return custom
        except OSError:
            pass
    if Path("/tmp").is_dir():
        return "/tmp"
    return tempfile.gettempdir()


router = APIRouter()


@router.get("/health")
def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "version": app.version,
        "tesseract_available": is_tesseract_available(),
        "max_upload_mb": round(get_max_upload_bytes() / (1024 * 1024), 2),
        "sample_count": len(_load_sample_index()),
    }


@router.get("/samples", response_model=list[SampleInfo])
def list_samples() -> list[SampleInfo]:
    items = _load_sample_index()
    return [
        SampleInfo(
            id=item["id"],
            filename=item["filename"],
            layout=item["layout"],
            category=item["category"],
            tricky_reason=item.get("tricky_reason"),
        )
        for item in items
    ]


@router.post("/samples/{sample_id}/extract", response_model=ExtractionResult)
def extract_sample(sample_id: str) -> ExtractionResult:
    if not SAFE_SAMPLE_ID_RE.match(sample_id):
        raise HTTPException(status_code=400, detail="Invalid sample id.")

    matches = [s for s in _load_sample_index() if s["id"] == sample_id]
    if not matches:
        raise HTTPException(status_code=404, detail=f"Sample '{sample_id}' not found.")

    pdf_path = (PDF_DIR / matches[0]["filename"]).resolve()
    if not str(pdf_path).startswith(str(PDF_DIR.resolve())) or not pdf_path.exists():
        raise HTTPException(status_code=404, detail=f"Sample file for '{sample_id}' is missing.")

    try:
        return process_invoice(pdf_path, filename=matches[0]["filename"])
    except DocumentIngestionError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.post("/extract", response_model=ExtractionResult)
async def extract_upload(response: Response, file: UploadFile = File(...)) -> ExtractionResult:
    filename = Path(file.filename or "upload").name
    content = await file.read()

    try:
        ext = validate_upload_metadata(
            filename=filename,
            content_type=file.content_type,
            size_bytes=len(content),
            head_bytes=content[:16],
        )
    except DocumentIngestionError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    tmp_path: Path | None = None
    try:
        fd, raw_path = tempfile.mkstemp(
            prefix="docintel_",
            suffix=ext,
            dir=_get_temp_dir(),
        )
        tmp_path = Path(raw_path)
        with os.fdopen(fd, "wb") as handle:
            handle.write(content)

        result = process_invoice(tmp_path, filename=filename)
        response.headers["X-Temp-Deleted"] = "true"
        return result
    except DocumentIngestionError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    finally:
        # Privacy-first guarantee: always delete the temporary upload immediately
        if tmp_path is not None:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass


def _csv_safe(value: Any) -> str:
    """Prevent CSV formula injection in spreadsheet tools."""
    text = "" if value is None else str(value)
    if text and text[0] in ("=", "+", "-", "@"):
        return f"'{text}"
    return text


@router.post("/export/csv")
def export_csv(payload: ExportPayload) -> StreamingResponse:
    buf = io.StringIO()
    writer = csv.writer(buf)

    writer.writerow(["section", "key_or_description", "value_or_amount", "quantity", "unit_price", "notes"])
    writer.writerow(["meta", "filename", _csv_safe(payload.filename), "", "", ""])
    writer.writerow(["meta", "needs_review", str(payload.needs_review).lower(), "", "", ""])
    writer.writerow([
        "meta",
        "overall_confidence",
        "" if payload.overall_confidence is None else f"{payload.overall_confidence:.3f}",
        "",
        "",
        "",
    ])

    for key in ("invoice_number", "invoice_date", "vendor_name", "subtotal", "tax", "total"):
        raw = payload.fields.get(key)
        if isinstance(raw, dict):
            val = raw.get("value")
            note = f"confidence={raw.get('confidence', '')}"
        else:
            val = raw
            note = ""
        writer.writerow(["field", key, _csv_safe(val), "", "", note])

    for item in payload.line_items:
        writer.writerow([
            "line_item",
            _csv_safe(item.description),
            f"{item.amount:.2f}",
            f"{item.quantity:g}",
            f"{item.unit_price:.2f}",
            "",
        ])

    for issue in payload.validation_issues:
        writer.writerow([
            "validation",
            issue.code,
            issue.severity,
            "",
            "",
            _csv_safe(f"{issue.field}: {issue.message}"),
        ])

    safe_stem = re.sub(r"[^a-zA-Z0-9_-]+", "_", Path(payload.filename).stem).strip("_") or "invoice"
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{safe_stem}_reviewed.csv"'},
    )


app.include_router(router)
app.include_router(router, prefix="/api")
