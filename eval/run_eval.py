"""Evaluate extraction accuracy and confidence calibration across the 24 synthetic invoices.

Saves machine-readable JSON to eval/results.json and plain-text summary to eval/results.txt.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.pipeline import process_invoice  # noqa: E402

SAMPLES_DIR = ROOT / "samples"
PDF_DIR = SAMPLES_DIR / "pdfs"
GROUND_TRUTH_PATH = SAMPLES_DIR / "ground_truth.json"
EVAL_DIR = ROOT / "eval"

SCALAR_FIELDS = ("invoice_number", "invoice_date", "vendor_name", "subtotal", "tax", "total")
ALL_FIELDS = SCALAR_FIELDS + ("line_items",)


def _values_match(field_name: str, predicted: Any, expected: Any) -> bool:
    if field_name in {"subtotal", "tax", "total"}:
        if not isinstance(predicted, (int, float)):
            return False
        return abs(float(predicted) - float(expected)) <= 0.01
    if field_name == "line_items":
        if not isinstance(predicted, list) or len(predicted) != len(expected):
            return False
        for pred_item, exp_item in zip(predicted, expected):
            if pred_item["description"].strip().lower() != exp_item["description"].strip().lower():
                return False
            if abs(float(pred_item["quantity"]) - float(exp_item["quantity"])) > 0.001:
                return False
            if abs(float(pred_item["unit_price"]) - float(exp_item["unit_price"])) > 0.01:
                return False
            if abs(float(pred_item["amount"]) - float(exp_item["amount"])) > 0.01:
                return False
        return True
    if predicted is None:
        return False
    return str(predicted).strip() == str(expected).strip()


def run_evaluation() -> dict[str, Any]:
    ground_truth = json.loads(GROUND_TRUTH_PATH.read_text(encoding="utf-8"))

    per_field: dict[str, dict[str, int]] = {
        name: {"correct": 0, "total": 0, "clean_correct": 0, "clean_total": 0, "tricky_correct": 0, "tricky_total": 0}
        for name in ALL_FIELDS
    }

    correct_confs: list[float] = []
    incorrect_confs: list[float] = []
    brier_terms: list[float] = []

    tricky_flagged = 0
    tricky_total = 0
    clean_false_review = 0
    clean_total = 0
    failures: list[dict[str, Any]] = []
    per_doc: list[dict[str, Any]] = []

    for item in ground_truth:
        pdf_path = PDF_DIR / item["filename"]
        res = process_invoice(pdf_path, filename=item["filename"])
        expected_fields = item["fields"]
        category = item["category"]

        if category == "tricky":
            tricky_total += 1
            if res.needs_review:
                tricky_flagged += 1
        else:
            clean_total += 1
            if res.needs_review:
                clean_false_review += 1

        doc_mismatches = []
        for field_name in ALL_FIELDS:
            if field_name == "line_items":
                pred_val = [li.model_dump() for li in res.line_items]
                conf = res.line_items_confidence
            else:
                pred_val = res.fields[field_name].value
                conf = res.fields[field_name].confidence

            is_correct = _values_match(field_name, pred_val, expected_fields[field_name])
            stats = per_field[field_name]
            stats["total"] += 1
            if is_correct:
                stats["correct"] += 1
                correct_confs.append(conf)
            else:
                stats["incorrect"] = stats.get("incorrect", 0) + 1
                incorrect_confs.append(conf)
                doc_mismatches.append(
                    {
                        "field": field_name,
                        "expected": expected_fields[field_name],
                        "predicted": pred_val,
                        "confidence": conf,
                    }
                )
            brier_terms.append((conf - (1.0 if is_correct else 0.0)) ** 2)

            if category == "clean":
                stats["clean_total"] += 1
                if is_correct:
                    stats["clean_correct"] += 1
            else:
                stats["tricky_total"] += 1
                if is_correct:
                    stats["tricky_correct"] += 1

        if doc_mismatches or res.validation_issues:
            failures.append(
                {
                    "id": item["id"],
                    "layout": item["layout"],
                    "category": category,
                    "tricky_reason": item.get("tricky_reason"),
                    "overall_confidence": res.overall_confidence,
                    "needs_review": res.needs_review,
                    "mismatches": doc_mismatches,
                    "validation_issues": [i.model_dump() for i in res.validation_issues],
                }
            )

        per_doc.append(
            {
                "id": item["id"],
                "layout": item["layout"],
                "category": category,
                "overall_confidence": res.overall_confidence,
                "needs_review": res.needs_review,
                "issue_count": len(res.validation_issues),
                "mismatch_count": len(doc_mismatches),
            }
        )

    field_accuracy = {}
    for name, s in per_field.items():
        field_accuracy[name] = {
            "exact_match": round(s["correct"] / s["total"], 4) if s["total"] else 0.0,
            "correct": s["correct"],
            "total": s["total"],
            "clean_exact_match": round(s["clean_correct"] / s["clean_total"], 4) if s["clean_total"] else 0.0,
            "tricky_exact_match": round(s["tricky_correct"] / s["tricky_total"], 4) if s["tricky_total"] else 0.0,
        }

    mean_correct = round(sum(correct_confs) / len(correct_confs), 4) if correct_confs else 0.0
    mean_incorrect = round(sum(incorrect_confs) / len(incorrect_confs), 4) if incorrect_confs else 0.0
    calibration_gap = round(mean_correct - mean_incorrect, 4)
    brier_score = round(sum(brier_terms) / len(brier_terms), 4) if brier_terms else 0.0

    report = {
        "document_count": len(ground_truth),
        "clean_count": clean_total,
        "tricky_count": tricky_total,
        "per_field_accuracy": field_accuracy,
        "review_routing": {
            "tricky_flagged_for_review": tricky_flagged,
            "tricky_total": tricky_total,
            "tricky_recall": round(tricky_flagged / tricky_total, 4) if tricky_total else 0.0,
            "clean_flagged_for_review": clean_false_review,
            "clean_total": clean_total,
            "clean_false_positive_rate": round(clean_false_review / clean_total, 4) if clean_total else 0.0,
        },
        "confidence_calibration": {
            "correct_field_count": len(correct_confs),
            "incorrect_field_count": len(incorrect_confs),
            "mean_confidence_correct": mean_correct,
            "mean_confidence_incorrect": mean_incorrect,
            "gap": calibration_gap,
            "brier_score": brier_score,
            "calibrated_ordering_ok": mean_correct > mean_incorrect,
        },
        "failures_and_flagged": failures,
        "documents": per_doc,
    }
    return report


def format_text_report(report: dict[str, Any]) -> str:
    lines = [
        "Document Intelligence Tool - Synthetic Evaluation Summary",
        "=" * 58,
        f"Documents: {report['document_count']} total ({report['clean_count']} clean, {report['tricky_count']} tricky)",
        "",
        f"{'Field':<18} {'All':>10} {'Clean':>10} {'Tricky':>10}",
        "-" * 50,
    ]
    for name, m in report["per_field_accuracy"].items():
        all_s = f"{m['exact_match'] * 100:5.1f}% ({m['correct']}/{m['total']})"
        cl_s = f"{m['clean_exact_match'] * 100:5.1f}%"
        tr_s = f"{m['tricky_exact_match'] * 100:5.1f}%"
        lines.append(f"{name:<18} {all_s:>12} {cl_s:>8} {tr_s:>8}")

    rr = report["review_routing"]
    cc = report["confidence_calibration"]
    lines.extend([
        "",
        "Review Routing",
        "-" * 50,
        f"Tricky invoices flagged for review: {rr['tricky_flagged_for_review']}/{rr['tricky_total']} ({rr['tricky_recall'] * 100:.1f}%)",
        f"Clean invoices falsely flagged:     {rr['clean_flagged_for_review']}/{rr['clean_total']} ({rr['clean_false_positive_rate'] * 100:.1f}%)",
        "",
        "Confidence Calibration",
        "-" * 50,
        f"Correct fields (n={cc['correct_field_count']}):   mean confidence = {cc['mean_confidence_correct']:.4f}",
        f"Incorrect fields (n={cc['incorrect_field_count']}):  mean confidence = {cc['mean_confidence_incorrect']:.4f}",
        f"Confidence gap (correct - incorrect): {cc['gap']:+.4f}",
        f"Brier score (lower is better):        {cc['brier_score']:.4f}",
        f"Correct > Incorrect check:            {'PASS' if cc['calibrated_ordering_ok'] else 'FAIL'}",
        "",
        "Flagged / Failed Documents",
        "-" * 50,
    ])
    for f in report["failures_and_flagged"]:
        lines.append(
            f"- {f['id']} ({f['layout']}, {f['tricky_reason']}): overall_conf={f['overall_confidence']:.3f}, needs_review={f['needs_review']}"
        )
        for m in f["mismatches"]:
            lines.append(
                f"    extraction miss [{m['field']}]: predicted={m['predicted']!r} expected={m['expected']!r} conf={m['confidence']:.3f}"
            )
        for iss in f["validation_issues"]:
            lines.append(f"    validation [{iss['code']}] {iss['field']}: {iss['message']}")

    return "\n".join(lines) + "\n"


def main() -> None:
    EVAL_DIR.mkdir(parents=True, exist_ok=True)
    report = run_evaluation()
    json_path = EVAL_DIR / "results.json"
    txt_path = EVAL_DIR / "results.txt"
    json_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    txt_content = format_text_report(report)
    txt_path.write_text(txt_content, encoding="utf-8")
    print(txt_content)


if __name__ == "__main__":
    main()
