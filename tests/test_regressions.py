"""Independent adversarial cases; these are not derived from public sample answers."""
import csv
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch, Mock
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'code'))
from audit_engine import AuditEngine
from classifier import RequestClassifier
from models import ModelClient
from identity import IdentityResolver
from extractors import EvidenceRecord, ScreenshotExtractor, LogExtractor
from rules import evaluate_resource_policy
from validation import validate_output

ROOT = Path(__file__).resolve().parents[1]
REQUEST = dict(case_id='custom_subject', email='fictional@example.invalid',
               requested_at='2026-01-01T00:00:00Z', reported_at='2026-01-02T00:00:00Z',
               audit_at='2026-01-10T00:00:00Z', reported_status='COMPLETE',
               request_text='Please delete my account.')
IDENTITY = dict(user_id='user_test', email=REQUEST['email'], name='Fictional Subject',
                phone='', email_hash='', updated_at='2025-01-01T00:00:00Z')


def observation(resource='account_test', state='PRESENT', day='05', role='primary', **kwargs):
    return EvidenceRecord(file_id='proof_'+day+'_'+role, file_path='fixture.json', source_origin='fixture',
        extractor_format='JSON', manifest_captured_at=f'2026-01-{day}T00:00:00Z',
        resource_id=resource, observed_state=state, user_id='user_test', database_role=role, **kwargs)


def engine_for(records, identities=None):
    engine = AuditEngine.__new__(AuditEngine)
    with (ROOT/'dataset/deletion_rules.csv').open(encoding='utf-8') as f:
        rules = list(csv.DictReader(f))
    engine.ctx = SimpleNamespace(deletion_rules=rules, system_activity=[])
    engine.resolver = IdentityResolver([IDENTITY] if identities is None else identities, [], [])
    engine.classifier = RequestClassifier(ModelClient(mode='offline', use_cache=False))
    engine.evidence_index = SimpleNamespace(all_records=records)
    return engine


class TestAuditRegressions(unittest.TestCase):
    def test_surviving_replica_prevents_completion(self):
        e = engine_for([observation(state='PRESENT', role='replica'), observation(state='ABSENT', day='06')])
        result = e.audit_case(REQUEST)
        self.assertEqual(result.deletion_status, 'INCOMPLETE')
        self.assertEqual(result.steps[0].evidence_id, 'proof_05_replica')

    def test_future_evidence_cannot_change_past(self):
        before = observation(state='PRESENT')
        future = observation(state='ABSENT', day='11')
        a = engine_for([before]).audit_case(REQUEST)
        b = engine_for([before, future]).audit_case(REQUEST)
        self.assertEqual(a.steps_json, b.steps_json)
        self.assertEqual(b.deletion_status, 'INCOMPLETE')

    def test_unknown_identity_never_complete(self):
        result = engine_for([], identities=[]).audit_case(REQUEST)
        self.assertEqual(result.deletion_status, 'INCOMPLETE')
        self.assertTrue(result.unresolved)

    def test_no_observations_never_complete(self):
        self.assertEqual(engine_for([]).audit_case(REQUEST).deletion_status, 'INCOMPLETE')

    def test_later_clear_on_same_copy_is_effective(self):
        e = engine_for([observation(), observation(state='ABSENT', day='06')])
        self.assertEqual(e.audit_case(REQUEST).deletion_status, 'COMPLETE')

    def test_case_identifier_and_row_order_do_not_change_answer(self):
        records = [observation(), observation(resource='search_test', state='PRESENT', day='06')]
        first = engine_for(records).audit_case(REQUEST)
        renamed = dict(REQUEST, case_id='arbitrary_999999')
        second = engine_for(list(reversed(records))).audit_case(renamed)
        self.assertEqual(first.steps_json, second.steps_json)

    def test_name_only_tombstone_is_not_redacted(self):
        rec = observation('tombstone_test', 'REDACTED', raw_fields={'name':'Fictional Subject'})
        result = engine_for([rec]).audit_case(REQUEST)
        self.assertEqual(result.deletion_status, 'INCOMPLETE')
        self.assertEqual(result.steps[0].operation, 'REPORT_EXPOSED_PII')

    def test_absent_retained_record_never_certified_present(self):
        result = engine_for([observation('audit_record_test', 'ABSENT')]).audit_case(REQUEST)
        self.assertEqual(result.deletion_status, 'INCOMPLETE')
        self.assertTrue(result.unresolved)
        self.assertFalse(any(s.operation=='VERIFY_RECORD_PRESENT' for s in result.steps))

    def test_email_delivery_log_is_redacted(self):
        result = evaluate_resource_policy('email_123','PRESENT',True)
        self.assertEqual(result.remediation_operation,'REDACT_RECORD')

    def test_policy_table_controls_action(self):
        result = evaluate_resource_policy('support_test','PRESENT',True,
            rules=[dict(data_category='SUPPORT_MESSAGE',required_action='DELETE')])
        self.assertEqual(result.remediation_operation,'DELETE_RECORD')

    def test_snapshot_identity_after_cutoff_is_not_used(self):
        identity = dict(IDENTITY, updated_at='2026-01-11T00:00:00Z')
        resolved = IdentityResolver([identity],[]).resolve_case('x',REQUEST['email'],REQUEST['audit_at'])
        self.assertFalse(resolved.is_resolved)

    def test_missing_anonymous_link_is_not_guessed(self):
        rec = observation('analytics_unlinked','ANONYMIZED')
        rec.user_id = None
        self.assertFalse(engine_for([rec]).audit_case(REQUEST).steps)


class TestExtractionRegressions(unittest.TestCase):
    def test_blank_image_does_not_return_known_record(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)/'blank.png'
            Image.new('RGB',(40,40),'white').save(path)
            records = ScreenshotExtractor().extract('evidence_04','blank.png','account_service',REQUEST['audit_at'],str(path))
            self.assertTrue(all(not r.resource_id and r.observed_state=='UNKNOWN' for r in records))

    def test_screenshot_file_id_does_not_control_extraction(self):
        extractor = ScreenshotExtractor()
        path = str(ROOT/'dataset/evidence/images/account_admin_console_20260926.png')
        a = extractor.extract('renamed_a','same.png','account_service',REQUEST['audit_at'],path)
        b = extractor.extract('renamed_b','same.png','account_service',REQUEST['audit_at'],path)
        self.assertEqual([(r.resource_id,r.email) for r in a],[(r.resource_id,r.email) for r in b])
        self.assertTrue(any(r.resource_id=='account_5762' for r in a))

    def test_syslog_trace_links_subject_and_does_not_inherit_cache_miss(self):
        text = '''2026-01-05T00:00:00Z <15>1 node security_service tr-example - - event="audit_record_query_started" subject_ref="user_test"
2026-01-05T00:00:01Z <15>1 node security_service tr-example - - event="cache_lookup" result="miss"
2026-01-05T00:00:02Z <15>1 node security_service tr-example - - event="audit_record_read_completed" resource_id="audit_record_test" rows="1"
'''
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)/'test.log';path.write_text(text,encoding='utf-8')
            records = LogExtractor().extract('proof','test.log','security_service',REQUEST['audit_at'],str(path))
        self.assertEqual(len(records),1)
        self.assertEqual(records[0].user_id,'user_test')
        self.assertEqual(records[0].observed_state,'PRESENT')

    def test_anonymized_read_selector_is_not_stored_pii(self):
        rec = observation('analytics_test','ANONYMIZED',email=REQUEST['email'],
            raw_fields={'_identity_selector_only':True,'lookup_key':REQUEST['email'],
                        'email':None,'customer_reference':None})
        self.assertFalse(rec.contains_direct_identifiers(include_subject=True))


class TestInferenceRegressions(unittest.TestCase):
    def test_offline_never_invents_paid_tokens(self):
        client = ModelClient(mode='offline',use_cache=False)
        client.classify_request('Delete my account.')
        self.assertEqual(client.usage.calls_count,0)
        self.assertEqual(client.usage.total_tokens,0)
        self.assertEqual(client.usage.estimated_cost,0)
        self.assertEqual(client.usage.offline_calls,1)

    def test_live_errors_are_not_silently_cached_as_answers(self):
        client = ModelClient(mode='offline',use_cache=False)
        client._typesafe_client = Mock()
        client._typesafe_client.system_one.side_effect = RuntimeError('synthetic failure')
        with self.assertRaises(RuntimeError): client.classify_request('Delete my account.')
        self.assertFalse(client.cache)
        self.assertEqual(client.usage.offline_calls,0)

    def test_mixed_intent_and_correction(self):
        classifier = RequestClassifier(ModelClient(mode='offline',use_cache=False))
        self.assertTrue(classifier.classify('Delete my account and stop promotional emails.').is_deletion)
        self.assertFalse(classifier.classify('Remove the incorrect phone number and replace it with my new number.').is_deletion)
        self.assertFalse(classifier.classify('How do I delete my account?').is_deletion)

    def test_cache_key_separates_modes(self):
        client = ModelClient(mode='offline',use_cache=False)
        a = client._hash_text('same request')
        client.mode = 'live'
        self.assertNotEqual(a, client._hash_text('same request'))


class TestOutputRegressions(unittest.TestCase):
    def test_late_citation_rejected(self):
        row = dict(case_id=REQUEST['case_id'],deletion_status='COMPLETE',steps_json=json.dumps([
            dict(step_no=1,phase='VERIFICATION',system_id='account_service',resource_id='account_test',
                 operation='VERIFY_RECORD_ABSENT',state='ABSENT',evidence_id='future')]))
        with self.assertRaises(ValueError):
            validate_output([row],[REQUEST],[dict(file_id='future',captured_at='2026-01-11T00:00:00Z')])

    def test_empty_complete_rejected(self):
        with self.assertRaises(ValueError):
            validate_output([dict(case_id=REQUEST['case_id'],deletion_status='COMPLETE',steps_json='[]')],[REQUEST],[])


if __name__ == '__main__': unittest.main()
