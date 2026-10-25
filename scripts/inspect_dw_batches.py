import pandas as pd
import json

df_act = pd.read_csv("dataset/system_activity.csv")
dw = df_act[df_act["source_system"] == "deletion_worker"].copy()
dw["dt"] = pd.to_datetime(dw["event_time"])

sample_reqs = pd.read_csv("dataset/sample_deletion_requests.csv")
sample_out = pd.read_csv("dataset/sample_output.csv").set_index("case_id")

for _, req in sample_reqs.iterrows():
    cid = req["case_id"]
    rep_at = pd.to_datetime(req["reported_at"])
    req_at = pd.to_datetime(req["requested_at"])
    gold_steps = json.loads(sample_out.loc[cid, "steps_json"])
    gold_res = {s["resource_id"] for s in gold_steps}

    # Find DW events within window [reported_at - 90m, reported_at + 20m]
    w_start = rep_at - pd.Timedelta(minutes=90)
    w_end = rep_at + pd.Timedelta(minutes=20)
    nearby_dw = dw[(dw["dt"] >= w_start) & (dw["dt"] <= w_end)]

    dw_res = set(nearby_dw["resource_id"])

    print(f"=== {cid} ===")
    print("  Gold resources:", sorted(list(gold_res)))
    print("  DW resources in batch:", sorted(list(dw_res)))
    overlap = gold_res.intersection(dw_res)
    print("  Overlap:", sorted(list(overlap)))
