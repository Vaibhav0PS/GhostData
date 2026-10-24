import os
import glob
import json
import sqlite3
import re

print("=== 1. Inspect SQL dump files ===")
sql_files = glob.glob('dataset/evidence/databases/*.sql')
print(f"Total SQL files: {len(sql_files)}")

# Check first 3 SQL files
for sql_path in sql_files[:4]:
    print(f"\n--- {os.path.basename(sql_path)} ---")
    with open(sql_path, 'r', encoding='utf-8', errors='ignore') as f:
        content = f.read()
    # Find table names and sample create table statements
    create_tables = re.findall(r'CREATE TABLE\s+(?:IF NOT EXISTS\s+)?([a-zA-Z0-9_]+)', content, re.IGNORECASE)
    print("Tables found:", create_tables)
    # Check headers / comments
    header_lines = [line for line in content.splitlines()[:10] if line.startswith('--')]
    print("Header comments:", header_lines)

print("\n=== 2. Inspect JSON files ===")
json_files = glob.glob('dataset/evidence/records/*.json')
print(f"Total JSON files: {len(json_files)}")
for json_path in json_files[:4]:
    print(f"\n--- {os.path.basename(json_path)} ---")
    try:
        with open(json_path, 'r', encoding='utf-8') as f:
            data = json.load(f)
        if isinstance(data, dict):
            print("Keys:", list(data.keys()))
            for k in list(data.keys())[:3]:
                val = data[k]
                if isinstance(val, list):
                    print(f"  {k} (list of {len(val)}): sample item keys: {list(val[0].keys()) if val and isinstance(val[0], dict) else type(val[0])}")
                elif isinstance(val, dict):
                    print(f"  {k} (dict): keys: {list(val.keys())}")
                else:
                    print(f"  {k}: {val}")
        elif isinstance(data, list):
            print(f"List of {len(data)}, sample item keys: {list(data[0].keys()) if data and isinstance(data[0], dict) else type(data[0])}")
    except Exception as e:
        print("Error parsing json:", e)

print("\n=== 3. Inspect Log & Text files ===")
log_files = glob.glob('dataset/evidence/logs/*.log') + glob.glob('dataset/evidence/records/*.txt')
print(f"Total log/text files: {len(log_files)}")
for log_path in log_files[:4]:
    print(f"\n--- {os.path.basename(log_path)} ---")
    with open(log_path, 'r', encoding='utf-8', errors='ignore') as f:
        lines = [f.readline().strip() for _ in range(5)]
    for l in lines:
        if l:
            print("  ", l)
