import json
import pandas as pd
import sys
from pathlib import Path

sys.path.insert(0, str(Path("code").resolve()))
from audit_engine import AuditEngine
from data_loader import DatasetContext

ctx = DatasetContext.load("dataset", include_samples=True)
sample_reqs = ctx.sample_requests
sample_out = pd.read_csv("dataset/sample_output.csv").set_index("case_id")
engine = AuditEngine(dataset_dir="dataset")

cases = ["case_09", "case_18", "case_20", "case_23", "case_24", "case_29", "case_30"]

for cid in cases:
    req_row = next(r for r in sample_reqs if r["case_id"] == cid)
    res = engine.audit_case(req_row)
    gold_steps = json.loads(sample_out.loc[cid, "steps_json"])
    pred_steps = json.loads(res.steps_json)

    gold_set = {(s["phase"], s["system_id"], s["resource_id"], s["operation"], s["state"]) for s in gold_steps}
    pred_set = {(s["phase"], s["system_id"], s["resource_id"], s["operation"], s["state"]) for s in pred_steps}

    missing_in_pred = gold_set - pred_set
    extra_in_pred = pred_set - gold_set

    print(f"=== {cid} ===")
    print(f"  Missing in PRED ({len(missing_in_pred)}):")
    for s in missing_in_pred:
        print("   -", s)
    print(f"  Extra in PRED ({len(extra_in_pred)}):")
    for s in extra_in_pred:
        print("   +", s)
