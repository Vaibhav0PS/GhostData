import pandas as pd

df_act = pd.read_csv("dataset/system_activity.csv")
dw = df_act[df_act["source_system"] == "deletion_worker"].copy()
dw["dt"] = pd.to_datetime(dw["event_time"])

accounts = [
    ("case_03", "account_7566"),
    ("case_04", "account_004"),
    ("case_21", "account_6440"),
    ("case_25", "account_3136"),
    ("case_26", "account_5684"),
    ("case_27", "account_3866"),
    ("case_28", "account_5482"),
]

for cid, acc in accounts:
    row = dw[dw["resource_id"] == acc]
    if not row.empty:
        t = row.iloc[0]["dt"]
        nearby = dw[(dw["dt"] >= t - pd.Timedelta(minutes=60)) & (dw["dt"] <= t + pd.Timedelta(minutes=60))]
        print(f"=== {cid} ({acc}) at {t} ===")
        for _, nr in nearby.iterrows():
            print(f"  {nr['event_type']:<18} {nr['resource_id']:<18} {nr['reported_result']:<8} {nr['target_system']}")
    else:
        print(f"=== {cid} ({acc}) NOT in DW events! Checking all activity... ===")
        m = df_act[df_act["resource_id"] == acc]
        print(m[['activity_id', 'event_time', 'event_type', 'source_system', 'target_system', 'resource_id']].to_string())
