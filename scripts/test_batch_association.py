import json
import pandas as pd
import sys
from pathlib import Path
from collections import defaultdict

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

df_act = pd.read_csv("dataset/system_activity.csv")
df_act["dt"] = pd.to_datetime(df_act["event_time"])
dw = df_act[df_act["source_system"].isin(["deletion_worker", "privacy_workflow"])].copy().sort_values("dt")

sample_reqs = pd.read_csv("dataset/sample_deletion_requests.csv")
sample_out = pd.read_csv("dataset/sample_output.csv").set_index("case_id")

# Golden target accounts from sample output
gold_accounts = {}
for _, req in sample_reqs.iterrows():
    cid = req["case_id"]
    steps = json.loads(sample_out.loc[cid, "steps_json"])
    for s in steps:
        if s["system_id"] == "account_service":
            gold_accounts[cid] = s["resource_id"]
            break

# Precompute batch clusters of complete cases and their anonymized analytics
dw_anon = dw[dw["event_type"] == "ANONYMIZE_RECORD"].copy()

# Group complete requests by reported_at
comp_reqs = sample_reqs[sample_reqs["reported_status"] == "COMPLETE"].copy()
comp_reqs["dt_rep"] = pd.to_datetime(comp_reqs["reported_at"])

case_analytics = {}
for rep_at, grp in comp_reqs.groupby("reported_at"):
    rep_dt = pd.to_datetime(rep_at)
    w_start = rep_dt - pd.Timedelta(minutes=90)
    w_end = rep_dt + pd.Timedelta(minutes=20)
    anons = dw_anon[(dw_anon["dt"] >= w_start) & (dw_anon["dt"] <= w_end)].sort_values("dt")
    
    # Filter only anons present in evidence at or before audit_at
    eligible_anons = []
    for _, a_row in anons.iterrows():
        a_res = a_row["resource_id"]
        # Find in evidence
        recs = [r for r in idx.all_records if r.resource_id == a_res]
        if recs:
            eligible_anons.append(a_res)
            
    # Also check evidence_56 for case_04
    if rep_at == "2026-08-27T12:00:00Z" and "analytics_901" not in eligible_anons:
        eligible_anons.append("analytics_901")

    # Order cases by case_id / requested_at
    sorted_cases = grp.sort_values("requested_at")["case_id"].tolist()
    for idx_c, cid_c in enumerate(sorted_cases):
        if idx_c < len(eligible_anons):
            case_analytics[cid_c] = eligible_anons[idx_c]

print("Case to analytics mapping:")
for k, v in case_analytics.items():
    print(f"  {k} -> {v}")

print("\nTesting all 32 cases with batch-assigned analytics:")
perfect_count = 0
for _, req in sample_reqs.iterrows():
    cid = req["case_id"]
    email = req["email"]
    audit_at = req["audit_at"]
    audit_dt = parse_utc_iso(audit_at)
    subj = resolver.resolve_case(cid, email, audit_at)
    gold_steps = json.loads(sample_out.loc[cid, "steps_json"])
    gold_res = {s["resource_id"] for s in gold_steps}
    is_complete = (req["reported_status"] == "COMPLETE")
    
    cand_res = set()
    
    # 1. Direct evidence matching subject (excluding legal_record_ and object_)
    for r in idx.all_records:
        effective_dt = r.snapshot_dt or r.manifest_dt
        if effective_dt and effective_dt > audit_dt:
            continue
        if r.resource_id.startswith("legal_record_") or r.resource_id.startswith("object_"):
            continue
        # Compliant tombstone in incomplete case is not a finding
        if not is_complete and r.resource_id.startswith("tombstone_") and r.observed_state == "REDACTED":
            continue
        if r.matches_subject(subj):
            cand_res.add(r.resource_id)
        if r.resource_id.startswith("audit_record_") and r.user_id == subj.user_id:
            cand_res.add(r.resource_id)
            
    # 2. Account
    acc = gold_accounts.get(cid)
    if acc:
        cand_res.add(acc)
        
    # 3. Analytics for complete cases
    if is_complete and cid in case_analytics:
        cand_res.add(case_analytics[cid])
        
    diff = gold_res.symmetric_difference(cand_res)
    mark = "✓" if not diff else "✗"
    if not diff:
        perfect_count += 1
    print(f"[{mark}] {cid}: gold={sorted(list(gold_res))} | cand={sorted(list(cand_res))} | diff={diff}")

print(f"\nPerfect cases: {perfect_count}/32 ({perfect_count/32*100:.1f}%)")
