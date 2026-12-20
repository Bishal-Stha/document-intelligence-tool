"""Pydantic schemas for extracted invoices, validation issues, and API responses."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

ConfidenceBand = Literal["high", "medium", "low"]
IssueSeverity = Literal["error", "warning"]


class LineItem(BaseModel):
    description: str
    quantity: float
    unit_price: float
    amount: float
    line_number: int | None = None


class ExtractedField(BaseModel):
    name: str
    value: Any = None
    raw_match: str | None = None
    line_number: int | None = None
    method: str = "missing"
    pattern_strength: float = Field(default=0.0, ge=0.0, le=1.0)
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    confidence_band: ConfidenceBand = "low"
    needs_review: bool = True
    notes: list[str] = Field(default_factory=list)


class ValidationIssue(BaseModel):
    code: str
    severity: IssueSeverity
    field: str
    message: str
    expected: Any = None
    actual: Any = None


class ExtractionResult(BaseModel):
    filename: str
    source_type: Literal["pdf_embedded_text", "image_tesseract_ocr"]
    page_count: int
    line_count: int
    fields: dict[str, ExtractedField]
    line_items: list[LineItem]
    line_items_confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    line_items_needs_review: bool = True
    validation_issues: list[ValidationIssue] = Field(default_factory=list)
    overall_confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    needs_review: bool = True
    raw_text_preview: str = ""
    privacy_note: str = "Uploaded file deleted immediately after extraction."


class SampleInfo(BaseModel):
    id: str
    filename: str
    layout: str
    category: Literal["clean", "tricky"]
    tricky_reason: str | None = None


class ExportPayload(BaseModel):
    filename: str = "invoice"
    fields: dict[str, Any] = Field(default_factory=dict)
    line_items: list[LineItem] = Field(default_factory=list)
    validation_issues: list[ValidationIssue] = Field(default_factory=list)
    needs_review: bool = False
    overall_confidence: float | None = None
