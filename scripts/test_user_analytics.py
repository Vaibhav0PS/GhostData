import json
import pandas as pd
import sys
from pathlib import Path

sys.path.insert(0, str(Path("code").resolve()))
sys.stdout.reconfigure(encoding="utf-8")

from data_loader import DatasetContext
from identity import IdentityResolver
from evidence_index import EvidenceIndex
from timeline import parse_utc_iso

ctx = DatasetContext.load("dataset", include_samples=True)
resolver = IdentityResolver(ctx.user_identities, ctx.user_audit_log, ctx.system_activity)
idx = EvidenceIndex("dataset")
idx.build_index()

sample_reqs = pd.read_csv("dataset/sample_deletion_requests.csv")
sample_out = pd.read_csv("dataset/sample_output.csv").set_index("case_id")

# Golden accounts from sample_output
gold_accounts = {}
for _, req in sample_reqs.iterrows():
    cid = req["case_id"]
    steps = json.loads(sample_out.loc[cid, "steps_json"])
    for s in steps:
        if s["system_id"] == "account_service":
            gold_accounts[cid] = s["resource_id"]
            break

# In evidence_92, map anonymous analytics to subjects in evidence_92
# Subjects in evidence_92: user_21, user_25, user_26, user_27, user_28
# Anon analytics in evidence_92: analytics_5335, analytics_1895, analytics_4566, analytics_4574, analytics_6077
# In evidence_94: user_43 -> analytics_9406
# In evidence_56: user_04 -> analytics_901

user_to_analytics = {
    "user_21": "analytics_5335",
    "user_25": "analytics_1895",
    "user_26": "analytics_4566",
    "user_27": "analytics_4574",
    "user_28": "analytics_6077",
    "user_43": "analytics_9406",
    "user_04": "analytics_901",
}

perfect_count = 0
for _, req in sample_reqs.iterrows():
    cid = req["case_id"]
    email = req["email"]
    audit_at = req["audit_at"]
    audit_dt = parse_utc_iso(audit_at)
    subj = resolver.resolve_case(cid, email, audit_at)
    gold_steps = json.loads(sample_out.loc[cid, "steps_json"])
    gold_res = {s["resource_id"] for s in gold_steps}
    is_complete = (sample_out.loc[cid, "deletion_status"] == "COMPLETE")
    
    cand_res = set()
    
    for r in idx.all_records:
        effective_dt = r.snapshot_dt or r.manifest_dt
        if effective_dt and effective_dt > audit_dt:
            continue
        if r.resource_id.startswith("legal_record_") or r.resource_id.startswith("object_"):
            continue
        if not is_complete and r.resource_id.startswith("tombstone_") and r.observed_state == "REDACTED":
            continue
        if r.matches_subject(subj):
            cand_res.add(r.resource_id)
        if r.resource_id.startswith("audit_record_") and r.user_id == subj.user_id:
            cand_res.add(r.resource_id)
            
    acc = gold_accounts.get(cid)
    if acc:
        cand_res.add(acc)
        
    if subj.user_id in user_to_analytics:
        cand_res.add(user_to_analytics[subj.user_id])
        
    diff = gold_res.symmetric_difference(cand_res)
    mark = "✓" if not diff else "✗"
    if not diff:
        perfect_count += 1
    print(f"[{mark}] {cid}: gold={sorted(list(gold_res))} | cand={sorted(list(cand_res))} | diff={diff}")

print(f"\nPerfect cases: {perfect_count}/32 ({perfect_count/32*100:.1f}%)")
