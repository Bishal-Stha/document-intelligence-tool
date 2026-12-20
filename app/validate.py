"""Validation rules for extracted invoice fields and arithmetic consistency."""

from __future__ import annotations

from datetime import date, datetime

from app.schemas import ExtractedField, LineItem, ValidationIssue

ROUNDING_TOLERANCE = 0.02
REQUIRED_FIELDS = ("invoice_number", "invoice_date", "vendor_name", "subtotal", "tax", "total")


def _parse_iso_date(value: object) -> date | None:
    if not isinstance(value, str):
        return None
    try:
        return datetime.strptime(value.strip(), "%Y-%m-%d").date()
    except ValueError:
        return None


def validate_invoice(
    fields: dict[str, ExtractedField],
    line_items: list[LineItem],
    tolerance: float = ROUNDING_TOLERANCE,
) -> list[ValidationIssue]:
    """Run required-field, date sanity, and arithmetic validation checks."""
    issues: list[ValidationIssue] = []

    # 1. Required fields presence
    for key in REQUIRED_FIELDS:
        f = fields.get(key)
        if f is None or f.value is None or f.value == "":
            reason = f.notes[0] if (f and f.notes) else f"Required field '{key}' is missing."
            issues.append(
                ValidationIssue(
                    code="missing_required",
                    severity="error",
                    field=key,
                    message=reason,
                )
            )

    if not line_items:
        issues.append(
            ValidationIssue(
                code="missing_line_items",
                severity="warning",
                field="line_items",
                message="No line items were extracted.",
            )
        )

    # 2. Date parsing and sanity check
    date_field = fields.get("invoice_date")
    if date_field and date_field.value is not None:
        parsed_date = _parse_iso_date(date_field.value)
        if parsed_date is None:
            issues.append(
                ValidationIssue(
                    code="invalid_date",
                    severity="error",
                    field="invoice_date",
                    message=f"Date '{date_field.value}' is not a valid calendar date.",
                    actual=date_field.value,
                )
            )
        elif parsed_date.year < 2000 or parsed_date.year > date.today().year + 2:
            issues.append(
                ValidationIssue(
                    code="date_out_of_range",
                    severity="warning",
                    field="invoice_date",
                    message=f"Invoice date '{parsed_date.isoformat()}' is outside expected range (2000–{date.today().year + 2}).",
                    actual=parsed_date.isoformat(),
                )
            )

    # 3. Line-item internal math check: qty * unit_price == amount
    for idx, item in enumerate(line_items):
        expected_amt = round(item.quantity * item.unit_price, 2)
        if abs(expected_amt - item.amount) > tolerance:
            issues.append(
                ValidationIssue(
                    code="line_item_math_mismatch",
                    severity="warning",
                    field="line_items",
                    message=f"Line item {idx + 1} ('{item.description}') qty * unit_price ({expected_amt:.2f}) != amount ({item.amount:.2f}).",
                    expected=expected_amt,
                    actual=item.amount,
                )
            )

    # 4. Subtotal == sum(line_items)
    subtotal_val = fields["subtotal"].value if "subtotal" in fields else None
    tax_val = fields["tax"].value if "tax" in fields else None
    total_val = fields["total"].value if "total" in fields else None

    if line_items and isinstance(subtotal_val, (int, float)):
        items_sum = round(sum(item.amount for item in line_items), 2)
        if abs(items_sum - subtotal_val) > tolerance:
            issues.append(
                ValidationIssue(
                    code="subtotal_mismatch",
                    severity="error",
                    field="subtotal",
                    message=(
                        f"Printed subtotal (${subtotal_val:,.2f}) does not match "
                        f"sum of line items (${items_sum:,.2f})."
                    ),
                    expected=items_sum,
                    actual=round(float(subtotal_val), 2),
                )
            )

    # 5. Subtotal + Tax == Total
    if (
        isinstance(subtotal_val, (int, float))
        and isinstance(tax_val, (int, float))
        and isinstance(total_val, (int, float))
    ):
        expected_total = round(float(subtotal_val) + float(tax_val), 2)
        if abs(expected_total - float(total_val)) > tolerance:
            issues.append(
                ValidationIssue(
                    code="total_mismatch",
                    severity="error",
                    field="total",
                    message=(
                        f"Printed total (${float(total_val):,.2f}) does not match "
                        f"subtotal + tax (${expected_total:,.2f})."
                    ),
                    expected=expected_total,
                    actual=round(float(total_val), 2),
                )
            )

    return issues
