import json
import pandas as pd
import sys
from pathlib import Path

sys.path.insert(0, str(Path("code").resolve()))
from data_loader import DatasetContext
from evidence_index import EvidenceIndex

ctx = DatasetContext.load("dataset", include_samples=True)
idx = EvidenceIndex("dataset")
idx.build_index()

# Find records in evidence_42 and evidence_27
recs_42 = [r for r in idx.all_records if r.file_id == "evidence_42"]
recs_27 = [r for r in idx.all_records if r.file_id == "evidence_27"]

print("=== evidence_42 records ===")
for r in recs_42:
    print(r)

print("\n=== evidence_27 records ===")
for r in recs_27[:5]:
    print(r)

# Check case_17 request row and user identity
req_17 = next(r for r in ctx.sample_requests if r["case_id"] == "case_17")
print("\n=== case_17 request ===")
print(req_17)

# Check gold steps for case_17
sample_out = pd.read_csv("dataset/sample_output.csv").set_index("case_id")
print("\n=== case_17 gold steps ===")
for s in json.loads(sample_out.loc["case_17", "steps_json"]):
    print(s)
