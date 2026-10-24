import csv

manifest = {}
with open('dataset/evidence_files.csv', 'r', encoding='utf-8') as f:
    for row in csv.DictReader(f):
        manifest[row['file_path']] = row

target_files = ['resource_lookup_trace_20260926_103856.log', 'customer_accounts_failover_replica_20260902.sql']
for fpath, data in manifest.items():
    for t in target_files:
        if t in fpath:
            print(f"{t} -> file_id: {data['file_id']}, captured_at: {data['captured_at']}")
