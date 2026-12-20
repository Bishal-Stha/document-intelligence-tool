"""Per-field calibrated confidence scoring driven by extraction and validation signals."""

from __future__ import annotations

from app.schemas import ConfidenceBand, ExtractedField, ValidationIssue

REVIEW_THRESHOLD = 0.80


def _band(score: float) -> ConfidenceBand:
    if score >= 0.85:
        return "high"
    if score >= 0.60:
        return "medium"
    return "low"


def score_confidence(
    fields: dict[str, ExtractedField],
    line_items_strength: float,
    issues: list[ValidationIssue],
) -> tuple[float, bool, float]:
    """Compute per-field confidence scores and review flags in place.

    Returns (line_items_confidence, line_items_needs_review, overall_confidence).
    """
    issues_by_field: dict[str, list[ValidationIssue]] = {}
    for issue in issues:
        issues_by_field.setdefault(issue.field, []).append(issue)

    has_subtotal_mismatch = any(i.code == "subtotal_mismatch" for i in issues)
    has_total_mismatch = any(i.code == "total_mismatch" for i in issues)

    for name, field in fields.items():
        field_issues = issues_by_field.get(name, [])

        if field.value is None or field.value == "":
            # Missing or garbled field: keep genuinely low score (0.0 for missing, <=0.22 for garbled)
            score = 0.18 if field.method == "regex_garbled" else 0.0
        else:
            score = field.pattern_strength
            # Fallback/non-standard pattern penalty
            if field.method == "regex_fallback":
                score = min(score, 0.72)

            # Apply validation-driven caps & penalties
            for issue in field_issues:
                if issue.code == "total_mismatch":
                    score = min(score, 0.42)
                    field.notes.append("Confidence capped due to subtotal + tax != total.")
                elif issue.code == "subtotal_mismatch":
                    score = min(score, 0.45)
                    field.notes.append("Confidence capped due to line items sum != subtotal.")
                elif issue.code == "invalid_date":
                    score = min(score, 0.25)
                    field.notes.append("Confidence capped due to invalid calendar date.")
                elif issue.code == "date_out_of_range":
                    score = min(score, 0.58)
                    field.notes.append("Confidence lowered due to unusual invoice year.")
                elif issue.severity == "error":
                    score = min(score, 0.35)
                else:
                    score = min(score, 0.70)

            # Cross-field arithmetic coupling: tax/subtotal lose some certainty when total disagrees
            if name in {"subtotal", "tax"} and has_total_mismatch and not has_subtotal_mismatch:
                score = min(score, 0.68)
                field.notes.append("Review recommended because total disagrees with subtotal + tax.")

        score = round(max(0.0, min(1.0, score)), 3)
        field.confidence = score
        field.confidence_band = _band(score)
        field.needs_review = (
            score < REVIEW_THRESHOLD
            or any(i.severity == "error" for i in field_issues)
            or (name == "total" and has_total_mismatch)
            or (name == "subtotal" and has_subtotal_mismatch)
        )

    # Line-items confidence
    li_issues = issues_by_field.get("line_items", [])
    li_score = line_items_strength
    if li_score <= 0:
        li_score = 0.0
    else:
        if has_subtotal_mismatch:
            li_score = min(li_score, 0.55)
        if any(i.code == "line_item_math_mismatch" for i in li_issues):
            li_score = min(li_score, 0.62)
    li_score = round(max(0.0, min(1.0, li_score)), 3)
    li_needs_review = li_score < REVIEW_THRESHOLD or has_subtotal_mismatch

    # Overall document confidence combines weakest signals with mean so one bad field stands out
    all_scores = [f.confidence for f in fields.values()] + [li_score]
    mean_score = sum(all_scores) / len(all_scores)
    min_score = min(all_scores)
    overall = round(0.65 * mean_score + 0.35 * min_score, 3)

    return li_score, li_needs_review, overall
