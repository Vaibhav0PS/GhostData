import pandas as pd

df_act = pd.read_csv("dataset/system_activity.csv")
dw = df_act[df_act["source_system"] == "deletion_worker"].copy()
dw["dt"] = pd.to_datetime(dw["event_time"])

# Group DW events into clusters where consecutive events are within 15 minutes of each other
clusters = []
curr_cluster = []

for _, row in dw.sort_values("dt").iterrows():
    if not curr_cluster:
        curr_cluster.append(row)
    else:
        prev_dt = curr_cluster[-1]["dt"]
        if (row["dt"] - prev_dt).total_seconds() <= 1800: # 30 min
            curr_cluster.append(row)
        else:
            clusters.append(pd.DataFrame(curr_cluster))
            curr_cluster = [row]

if curr_cluster:
    clusters.append(pd.DataFrame(curr_cluster))

print(f"Total DW clusters: {len(clusters)}")
for idx, c in enumerate(clusters[:15]):
    t_start = c["dt"].min().strftime("%m-%d %H:%M")
    t_end = c["dt"].max().strftime("%H:%M")
    res_list = list(c["resource_id"])
    print(f"Cluster {idx:2d} ({t_start} - {t_end}) [{len(c)} events]: {res_list}")
