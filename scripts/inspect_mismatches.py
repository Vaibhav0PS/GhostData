import json
import pandas as pd
import sys
from pathlib import Path

# Ensure code is on path
sys.path.insert(0, str(Path("code").resolve()))

from audit_engine import AuditEngine
from data_loader import DatasetContext

ctx = DatasetContext.load("dataset", include_samples=True)
sample_reqs = ctx.sample_requests
sample_out = pd.read_csv("dataset/sample_output.csv").set_index("case_id")

engine = AuditEngine(dataset_dir="dataset")

mismatched = [
    "case_03", "case_04", "case_09", "case_14", "case_19",
    "case_21", "case_23", "case_24", "case_25", "case_26",
    "case_27", "case_28", "case_31", "case_32"
]

for cid in mismatched:
    req_row = next(r for r in sample_reqs if r["case_id"] == cid)
    res = engine.audit_case(req_row)
    gold_status = sample_out.loc[cid, "deletion_status"]
    gold_steps = json.loads(sample_out.loc[cid, "steps_json"])
    pred_steps = json.loads(res.steps_json)

    print(f"=== {cid} (Gold: {gold_status}, Pred: {res.deletion_status}) ===")
    print("  GOLD:")
    for s in gold_steps:
        print(f"    [{s['phase']}] sys={s['system_id']} res={s['resource_id']} op={s['operation']} state={s['state']} ev={s['evidence_id']}")
    print("  PRED:")
    for s in pred_steps:
        print(f"    [{s['phase']}] sys={s['system_id']} res={s['resource_id']} op={s['operation']} state={s['state']} ev={s['evidence_id']}")
    print()
