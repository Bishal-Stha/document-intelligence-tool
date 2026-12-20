"""Tests verifying evaluation metrics and confidence calibration ordering."""

from __future__ import annotations

from eval.run_eval import run_evaluation


def test_eval_calibration_and_tricky_routing() -> None:
    report = run_evaluation()
    assert report["document_count"] == 24
    assert report["clean_count"] == 20
    assert report["tricky_count"] == 4

    # All clean invoices should avoid false-positive review flags
    rr = report["review_routing"]
    assert rr["tricky_flagged_for_review"] == 4
    assert rr["clean_flagged_for_review"] == 0

    # Honest confidence calibration: correct fields must score clearly higher than wrong fields
    cc = report["confidence_calibration"]
    assert cc["incorrect_field_count"] >= 4
    assert cc["mean_confidence_correct"] > cc["mean_confidence_incorrect"]
    assert cc["gap"] >= 0.50
    assert cc["calibrated_ordering_ok"] is True
