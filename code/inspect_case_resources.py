import json
import csv
from collections import defaultdict

def run():
    # Load user identities
    user_by_email = {}
    user_by_id = {}
    with open('dataset/user_identities.csv', mode='r', encoding='utf-8') as f:
        for row in csv.DictReader(f):
            user_by_email[row['email']] = row['user_id']
            user_by_id[row['user_id']] = row

    # Load audit log (historical emails)
    with open('dataset/user_audit_log.csv', mode='r', encoding='utf-8') as f:
        for row in csv.DictReader(f):
            if row['field'] == 'email':
                user_by_email[row['old_value']] = row['user_id']
                user_by_email[row['new_value']] = row['user_id']

    # Load sample requests
    sample_requests = {}
    with open('dataset/sample_deletion_requests.csv', mode='r', encoding='utf-8') as f:
        for row in csv.DictReader(f):
            sample_requests[row['case_id']] = row

    # Load sample outputs
    sample_outputs = {}
    with open('dataset/sample_output.csv', mode='r', encoding='utf-8') as f:
        for row in csv.DictReader(f):
            sample_outputs[row['case_id']] = json.loads(row['steps_json'])

    # Load system activity
    activity_by_user = defaultdict(list)
    activity_by_resource = defaultdict(list)
    with open('dataset/system_activity.csv', mode='r', encoding='utf-8') as f:
        for row in csv.DictReader(f):
            if row['user_id']:
                activity_by_user[row['user_id']].append(row)
            if row['resource_id']:
                activity_by_resource[row['resource_id']].append(row)

    print("--- Detailed check on sample cases ---")
    for case_id in ['case_01', 'case_03', 'case_05', 'case_09', 'case_11', 'case_26', 'case_31', 'case_32']:
        req = sample_requests[case_id]
        email = req['email']
        audit_at = req['audit_at']
        user_id = user_by_email.get(email, 'UNKNOWN')
        steps = sample_outputs[case_id]

        print(f"\n================ Case: {case_id} ================")
        print(f"Email: {email} -> User ID: {user_id}")
        print(f"audit_at: {audit_at}")
        print(f"Steps count: {len(steps)}")
        for step in steps:
            print(f"  [{step['phase']}] {step['operation']} on {step['system_id']}/{step['resource_id']} state={step['state']} ev={step['evidence_id']}")

        # Look up activity for this user
        user_acts = activity_by_user.get(user_id, [])
        print(f"Total system_activity rows for user {user_id}: {len(user_acts)}")
        resources_in_activity = set(r['resource_id'] for r in user_acts if r['resource_id'])
        print(f"Resources mentioned in activity for user: {sorted(list(resources_in_activity))}")
        
        # Check resources in steps vs activity
        step_resources = set(s['resource_id'] for s in steps)
        print(f"Step resources: {sorted(list(step_resources))}")
        print(f"Resources in steps but not in user activity: {sorted(list(step_resources - resources_in_activity))}")
        print(f"Resources in user activity but not in steps: {sorted(list(resources_in_activity - step_resources))}")

if __name__ == '__main__':
    run()
