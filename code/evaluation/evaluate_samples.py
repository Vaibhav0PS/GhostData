"""Evaluates the AuditEngine against the 32 ground-truth samples."""

import json
from itertools import zip_longest
from collections import Counter
import sys
from pathlib import Path
from typing import Any, Dict, List, Tuple

sys.stdout.reconfigure(encoding="utf-8")

# Add code directory to path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd
from audit_engine import AuditEngine
from classifier import RequestClassifier
from models import ModelClient


def evaluate_samples(dataset_dir: str = "dataset", mode=None) -> Dict[str, Any]:
    """Runs evaluation over sample_deletion_requests.csv vs sample_output.csv."""
    df_samples = pd.read_csv(f"{dataset_dir}/sample_deletion_requests.csv")
    df_gold = pd.read_csv(f"{dataset_dir}/sample_output.csv")
    gold_map = {r["case_id"]: r for _, r in df_gold.iterrows()}

    engine = AuditEngine(dataset_dir=dataset_dir, classifier=RequestClassifier(ModelClient(mode=mode)))

    total_cases = len(df_samples)
    status_matches = 0
    step_matches = 0
    field_matches = 0
    total_fields = 0
    sequence_matches = 0
    total_gold_steps = 0
    total_pred_steps = 0

    case_reports: List[Dict[str, Any]] = []

    for _, req_row in df_samples.iterrows():
        cid = req_row["case_id"]
        gold_row = gold_map[cid]

        pred = engine.audit_case(req_row.to_dict())
        gold_status = gold_row["deletion_status"]
        gold_steps = json.loads(gold_row["steps_json"])

        status_correct = (pred.deletion_status == gold_status)
        if status_correct:
            status_matches += 1

        pred_steps_dicts = [
            {
                "step_no": s.step_no,
                "phase": s.phase,
                "system_id": s.system_id,
                "resource_id": s.resource_id,
                "operation": s.operation,
                "state": s.state,
                "evidence_id": s.evidence_id,
            }
            for s in pred.steps
        ]

        # Field-level and sequence checks
        seq_correct = pred_steps_dicts == gold_steps
        # Every position is scored, including matching prefixes of unequal arrays.
        fields = ['step_no','phase','system_id','resource_id','operation','state','evidence_id']
        for p_step, g_step in zip_longest(pred_steps_dicts, gold_steps, fillvalue={}):
            total_fields += len(fields)
            field_matches += sum(k in p_step and k in g_step and p_step[k]==g_step[k] for k in fields)
        canonical = lambda s: tuple((k,s[k]) for k in fields if k!='step_no')
        pc, gc = Counter(map(canonical,pred_steps_dicts)), Counter(map(canonical,gold_steps))
        step_matches += sum((pc & gc).values())
        total_gold_steps += len(gold_steps)
        total_pred_steps += len(pred_steps_dicts)

        if seq_correct:
            sequence_matches += 1

        case_reports.append({
            "case_id": cid,
            "pred_status": pred.deletion_status,
            "gold_status": gold_status,
            "status_correct": status_correct,
            "pred_steps_count": len(pred.steps),
            "gold_steps_count": len(gold_steps),
            "sequence_correct": seq_correct,
            'unresolved': pred.unresolved,
            'missing_steps': [dict(x) for x in (gc-pc).elements()],
            'extra_steps': [dict(x) for x in (pc-gc).elements()],
        })

    status_acc = status_matches / total_cases * 100.0
    field_acc = (field_matches / total_fields * 100.0) if total_fields > 0 else 0.0
    seq_acc = sequence_matches / total_cases * 100.0

    print("=" * 60)
    print("SAMPLE EVALUATION SUMMARY")
    print("=" * 60)
    print(f"Total Cases:       {total_cases}")
    print(f"Status Accuracy:   {status_matches}/{total_cases} ({status_acc:.1f}%)")
    print(f"Sequence Accuracy: {sequence_matches}/{total_cases} ({seq_acc:.1f}%)")
    print(f"Field Accuracy:    {field_matches}/{total_fields} ({field_acc:.1f}%)")
    print("=" * 60)

    for cr in case_reports:
        mark = "✓" if cr["status_correct"] else "✗"
        print(f"  [{mark}] {cr['case_id']}: pred={cr['pred_status']}, gold={cr['gold_status']} (pred_steps={cr['pred_steps_count']}, gold_steps={cr['gold_steps_count']}, seq={cr['sequence_correct']})")

    return {
        "total_cases": total_cases,
        "status_matches": status_matches,
        "status_accuracy": status_acc,
        "sequence_matches": sequence_matches,
        "sequence_accuracy": seq_acc,
        "field_matches": field_matches,
        "total_fields": total_fields,
        "field_accuracy": field_acc,
        'step_matches':step_matches, 'total_gold_steps':total_gold_steps,
        'total_pred_steps':total_pred_steps,
        'step_precision':step_matches/max(total_pred_steps,1)*100,
        'step_recall':step_matches/max(total_gold_steps,1)*100,
        "case_reports": case_reports,
    }


if __name__ == "__main__":
    evaluate_samples()
