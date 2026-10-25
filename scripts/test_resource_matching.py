import json
import pandas as pd
import sys
from pathlib import Path

sys.path.insert(0, str(Path("code").resolve()))
from data_loader import DatasetContext
from identity import IdentityResolver
from evidence_index import EvidenceIndex

ctx = DatasetContext.load("dataset", include_samples=True)
sample_reqs = pd.read_csv("dataset/sample_deletion_requests.csv")
sample_out = pd.read_csv("dataset/sample_output.csv").set_index("case_id")

# Load activity
df_act = pd.read_csv("dataset/system_activity.csv")
df_act["dt"] = pd.to_datetime(df_act["event_time"])
dw = df_act[df_act["source_system"].isin(["deletion_worker", "privacy_workflow"])].copy().sort_values("dt")

# For each case, trace all resources in gold vs our data-driven resources
all_match = True
for _, req in sample_reqs.iterrows():
    cid = req["case_id"]
    gold_steps = json.loads(sample_out.loc[cid, "steps_json"])
    gold_res = {s["resource_id"] for s in gold_steps}
    gold_status = sample_out.loc[cid, "deletion_status"]
    
    print(f"{cid} ({gold_status}): Gold has {len(gold_res)} resources -> {sorted(list(gold_res))}")
