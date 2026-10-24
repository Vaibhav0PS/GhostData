import csv
import json
import os
import sqlite3

def run():
    evidence_files = []
    with open('dataset/evidence_files.csv', 'r', encoding='utf-8') as f:
        for row in csv.DictReader(f):
            evidence_files.append(row)

    print(f"Total evidence files in manifest: {len(evidence_files)}")
    origins = set(r['origin'] for r in evidence_files)
    print("\nDistinct origins:")
    for o in sorted(origins):
        print(f"  {o}")

    # Inspect origins and file types
    by_origin = {}
    for r in evidence_files:
        orig = r['origin']
        ext = os.path.splitext(r['file_path'])[1]
        by_origin.setdefault(orig, set()).add(ext)

    print("\nOrigins to file extensions:")
    for orig, exts in sorted(by_origin.items()):
        print(f"  {orig}: {sorted(list(exts))}")

if __name__ == '__main__':
    run()
