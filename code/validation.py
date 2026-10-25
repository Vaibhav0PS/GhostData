"""Validate the complete submission contract before replacing an output file."""
import json
import re
from collections import Counter
from steps import Step, PHASE_ORDER
from timeline import parse_utc_iso


def validate_output(rows, requests, manifest, activity=(), audit=()):
    expected = {r['case_id']: r for r in requests}
    counts = Counter(r['case_id'] for r in rows)
    if set(counts) != set(expected) or any(n != 1 for n in counts.values()):
        raise ValueError('Output must contain exactly one row for every requested case')
    ids = [r['case_id'] for r in rows]
    def sort_key(value):
        match = re.search(r'\d+', value)
        return int(match.group()) if match else 0
    if ids != sorted(ids, key=sort_key):
        raise ValueError('Output rows must be sorted by numeric case ID')
    timestamps = {r['file_id']: r['captured_at'] for r in manifest}
    timestamps.update({r['activity_id']: r['event_time'] for r in activity})
    timestamps.update({r['audit_id']: r['event_time'] for r in audit})
    for row in rows:
        if list(row) != ['case_id','deletion_status','steps_json']:
            raise ValueError('Incorrect output column order')
        status = row['deletion_status']
        if status not in ('COMPLETE','INCOMPLETE','NOT_APPLICABLE'):
            raise ValueError('Invalid deletion_status')
        steps = json.loads(row['steps_json'])
        if not isinstance(steps, list):
            raise ValueError('steps_json must be an array')
        if status == 'NOT_APPLICABLE' and steps:
            raise ValueError('Non-deletion requests must have no steps')
        if status == 'COMPLETE' and not steps:
            raise ValueError('COMPLETE requires evidence-backed verification')
        last_phase = -1
        cutoff = parse_utc_iso(expected[row['case_id']]['audit_at'])
        for i, raw in enumerate(steps, 1):
            step = Step(**raw)
            step.validate(is_complete_case=status == 'COMPLETE')
            if step.step_no != i or PHASE_ORDER[step.phase] < last_phase:
                raise ValueError('Nonconsecutive numbering or invalid phase order')
            if status == 'COMPLETE' and step.phase != 'VERIFICATION':
                raise ValueError('COMPLETE contains a non-verification step')
            last_phase = PHASE_ORDER[step.phase]
            if step.evidence_id:
                if step.evidence_id not in timestamps:
                    raise ValueError('Unknown evidence citation: '+step.evidence_id)
                if parse_utc_iso(timestamps[step.evidence_id]) > cutoff:
                    raise ValueError('Citation after audit cutoff: '+row['case_id']+'/'+step.evidence_id)
    return {'rows':len(rows),'steps':sum(len(json.loads(r['steps_json'])) for r in rows),
            'status_counts':dict(Counter(r['deletion_status'] for r in rows)),
            'late_citations':0,'schema_errors':0}
