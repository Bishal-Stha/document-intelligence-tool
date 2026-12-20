"""Document ingestion and pluggable OCR adapter.

Fast path extracts embedded text from PDFs with layout/line structure via pypdf.
For image uploads (PNG/JPG), delegates to Tesseract CLI if installed; otherwise
raises a clear error explaining that Tesseract is optional.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pypdf import PdfReader
from pypdf.errors import PdfReadError

ALLOWED_EXTENSIONS = {".pdf", ".png", ".jpg", ".jpeg"}
ALLOWED_CONTENT_TYPES = {
    "application/pdf",
    "image/png",
    "image/jpeg",
    "application/octet-stream",
}

DEFAULT_MAX_UPLOAD_MB = 10


class DocumentIngestionError(Exception):
    """Raised when an uploaded file fails type, size, or parsing checks."""

    def __init__(self, message: str, status_code: int = 422) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


class OcrUnavailableError(DocumentIngestionError):
    """Raised when OCR is needed for an image but Tesseract is not installed."""

    def __init__(
        self,
        message: str = (
            "Tesseract OCR is not installed in this environment. "
            "Upload a PDF with embedded text, or install `tesseract-ocr` "
            "(and optionally set TESSERACT_CMD) to process PNG/JPG scans."
        ),
    ) -> None:
        super().__init__(message, status_code=503)


@dataclass
class TextLine:
    page: int
    line_number: int
    text: str


@dataclass
class IngestedDocument:
    filename: str
    source_type: Literal["pdf_embedded_text", "image_tesseract_ocr"]
    page_count: int
    lines: list[TextLine]
    raw_text: str


def get_max_upload_bytes() -> int:
    mb = float(os.getenv("MAX_UPLOAD_MB", str(DEFAULT_MAX_UPLOAD_MB)))
    return int(mb * 1024 * 1024)


def get_tesseract_path() -> str | None:
    cmd = os.getenv("TESSERACT_CMD", "tesseract")
    return shutil.which(cmd)


def is_tesseract_available() -> bool:
    return get_tesseract_path() is not None


def validate_upload_metadata(
    filename: str,
    content_type: str | None,
    size_bytes: int,
    head_bytes: bytes = b"",
) -> str:
    """Validate extension, MIME type, size limit, and magic header bytes."""
    ext = Path(filename or "").suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise DocumentIngestionError(
            f"Unsupported file type '{ext or 'unknown'}'. Allowed: PDF, PNG, JPG.",
            status_code=415,
        )

    if content_type and content_type.lower() not in ALLOWED_CONTENT_TYPES:
        raise DocumentIngestionError(
            f"Unsupported MIME type '{content_type}'. Allowed: PDF, PNG, JPG.",
            status_code=415,
        )

    max_bytes = get_max_upload_bytes()
    if size_bytes <= 0:
        raise DocumentIngestionError("Uploaded file is empty.", status_code=422)
    if size_bytes > max_bytes:
        raise DocumentIngestionError(
            f"File exceeds {max_bytes / (1024 * 1024):.0f} MB limit.",
            status_code=413,
        )

    if head_bytes:
        if ext == ".pdf" and not head_bytes.startswith(b"%PDF"):
            raise DocumentIngestionError("File extension is .pdf but content is not a valid PDF.", status_code=422)
        if ext == ".png" and not head_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
            raise DocumentIngestionError("File extension is .png but content is not a valid PNG.", status_code=422)
        if ext in {".jpg", ".jpeg"} and not head_bytes.startswith(b"\xff\xd8\xff"):
            raise DocumentIngestionError("File extension is .jpg/.jpeg but content is not a valid JPEG.", status_code=422)

    return ext


def _extract_pdf_text(path: Path, filename: str) -> IngestedDocument:
    try:
        reader = PdfReader(str(path))
    except (PdfReadError, Exception) as exc:
        raise DocumentIngestionError(f"Could not parse PDF: {exc}", status_code=422) from exc

    if not reader.pages:
        raise DocumentIngestionError("PDF contains zero pages.", status_code=422)

    lines: list[TextLine] = []
    chunks: list[str] = []
    global_line = 0

    for page_idx, page in enumerate(reader.pages, start=1):
        try:
            text = page.extract_text(extraction_mode="layout") or ""
        except Exception:
            text = page.extract_text() or ""
        chunks.append(text)
        for raw_line in text.splitlines():
            cleaned = raw_line.rstrip()
            if cleaned.strip():
                global_line += 1
                lines.append(TextLine(page=page_idx, line_number=global_line, text=cleaned))

    full_text = "\n".join(chunks).strip()
    if not full_text:
        # Scanned/image-only PDF fallback note
        if is_tesseract_available():
            raise DocumentIngestionError(
                "PDF has no embedded text layer. Convert pages to PNG/JPG to run Tesseract OCR.",
                status_code=422,
            )
        raise OcrUnavailableError(
            "PDF has no embedded text layer (likely a scan) and Tesseract OCR is not installed."
        )

    return IngestedDocument(
        filename=filename,
        source_type="pdf_embedded_text",
        page_count=len(reader.pages),
        lines=lines,
        raw_text=full_text,
    )


def _extract_image_ocr(path: Path, filename: str) -> IngestedDocument:
    tesseract = get_tesseract_path()
    if not tesseract:
        raise OcrUnavailableError()

    try:
        proc = subprocess.run(
            [tesseract, str(path), "stdout", "--psm", "6"],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise DocumentIngestionError("Tesseract OCR timed out after 30 seconds.", status_code=504) from exc
    except OSError as exc:
        raise OcrUnavailableError(f"Failed to launch Tesseract OCR: {exc}") from exc

    if proc.returncode != 0:
        err = (proc.stderr or "").strip() or f"exit code {proc.returncode}"
        raise DocumentIngestionError(f"Tesseract OCR failed: {err}", status_code=422)

    raw_text = proc.stdout or ""
    lines = [
        TextLine(page=1, line_number=idx, text=line.rstrip())
        for idx, line in enumerate((ln for ln in raw_text.splitlines() if ln.strip()), start=1)
    ]
    return IngestedDocument(
        filename=filename,
        source_type="image_tesseract_ocr",
        page_count=1,
        lines=lines,
        raw_text=raw_text.strip(),
    )


def ingest_document(path: Path, filename: str | None = None) -> IngestedDocument:
    """Read embedded PDF text or invoke optional Tesseract OCR for images."""
    display_name = filename or path.name
    ext = path.suffix.lower()
    if ext == ".pdf":
        return _extract_pdf_text(path, display_name)
    if ext in {".png", ".jpg", ".jpeg"}:
        return _extract_image_ocr(path, display_name)
    raise DocumentIngestionError(
        f"Unsupported file type '{ext or 'unknown'}'. Allowed: PDF, PNG, JPG.",
        status_code=415,
    )
