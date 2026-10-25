"""Main entry point for HackerRank Orchestrate: Ghost Data Still Exists.

Executes the deletion audit pipeline across all 518 evaluation requests in
dataset/deletion_requests.csv, establishing ground-truth compliant resource states,
remediation plans, and verification proofs at audit_at, and writing the final
output.csv template to the repository root.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
import time
import json
import hashlib
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

# Ensure code directory is in sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.stdout.reconfigure(encoding="utf-8")

import pandas as pd
from audit_engine import AuditEngine, AuditResult
from classifier import RequestClassifier
from data_loader import DatasetContext
from evidence_index import EvidenceIndex
from models import ModelClient
from validation import validate_output

ROOT = Path(__file__).resolve().parent.parent


def case_sort_key(case_id: str) -> int:
    """Extracts numeric case number for proper sorting (e.g. case_1 < case_2 < case_10)."""
    match = re.search(r"\d+", case_id)
    return int(match.group()) if match else 0


def run_pipeline(
    dataset_dir: str = str(ROOT / "dataset"),
    output_path: str = str(ROOT / "output.csv"),
    verbose: bool = True,
    mode: str = 'live',
    use_cache: bool = True,
    budget_usd: float = 2.0,
    report_path: str = str(ROOT / 'evaluation/final_run.json'),
) -> pd.DataFrame:
    """Executes the end-to-end deletion audit pipeline."""
    start_time = time.time()
    print("=" * 70)
    print("NORTHSTAR SHOP — AI DELETION AUDIT AGENT (Ghost Data Still Exists)")
    print("=" * 70)

    # 1. Load dataset context
    print(f"[1/5] Loading dataset context from '{dataset_dir}'...")
    ctx = DatasetContext.load(dataset_dir, include_samples=False)
    eval_requests = ctx.deletion_requests
    print(f"      Loaded {len(eval_requests)} evaluation requests to audit.")

    # 2. Build / load evidence index
    print(f"[2/5] Initializing evidence index...")
    evidence_index = EvidenceIndex(dataset_dir)
    stats = evidence_index.build_index()
    print(f"      Indexed {stats.total_records_extracted} records across {stats.total_files_in_manifest} files.")

    # 3. Initialize intent classifier & audit engine
    print(f"[3/5] Initializing TypeSafe request classifier & audit engine...")
    classifier = RequestClassifier(ModelClient(mode=mode, use_cache=use_cache, budget_usd=budget_usd))
    engine = AuditEngine(
        dataset_dir=dataset_dir,
        classifier=classifier,
        evidence_index=evidence_index,
    )

    # 4. Process all requests
    print(f"[4/5] Auditing {len(eval_requests)} evaluation cases at audit_at cutoff...")
    results: List[Dict[str, Any]] = []

    status_counts = {"COMPLETE": 0, "INCOMPLETE": 0, "NOT_APPLICABLE": 0}
    unresolved = []

    for idx, req_row in enumerate(eval_requests, start=1):
        case_id = req_row["case_id"]
        audit_res = engine.audit_case(req_row)
        if audit_res.unresolved:
            unresolved.append({'case_id':case_id,'issues':audit_res.unresolved})

        status_counts[audit_res.deletion_status] += 1
        results.append({
            "case_id": case_id,
            "deletion_status": audit_res.deletion_status,
            "steps_json": audit_res.steps_json,
        })

        if verbose and (idx % 50 == 0 or idx == len(eval_requests)):
            elapsed = time.time() - start_time
            print(f"      Progress: {idx:3d}/{len(eval_requests)} cases processed ({elapsed:.1f}s) | "
                  f"COMPLETE: {status_counts['COMPLETE']}, "
                  f"INCOMPLETE: {status_counts['INCOMPLETE']}, "
                  f"NOT_APPLICABLE: {status_counts['NOT_APPLICABLE']}")

    # 5. Format and write output.csv
    print(f"[5/5] Writing output to '{output_path}'...")
    df_out = pd.DataFrame(results)

    # Sort numerically by case_id
    df_out["sort_key"] = df_out["case_id"].apply(case_sort_key)
    df_out = df_out.sort_values("sort_key").drop(columns=["sort_key"])

    # Ensure exact column schema
    df_out = df_out[["case_id", "deletion_status", "steps_json"]]
    validation = validate_output(df_out.to_dict('records'), eval_requests, ctx.evidence_files,
                                 ctx.system_activity, ctx.user_audit_log)
    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_suffix('.tmp.csv')
    df_out.to_csv(temporary, index=False)
    temporary.replace(output)
    report = {
        'timestamp_utc':datetime.now(timezone.utc).isoformat(), 'mode':mode,
        'elapsed_seconds':time.time()-start_time, 'output_sha256':hashlib.sha256(output.read_bytes()).hexdigest(),
        'validation':validation, 'unresolved_cases':unresolved,
        'usage':classifier.model_client.get_usage_summary(len(eval_requests)),
        'input_sha256':{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in Path(dataset_dir).glob('*.csv')
                        if p.name not in ('output.csv','sample_output.csv')},
    }
    report_file = Path(report_path)
    report_file.parent.mkdir(parents=True, exist_ok=True)
    report_file.write_text(json.dumps(report, indent=2), encoding='utf-8')

    total_time = time.time() - start_time
    print("=" * 70)
    print("AUDIT EXECUTION COMPLETE")
    print(f"Output File:     {output_path} ({os.path.getsize(output_path):,} bytes)")
    print(f"Total Rows:      {len(df_out)}")
    print(f"Execution Time:  {total_time:.2f} seconds")
    print("Status Breakdown:")
    for status, count in status_counts.items():
        pct = (count / len(df_out)) * 100
        print(f"  - {status:<15}: {count:3d} ({pct:5.1f}%)")
    print("=" * 70)

    # Token usage summary
    usage = classifier.model_client.usage
    print("\nModel Token Usage & Cost Summary:")
    print(f"  Provider:     {usage.provider}")
    print(f"  Model:        {usage.model_name}")
    print(f"  Calls:        {usage.calls_count}")
    print(f"  Cache Hits:   {usage.cache_hits}")
    print(f"  Input Tokens: {usage.input_tokens}")
    print(f"  Output Tokens:{usage.output_tokens}")
    print(f"  Est. Cost:    ${usage.estimated_cost:.4f}")
    print("=" * 70)

    return df_out


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Northstar Shop Deletion Audit Agent")
    parser.add_argument("--dataset-dir", default=str(ROOT/'dataset'), help="Path to dataset directory")
    parser.add_argument("--output", default=str(ROOT/'output.csv'), help="Path to output CSV file")
    parser.add_argument('--mode', choices=['live','offline'], default='live')
    parser.add_argument('--no-cache', action='store_true', help='Classify every request fresh')
    parser.add_argument('--budget-usd', type=float, default=2.0)
    parser.add_argument('--report', default=str(ROOT/'evaluation/final_run.json'))
    parser.add_argument("--quiet", action="store_true", help="Suppress progress logs")
    args = parser.parse_args()

    run_pipeline(
        dataset_dir=args.dataset_dir,
        output_path=args.output,
        verbose=not args.quiet,
        mode=args.mode, use_cache=not args.no_cache, budget_usd=args.budget_usd, report_path=args.report,
    )
