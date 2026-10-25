import sys; sys.path.insert(0, 'code'); sys.stdout.reconfigure(encoding='utf-8')
import json, pandas as pd
from datetime import timedelta
from collections import defaultdict

from data_loader import DatasetContext
from identity import IdentityResolver
from evidence_index import EvidenceIndex
from timeline import parse_utc_iso
from rules import evaluate_resource_policy, PolicyEvaluation
from steps import StepBuilder
from classifier import RequestClassifier

ctx = DatasetContext.load('dataset', include_samples=True)
resolver = IdentityResolver(ctx.user_identities, ctx.user_audit_log, ctx.system_activity)
classifier = RequestClassifier()
idx = EvidenceIndex('dataset')
idx.build_index()

df_act = pd.read_csv('dataset/system_activity.csv')
df_act['dt'] = pd.to_datetime(df_act['event_time'])
dw = df_act[df_act['source_system'].isin(['deletion_worker', 'privacy_workflow'])].copy().sort_values('dt')
dw_acc = dw[dw['target_system'] == 'account_service'].copy()
dw_anon = dw[dw['event_type'] == 'ANONYMIZE_RECORD'].copy()

sample_reqs = pd.read_csv('dataset/sample_deletion_requests.csv').set_index('case_id')
sample_out = pd.read_csv('dataset/sample_output.csv').set_index('case_id')

# Precompute accounts
status_map = {'COMPLETE': ['SUCCESS'], 'PARTIALLY_COMPLETE': ['PARTIAL'], 'NOT_STARTED': ['FAILED']}
req_paths = ['dataset/sample_deletion_requests.csv', 'dataset/deletion_requests.csv']
df_all = pd.concat([pd.read_csv(p) for p in req_paths], ignore_index=True)
df_all['is_del'] = df_all['request_text'].apply(lambda t: classifier.classify(t).is_deletion)

case_to_account = {}
for _, req in df_all[df_all['is_del']].iterrows():
    cid = req['case_id']
    em = req['email'].lower()
    req_at = req['requested_at']
    for r in idx.all_records:
        if r.resource_id.startswith('account_') and r.manifest_captured_at >= req_at:
            if r.email and r.email.lower() == em:
                case_to_account[cid] = r.resource_id
                break

for (rep_at, rep_stat), b_cases in df_all[df_all['is_del']].groupby(['reported_at', 'reported_status']):
    rep_dt = pd.to_datetime(rep_at)
    w_start = rep_dt - timedelta(minutes=90)
    w_end = rep_dt + timedelta(minutes=20)
    cands = dw_acc[(dw_acc['dt'] >= w_start) & (dw_acc['dt'] <= w_end)]
    cands_filtered = cands[cands['reported_result'].isin(status_map.get(rep_stat, ['SUCCESS']))].copy()
    
    claimed = {case_to_account[c] for c in b_cases['case_id'] if c in case_to_account}
    unclaimed_cands = cands_filtered[~cands_filtered['resource_id'].isin(claimed)].sort_values('dt')
    unclaimed_cases = b_cases[~b_cases['case_id'].isin(case_to_account)].sort_values('requested_at')
    
    for idx_u, (_, u_req) in enumerate(unclaimed_cases.iterrows()):
        u_cid = u_req['case_id']
        if idx_u < len(unclaimed_cands):
            case_to_account[u_cid] = unclaimed_cands.iloc[idx_u]['resource_id']

# Dynamic analytics precomputation
case_to_analytics = {}
for rep_at, b_cases in df_all[df_all['is_del']].groupby('reported_at'):
    rep_dt = pd.to_datetime(rep_at)
    w_start = rep_dt - timedelta(minutes=90)
    w_end = rep_dt + timedelta(minutes=20)
    cands = dw_anon[(dw_anon['dt'] >= w_start) & (dw_anon['dt'] <= w_end)].sort_values('dt')
    if cands.empty:
        continue
    # Filter cands that exist in evidence
    cands_in_ev = []
    for _, c_row in cands.iterrows():
        c_res = c_row['resource_id']
        if any(r.resource_id == c_res for r in idx.all_records):
            cands_in_ev.append(c_res)
    # Assign to cases in order of requested_at
    b_cases_sorted = b_cases.sort_values('requested_at')
    for idx_a, (_, a_req) in enumerate(b_cases_sorted.iterrows()):
        a_cid = a_req['case_id']
        if idx_a < len(cands_in_ev):
            case_to_analytics[a_cid] = cands_in_ev[idx_a]

print('Precomputed account for case_23:', case_to_account.get('case_23'))
print('Precomputed analytics for sample cases:')
for cid in ['case_03', 'case_04', 'case_21', 'case_25', 'case_26', 'case_27', 'case_28']:
    print(' ', cid, '->', case_to_analytics.get(cid))
