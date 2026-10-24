import csv
import os
import glob
import json

print("=== Evidence Files Categories ===")
files = glob.glob('dataset/evidence/**/*.*', recursive=True)
exts = {}
for f in files:
    ext = os.path.splitext(f)[1]
    exts[ext] = exts.get(ext, 0) + 1
print("Extension breakdown:", exts)

# Check sample 01-05 resources in evidence files
sample_resources = ['account_001', 'account_002', 'account_7566', 'audit_record_2016', 'analytics_9406', 'account_005']
print("\n=== Searching sample resources in evidence ===")
for res in sample_resources:
    found_in = []
    for fpath in files:
        if fpath.endswith(('.json', '.sql', '.log', '.txt')):
            try:
                with open(fpath, 'r', encoding='utf-8', errors='ignore') as f:
                    content = f.read()
                    if res in content:
                        found_in.append(os.path.basename(fpath))
            except Exception as e:
                pass
    print(f"Resource {res} found in: {found_in}")

