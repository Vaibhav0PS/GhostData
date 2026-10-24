import csv
import json
import os
from collections import defaultdict

def run():
    # User map
    user_by_email = {}
    with open('dataset/user_identities.csv', 'r', encoding='utf-8') as f:
        for r in csv.DictReader(f):
            user_by_email[r['email']] = r['user_id']
    with open('dataset/user_audit_log.csv', 'r', encoding='utf-8') as f:
        for r in csv.DictReader(f):
            if r['field_name'] == 'email':
                user_by_email[r['old_value']] = r['user_id']
                user_by_email[r['new_value']] = r['user_id']

    # Sample requests
    requests = {}
    with open('dataset/sample_deletion_requests.csv', 'r', encoding='utf-8') as f:
        for r in csv.DictReader(f):
            requests[r['case_id']] = r

    # Sample output
    outputs = {}
    with open('dataset/sample_output.csv', 'r', encoding='utf-8') as f:
        for r in csv.DictReader(f):
            outputs[r['case_id']] = (r['deletion_status'], json.loads(r['steps_json']))

    # Evidence files map
    ev_map = {}
    with open('dataset/evidence_files.csv', 'r', encoding='utf-8') as f:
        for r in csv.DictReader(f):
            ev_map[r['file_id']] = r

    print("================ REVERSE ENGINEERING 32 SAMPLES ================\n")
    for case_id in sorted(requests.keys(), key=lambda x: int(x.split('_')[1])):
        status, steps = outputs[case_id]
        req = requests[case_id]
        user_id = user_by_email.get(req['email'], 'UNKNOWN')
        
        findings = [s for s in steps if s['phase'] == 'FINDING']
        remediations = [s for s in steps if s['phase'] == 'REMEDIATION']
        verifications = [s for s in steps if s['phase'] == 'VERIFICATION']

        print(f"[{case_id}] Status: {status} | User: {user_id} | Email: {req['email']} | audit_at: {req['audit_at']}")
        if findings:
            print("  FINDINGS:")
            for f in findings:
                ev_info = ev_map.get(f['evidence_id'], {})
                fpath = ev_info.get('file_path', 'unknown')
                cap_at = ev_info.get('captured_at', 'unknown')
                print(f"    - {f['operation']} on {f['system_id']}/{f['resource_id']} [state={f['state']}] cited {f['evidence_id']} ({os.path.basename(fpath)} @ {cap_at})")
        
        if remediations:
            print("  REMEDIATIONS:")
            for rem in remediations:
                print(f"    - {rem['operation']} on {rem['system_id']}/{rem['resource_id']} [state={rem['state']}]")

        print("  VERIFICATIONS:")
        for v in verifications:
            ev_str = f" cited {v['evidence_id']}" if v['evidence_id'] else " (future check)"
            print(f"    - {v['operation']} on {v['system_id']}/{v['resource_id']} [state={v['state']}]{ev_str}")
        print()

if __name__ == '__main__':
    run()
