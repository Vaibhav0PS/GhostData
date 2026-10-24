import json
import csv
import os
from collections import defaultdict, Counter

def load_samples():
    sample_requests = {}
    with open('dataset/sample_deletion_requests.csv', mode='r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for row in reader:
            sample_requests[row['case_id']] = row

    sample_outputs = {}
    with open('dataset/sample_output.csv', mode='r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for row in reader:
            steps = json.loads(row['steps_json'])
            sample_outputs[row['case_id']] = {
                'status': row['deletion_status'],
                'steps': steps
            }
    return sample_requests, sample_outputs

def analyze():
    sample_requests, sample_outputs = load_samples()
    print(f"Total sample cases: {len(sample_outputs)}")

    # 1. Status distribution
    status_counts = Counter(v['status'] for v in sample_outputs.values())
    print(f"Status distribution: {status_counts}")

    # 2. Operations and phases
    op_by_phase = defaultdict(set)
    system_by_resource_prefix = defaultdict(set)
    evidence_by_op = defaultdict(set)
    system_counts = Counter()
    resource_prefix_counts = Counter()
    verified_systems_per_case_complete = defaultdict(list)
    verified_systems_per_case_incomplete = defaultdict(list)

    findings_count = Counter()
    remediations_count = Counter()
    verifications_count = Counter()

    for case_id, data in sample_outputs.items():
        status = data['status']
        steps = data['steps']
        for step in steps:
            phase = step['phase']
            op = step['operation']
            sys_id = step['system_id']
            res_id = step['resource_id']
            ev_id = step['evidence_id']
            prefix = res_id.split('_')[0] if '_' in res_id else res_id

            op_by_phase[phase].add(op)
            system_by_resource_prefix[prefix].add(sys_id)
            system_counts[sys_id] += 1
            resource_prefix_counts[prefix] += 1

            if ev_id:
                evidence_by_op[op].add(ev_id)

            if phase == 'FINDING':
                findings_count[op] += 1
            elif phase == 'REMEDIATION':
                remediations_count[op] += 1
            elif phase == 'VERIFICATION':
                verifications_count[op] += 1
                if status == 'COMPLETE':
                    verified_systems_per_case_complete[case_id].append((sys_id, op, prefix))
                else:
                    verified_systems_per_case_incomplete[case_id].append((sys_id, op, prefix))

    print("\n--- Operation by Phase ---")
    for phase, ops in op_by_phase.items():
        print(f"{phase}: {sorted(list(ops))}")

    print("\n--- System ID by Resource Prefix ---")
    for prefix, systems in sorted(system_by_resource_prefix.items()):
        print(f"Prefix '{prefix}': {sorted(list(systems))}")

    print("\n--- Findings Frequency ---")
    for op, cnt in findings_count.most_common():
        print(f"  {op}: {cnt}")

    print("\n--- Remediations Frequency ---")
    for op, cnt in remediations_count.most_common():
        print(f"  {op}: {cnt}")

    print("\n--- Verifications Frequency ---")
    for op, cnt in verifications_count.most_common():
        print(f"  {op}: {cnt}")

    print("\n--- Complete Case Verification Profiles ---")
    for case_id, prof in sorted(verified_systems_per_case_complete.items()):
        print(f"{case_id}: {prof}")

    print("\n--- Incomplete Case Verification Profiles ---")
    for case_id, prof in sorted(verified_systems_per_case_incomplete.items())[:5]:
        print(f"{case_id}: {prof}")

    print("\n--- Evidence IDs Cited by Operation ---")
    for op, evs in sorted(evidence_by_op.items()):
        print(f"  {op}: {sorted(list(evs))}")

if __name__ == '__main__':
    analyze()
