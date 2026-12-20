"""Regex and layout-aware field extractors for invoices."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from app.ocr import IngestedDocument, TextLine
from app.schemas import ExtractedField, LineItem

AMOUNT_TOKEN = r"\$?\s*([0-9]{1,3}(?:,[0-9]{3})*\.[0-9]{2}|[0-9]+\.[0-9]{2})"

# Strict patterns match clean labels and well-formed values
INVOICE_NO_STRICT = re.compile(
    r"(?:Invoice\s+Number|Inv\s*#|Ref\s*No\.?|Invoice\s*No\.?)\s*:\s*([A-Z]{2,5}-\d{4}-\d{3,6})\b",
    re.IGNORECASE,
)
INVOICE_NO_LOOSE = re.compile(
    r"(?:Invoice\s+Number|Inv\s*#|Ref\s*No\.?|Invoice\s*No\.?)\s*:\s*([^\s]{3,24})",
    re.IGNORECASE,
)

DATE_LABEL_RE = re.compile(
    r"(?:Invoice\s+Date|Issued|Date)\s*:\s*([A-Za-z]{3,9}\s+\d{1,2},?\s+\d{4}|\d{4}-\d{1,2}-\d{1,2}|\d{1,2}/\d{1,2}/\d{4})",
    re.IGNORECASE,
)

VENDOR_PREFIX_RE = re.compile(r"^\s*VENDOR\s*:\s*(.+?)(?:\s{2,}(?:TAX\s+)?INVOICE|\s*$)", re.IGNORECASE)
VENDOR_SPLIT_RE = re.compile(r"\s{2,}(?:TAX\s+)?INVOICE\s*$", re.IGNORECASE)

SUBTOTAL_RE = re.compile(
    rf"(?:Net\s+Subtotal|Sub-?Total)\s*:\s*{AMOUNT_TOKEN}",
    re.IGNORECASE,
)
TAX_RE = re.compile(
    rf"(?:VAT/Tax|Sales\s+Tax|Tax(?:\s*\([^)]*\))?)\s*:\s*{AMOUNT_TOKEN}",
    re.IGNORECASE,
)
TOTAL_STRICT_RE = re.compile(
    rf"(?:Total\s+Due|Amount\s+Due|Grand\s+Total|Balance\s+Due|Total)\s*:\s*{AMOUNT_TOKEN}",
    re.IGNORECASE,
)
TOTAL_NOISY_RE = re.compile(
    r"(?:T[0o]ta[1l]|Total\s+Due|Amount\s+Due|Grand\s+Total)\s*:\s*(\$?[\w,\.]+)",
    re.IGNORECASE,
)

LINE_ITEM_RE = re.compile(
    r"^\s*(.+?)\s{2,}(\d+(?:\.\d+)?)\s+\$?\s*([0-9,]+\.[0-9]{2})\s+\$?\s*([0-9,]+\.[0-9]{2})\s*$"
)

HEADER_SKIP_WORDS = {
    "description", "service description", "item", "qty", "units",
    "unit price", "rate", "price", "amount", "total", "line total",
    "subtotal", "sub-total", "net subtotal", "sales tax", "vat/tax",
}

DATE_FORMATS = ["%Y-%m-%d", "%m/%d/%Y", "%b %d, %Y", "%B %d, %Y", "%b %d %Y", "%B %d %Y"]


@dataclass
class RawExtraction:
    fields: dict[str, ExtractedField]
    line_items: list[LineItem]
    line_items_method: str
    line_items_pattern_strength: float
    line_items_notes: list[str] = field(default_factory=list)


def _to_float(token: str) -> float:
    return round(float(token.replace(",", "").replace("$", "").strip()), 2)


def _parse_date(raw: str) -> tuple[str | None, bool]:
    """Parse candidate date string to ISO YYYY-MM-DD.

    Returns (iso_or_raw, parsed_ok).
    """
    cleaned = re.sub(r"\s+", " ", raw.strip())
    for fmt in DATE_FORMATS:
        try:
            dt = datetime.strptime(cleaned, fmt)
            return dt.strftime("%Y-%m-%d"), True
        except ValueError:
            continue
    return cleaned, False


def _extract_invoice_number(lines: list[TextLine]) -> ExtractedField:
    for ln in lines:
        match = INVOICE_NO_STRICT.search(ln.text)
        if match:
            val = match.group(1).strip()
            return ExtractedField(
                name="invoice_number",
                value=val,
                raw_match=match.group(0).strip(),
                line_number=ln.line_number,
                method="regex_strict",
                pattern_strength=0.97,
            )

    # Fallback: label matched, but value looks non-standard or garbled
    for ln in lines:
        match = INVOICE_NO_LOOSE.search(ln.text)
        if match:
            val = match.group(1).strip()
            suspicious = any(ch in val for ch in ("?", "#", "*")) or not re.search(r"[A-Za-z]", val)
            if suspicious:
                return ExtractedField(
                    name="invoice_number",
                    value=None,
                    raw_match=match.group(0).strip(),
                    line_number=ln.line_number,
                    method="regex_garbled",
                    pattern_strength=0.18,
                    notes=[f"Corrupted invoice number token detected: '{val}'"],
                )
            return ExtractedField(
                name="invoice_number",
                value=val,
                raw_match=match.group(0).strip(),
                line_number=ln.line_number,
                method="regex_fallback",
                pattern_strength=0.68,
                notes=["Matched non-standard invoice number format."],
            )

    return ExtractedField(
        name="invoice_number",
        value=None,
        method="missing",
        pattern_strength=0.0,
        notes=["Invoice number label not found."],
    )


def _extract_date(lines: list[TextLine]) -> ExtractedField:
    for ln in lines:
        match = DATE_LABEL_RE.search(ln.text)
        if match:
            raw_val = match.group(1).strip()
            normalized, parsed_ok = _parse_date(raw_val)
            if parsed_ok:
                return ExtractedField(
                    name="invoice_date",
                    value=normalized,
                    raw_match=match.group(0).strip(),
                    line_number=ln.line_number,
                    method="regex_strict",
                    pattern_strength=0.96,
                )
            return ExtractedField(
                name="invoice_date",
                value=raw_val,
                raw_match=match.group(0).strip(),
                line_number=ln.line_number,
                method="regex_invalid_date",
                pattern_strength=0.25,
                notes=[f"Date text '{raw_val}' could not be parsed as a valid calendar date."],
            )

    return ExtractedField(
        name="invoice_date",
        value=None,
        method="missing",
        pattern_strength=0.0,
        notes=["Invoice date label not found."],
    )


def _extract_vendor_name(lines: list[TextLine]) -> ExtractedField:
    # Prefer explicit VENDOR: label (boxed template)
    for ln in lines[:8]:
        m = VENDOR_PREFIX_RE.search(ln.text)
        if m:
            vendor = m.group(1).strip()
            return ExtractedField(
                name="vendor_name",
                value=vendor,
                raw_match=ln.text.strip(),
                line_number=ln.line_number,
                method="layout_vendor_label",
                pattern_strength=0.96,
            )

    # Otherwise top header line, stripping right-aligned INVOICE banner
    for ln in lines[:4]:
        candidate = VENDOR_SPLIT_RE.sub("", ln.text).strip()
        if candidate and not re.match(r"^(?:invoice|bill to|client|tax invoice)$", candidate, re.IGNORECASE):
            return ExtractedField(
                name="vendor_name",
                value=candidate,
                raw_match=ln.text.strip(),
                line_number=ln.line_number,
                method="layout_header_top",
                pattern_strength=0.93,
            )

    return ExtractedField(
        name="vendor_name",
        value=None,
        method="missing",
        pattern_strength=0.0,
        notes=["Vendor name could not be identified in header lines."],
    )


def _extract_amount(
    lines: list[TextLine],
    name: str,
    pattern: re.Pattern[str],
    noisy_pattern: re.Pattern[str] | None = None,
    avoid_subtotal: bool = False,
) -> ExtractedField:
    hits: list[tuple[TextLine, re.Match[str]]] = []
    for ln in lines:
        if avoid_subtotal and re.search(r"sub-?total", ln.text, re.IGNORECASE):
            continue
        m = pattern.search(ln.text)
        if m:
            hits.append((ln, m))

    if hits:
        # Take the last match (summary blocks sit at the bottom)
        ln, m = hits[-1]
        val = _to_float(m.group(1))
        notes = []
        strength = 0.96
        if len(hits) > 1:
            strength = 0.80
            notes.append(f"Found {len(hits)} candidate lines for {name}; picked bottom-most.")
        return ExtractedField(
            name=name,
            value=val,
            raw_match=m.group(0).strip(),
            line_number=ln.line_number,
            method="regex_strict",
            pattern_strength=strength,
            notes=notes,
        )

    if noisy_pattern is not None:
        for ln in lines:
            if avoid_subtotal and re.search(r"sub-?total", ln.text, re.IGNORECASE):
                continue
            m = noisy_pattern.search(ln.text)
            if m:
                token = m.group(1).strip()
                return ExtractedField(
                    name=name,
                    value=None,
                    raw_match=m.group(0).strip(),
                    line_number=ln.line_number,
                    method="regex_garbled",
                    pattern_strength=0.15,
                    notes=[f"Detected garbled/OCR-degraded {name} text: '{token}'"],
                )

    return ExtractedField(
        name=name,
        value=None,
        method="missing",
        pattern_strength=0.0,
        notes=[f"{name.replace('_', ' ').title()} line not found."],
    )


def _extract_line_items(lines: list[TextLine]) -> tuple[list[LineItem], str, float, list[str]]:
    items: list[LineItem] = []
    for ln in lines:
        m = LINE_ITEM_RE.match(ln.text)
        if not m:
            continue
        desc = re.sub(r"\s+", " ", m.group(1)).strip()
        if desc.lower() in HEADER_SKIP_WORDS:
            continue
        if ":" in desc and any(k in desc.lower() for k in ("subtotal", "tax", "total", "invoice", "date")):
            continue
        qty = float(m.group(2))
        unit_price = _to_float(m.group(3))
        amount = _to_float(m.group(4))
        items.append(
            LineItem(
                description=desc,
                quantity=qty,
                unit_price=unit_price,
                amount=amount,
                line_number=ln.line_number,
            )
        )

    if items:
        return items, "layout_table_regex", 0.95, []
    return [], "missing", 0.0, ["No structured line items detected."]


def extract_invoice(doc: IngestedDocument) -> RawExtraction:
    """Extract invoice header fields, totals, and line items from an ingested document."""
    lines = doc.lines
    fields: dict[str, ExtractedField] = {
        "invoice_number": _extract_invoice_number(lines),
        "invoice_date": _extract_date(lines),
        "vendor_name": _extract_vendor_name(lines),
        "subtotal": _extract_amount(lines, "subtotal", SUBTOTAL_RE),
        "tax": _extract_amount(lines, "tax", TAX_RE),
        "total": _extract_amount(
            lines, "total", TOTAL_STRICT_RE, noisy_pattern=TOTAL_NOISY_RE, avoid_subtotal=True
        ),
    }

    # Slight base penalty when text came from OCR instead of clean embedded PDF text
    if doc.source_type == "image_tesseract_ocr":
        for f in fields.values():
            if f.pattern_strength > 0:
                f.pattern_strength = round(max(0.05, f.pattern_strength - 0.12), 3)
                f.notes.append("Extracted via Tesseract OCR (lower base confidence than embedded text).")

    line_items, li_method, li_strength, li_notes = _extract_line_items(lines)
    if doc.source_type == "image_tesseract_ocr" and li_strength > 0:
        li_strength = round(max(0.05, li_strength - 0.12), 3)
        li_notes.append("Line items parsed from OCR output.")

    return RawExtraction(
        fields=fields,
        line_items=line_items,
        line_items_method=li_method,
        line_items_pattern_strength=li_strength,
        line_items_notes=li_notes,
    )
