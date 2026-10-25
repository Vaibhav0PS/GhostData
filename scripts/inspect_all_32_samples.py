import json
import pandas as pd
import sys
from pathlib import Path

sys.path.insert(0, str(Path("code").resolve()))
from data_loader import DatasetContext
from identity import IdentityResolver

ctx = DatasetContext.load("dataset", include_samples=True)
resolver = IdentityResolver(ctx.user_identities, ctx.user_audit_log, ctx.system_activity)
sample_reqs = pd.read_csv("dataset/sample_deletion_requests.csv")
sample_out = pd.read_csv("dataset/sample_output.csv").set_index("case_id")

for _, req in sample_reqs.iterrows():
    cid = req["case_id"]
    subj = resolver.resolve_case(cid, req["email"], req["audit_at"])
    steps = json.loads(sample_out.loc[cid, "steps_json"])
    res_list = [f"{s['system_id']}:{s['resource_id']}" for s in steps]
    print(f"{cid} | user={subj.user_id} | email={req['email']} | status={sample_out.loc[cid, 'deletion_status']}")
    print("   Resources:", res_list)
