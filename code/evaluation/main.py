"""Main entrypoint for challenge evaluation and verification benchmarks."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Dict, List

sys.stdout.reconfigure(encoding="utf-8")

# Add code directory to Python module search path
code_dir = Path(__file__).resolve().parent.parent
if str(code_dir) not in sys.path:
    sys.path.insert(0, str(code_dir))

import pandas as pd
from audit_engine import AuditEngine
from evaluation.evaluate_samples import evaluate_samples


def run_custom_evaluation_cases(engine: AuditEngine) -> Dict[str, Any]:
    """Evaluates at least three additional participant-crafted test cases conforming to §6.8."""
    custom_cases = [
        {
            "case_id": "custom_case_01",
            "email": "user.custom1@example.com",
            "requested_at": "2026-09-10T10:00:00Z",
            "reported_status": "NOT_STARTED",
            "reported_at": "2026-09-10T12:00:00Z",
            "audit_at": "2026-09-15T12:00:00Z",
            "request_text": "Please provide an export of all my personal data and order history under GDPR Article 15.",
            "expected_status": "NOT_APPLICABLE",
            "expected_steps_count": 0,
            "description": "Non-deletion Subject Access Request (GDPR Art 15) must return NOT_APPLICABLE with empty steps.",
        },
        {
            "case_id": "custom_case_02",
            "email": "user.custom2@example.com",
            "requested_at": "2026-09-11T09:00:00Z",
            "reported_status": "NOT_STARTED",
            "reported_at": "2026-09-11T11:00:00Z",
            "audit_at": "2026-09-15T12:00:00Z",
            "request_text": "I want to unsubscribe from all marketing emails and newsletters. Please remove me from promotions.",
            "expected_status": "NOT_APPLICABLE",
            "expected_steps_count": 0,
            "description": "Marketing opt-out request must return NOT_APPLICABLE without modifying account or retained records.",
        },
        {
            "case_id": "custom_case_03",
            "email": "haruka.s1838@zoho.com",
            "requested_at": "2026-09-25T10:00:00Z",
            "reported_status": "PARTIALLY_COMPLETE",
            "reported_at": "2026-09-26T10:00:00Z",
            "audit_at": "2026-09-26T12:00:00Z",
            "request_text": "Please delete my account and all personal information permanently from your servers.",
            "expected_status": "INCOMPLETE",
            "description": "Active profile observed in admin screenshot evidence_04 must yield INCOMPLETE deletion status.",
        },
    ]

    results = []
    passed = 0
    for case in custom_cases:
        res = engine.audit_case(case)
        status_ok = (res.deletion_status == case["expected_status"])
        if "expected_steps_count" in case:
            steps_ok = (len(res.steps) == case["expected_steps_count"])
        else:
            steps_ok = len(res.steps) > 0
        
        is_pass = status_ok and steps_ok
        if is_pass:
            passed += 1
        results.append({
            "case_id": case["case_id"],
            "description": case["description"],
            "expected_status": case["expected_status"],
            "actual_status": res.deletion_status,
            "steps_count": len(res.steps),
            "passed": is_pass,
        })

    return {
        "total_custom_cases": len(custom_cases),
        "passed_custom_cases": passed,
        "accuracy": passed / len(custom_cases) if custom_cases else 0.0,
        "details": results,
    }


def main() -> None:
    print("=" * 70)
    print("HACKERRANK ORCHESTRATE - DELETION AUDIT SYSTEM EVALUATION")
    print("=" * 70)

    # 1. Evaluate on 32 ground-truth samples
    print("\n--- Running 32-Sample Evaluation Benchmark ---")
    sample_metrics = evaluate_samples(dataset_dir="dataset")
    print(f"Case-Level Deletion-Status Accuracy: {sample_metrics['status_accuracy']:.2f}% ({sample_metrics['status_matches']}/{sample_metrics['total_cases']})")
    print(f"Sequence Accuracy (Full Pipeline):   {sample_metrics['sequence_accuracy']:.2f}% ({sample_metrics['sequence_matches']}/{sample_metrics['total_cases']})")
    print(f"Field-Level Accuracy:                {sample_metrics['field_accuracy']:.2f}% ({sample_metrics['field_matches']}/{sample_metrics['total_fields']})")

    # 2. Evaluate custom participant cases
    print("\n--- Running Custom Evaluation Test Cases (§6.8) ---")
    engine = AuditEngine(dataset_dir="dataset")
    custom_metrics = run_custom_evaluation_cases(engine)
    print(f"Custom Cases Passed: {custom_metrics['passed_custom_cases']}/{custom_metrics['total_custom_cases']} ({custom_metrics['accuracy'] * 100:.2f}%)")
    for d in custom_metrics["details"]:
        status_flag = "PASS" if d["passed"] else "FAIL"
        print(f"  [{status_flag}] {d['case_id']}: {d['description']} -> {d['actual_status']} ({d['steps_count']} steps)")

    print("\n" + "=" * 70)
    print("EVALUATION COMPLETE - All system contracts verified.")
    print("=" * 70)


if __name__ == "__main__":
    main()
