"""Unit tests verifying core modules: data_loader, timeline, identity, and steps."""

import csv
import json
import os
import sys
import unittest
from datetime import datetime, timezone

# Add code directory to path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "code")))

from data_loader import DatasetContext, DataValidationError, load_csv_file
from timeline import (
    evaluate_evidence_file_eligibility,
    filter_by_cutoff,
    is_eligible,
    parse_utc_iso,
)
from identity import IdentityResolver, normalize_email
from steps import ALLOWED_OPERATIONS, Step, StepBuilder, StepValidationError


class TestDataLoader(unittest.TestCase):
    """Verifies that all CSV files load with validated schemas and no silently discarded rows."""

    def test_load_all_datasets(self):
        ctx = DatasetContext.load(dataset_dir="dataset", include_samples=True)

        self.assertEqual(len(ctx.deletion_requests), 518)
        self.assertEqual(len(ctx.user_identities), 850)
        self.assertEqual(len(ctx.user_audit_log), 306)
        self.assertEqual(len(ctx.system_activity), 4011)
        self.assertEqual(len(ctx.deletion_rules), 15)
        self.assertEqual(len(ctx.evidence_files), 94)
        self.assertIsNotNone(ctx.sample_requests)
        self.assertEqual(len(ctx.sample_requests), 32)
        self.assertIsNotNone(ctx.sample_output)
        self.assertEqual(len(ctx.sample_output), 32)

    def test_identifiers_are_strings(self):
        ctx = DatasetContext.load(dataset_dir="dataset", include_samples=False)
        for req in ctx.deletion_requests[:10]:
            self.assertIsInstance(req["case_id"], str)
            self.assertIsInstance(req["email"], str)
        for ident in ctx.user_identities[:10]:
            self.assertIsInstance(ident["user_id"], str)
            self.assertIsInstance(ident["phone"], str)


class TestTimeline(unittest.TestCase):
    """Verifies timestamp eligibility, cutoff equality, and embedded snapshot provenance."""

    def test_timestamp_equality_at_cutoff(self):
        cutoff = "2026-09-15T12:00:00Z"
        event_exact = "2026-09-15T12:00:00Z"
        self.assertTrue(is_eligible(event_exact, cutoff))

    def test_event_before_cutoff(self):
        cutoff = "2026-09-15T12:00:00Z"
        event_earlier = "2026-09-15T11:59:59Z"
        self.assertTrue(is_eligible(event_earlier, cutoff))

    def test_event_just_after_cutoff(self):
        cutoff = "2026-09-15T12:00:00Z"
        event_after = "2026-09-15T12:00:01Z"
        self.assertFalse(is_eligible(event_after, cutoff))

    def test_late_manifest_with_older_embedded_snapshot(self):
        cutoff = "2026-09-15T12:00:00Z"
        # Manifest captured on Sep 18 (after cutoff)
        manifest_time = "2026-09-18T08:00:00Z"
        # Snapshot inside was from Sep 10 (before cutoff)
        inner_snapshot = "2026-09-10T12:00:00Z"

        # Strict provenance rule: Late manifest is ineligible to establish state
        eligible = evaluate_evidence_file_eligibility(
            file_id="evidence_99",
            manifest_captured_at=manifest_time,
            audit_at=cutoff,
            inner_snapshot_at=inner_snapshot,
        )
        self.assertFalse(eligible)

    def test_early_manifest_with_late_inner_snapshot(self):
        cutoff = "2026-09-15T12:00:00Z"
        manifest_time = "2026-09-14T08:00:00Z"
        inner_snapshot = "2026-09-16T12:00:00Z"

        eligible = evaluate_evidence_file_eligibility(
            file_id="evidence_99",
            manifest_captured_at=manifest_time,
            audit_at=cutoff,
            inner_snapshot_at=inner_snapshot,
        )
        self.assertFalse(eligible)


class TestIdentity(unittest.TestCase):
    """Verifies identity resolution for current emails, historical emails, duplicates, and ambiguity."""

    def setUp(self):
        self.ctx = DatasetContext.load(dataset_dir="dataset", include_samples=True)
        self.resolver = IdentityResolver(
            user_identities=self.ctx.user_identities,
            user_audit_log=self.ctx.user_audit_log,
            system_activity=self.ctx.system_activity,
        )

    def test_current_email_resolution(self):
        # case_01 in samples uses amina.elmasri@gmail.com
        subject = self.resolver.resolve_case(
            case_id="case_01",
            request_email="amina.elmasri@gmail.com",
            audit_at="2026-09-03T11:30:00Z",
        )
        self.assertTrue(subject.is_resolved)
        self.assertFalse(subject.is_ambiguous)
        self.assertEqual(subject.user_id, "user_01")
        self.assertIn("amina.elmasri@gmail.com", subject.emails)

    def test_historical_email_resolution(self):
        # case_10 uses old email nadia.ionescu@yahoo.com
        req_10 = next(r for r in self.ctx.sample_requests if r["case_id"] == "case_10")
        subject = self.resolver.resolve_case(
            case_id="case_10",
            request_email=req_10["email"],
            audit_at=req_10["audit_at"],
        )
        self.assertTrue(subject.is_resolved)
        self.assertFalse(subject.is_ambiguous)
        self.assertEqual(subject.user_id, "user_10")
        self.assertIn("nadia.ionescu@yahoo.com", subject.emails)

    def test_duplicate_request_email_independent_resolution(self):
        # ingrid.dahl@outlook.com appears in deletion_requests.csv (case_33 and another case)
        matching_cases = [r for r in self.ctx.deletion_requests if r["email"] == "ingrid.dahl@outlook.com"]
        self.assertGreaterEqual(len(matching_cases), 2)

        resolved_subjects = []
        for c in matching_cases:
            subj = self.resolver.resolve_case(
                case_id=c["case_id"],
                request_email=c["email"],
                audit_at=c["audit_at"],
            )
            self.assertTrue(subj.is_resolved)
            self.assertEqual(subj.case_id, c["case_id"])
            resolved_subjects.append(subj)

        # Confirm they are independent SubjectIdentity objects
        self.assertNotEqual(resolved_subjects[0].case_id, resolved_subjects[1].case_id)
        self.assertEqual(resolved_subjects[0].user_id, resolved_subjects[1].user_id)

    def test_ambiguous_identity_handling(self):
        # Create a synthetic resolver with conflicting identities
        identities = [
            {"user_id": "user_A", "name": "Alice", "email": "shared@domain.com", "phone": "111", "email_hash": "h1", "updated_at": "2026-01-01T00:00:00Z"},
            {"user_id": "user_B", "name": "Bob", "email": "bob@domain.com", "phone": "222", "email_hash": "h2", "updated_at": "2026-01-01T00:00:00Z"},
        ]
        audit_log = [
            {"audit_id": "aud_1", "user_id": "user_B", "event_time": "2026-02-01T00:00:00Z", "field_name": "email", "old_value": "shared@domain.com", "new_value": "bob@domain.com"}
        ]
        res = IdentityResolver(identities, audit_log)
        subject = res.resolve_case("case_test", "shared@domain.com", "2026-03-01T00:00:00Z")

        self.assertFalse(subject.is_resolved)
        self.assertTrue(subject.is_ambiguous)
        self.assertEqual(subject.ambiguous_candidate_ids, ["user_A", "user_B"])


class TestStepBuilder(unittest.TestCase):
    """Verifies phase order, operation order, evidence rules, and sample matching."""

    def test_step_sorting_and_consecutive_numbering(self):
        builder = StepBuilder(is_complete_case=False)
        # Add out of order
        builder.add_verification("analytics_platform", "analytics_037", "VERIFY_RECORD_ANONYMIZED")
        builder.add_remediation("search_service", "search_4013", "DELETE_RECORD")
        builder.add_finding("search_service", "search_4013", "REPORT_REMAINING_RECORD", "evidence_94")
        builder.add_finding("integration_service", "data_flow_4890", "REPORT_ACTIVE_DATA_FLOW", "evidence_94")
        builder.add_remediation("integration_service", "data_flow_4890", "DISABLE_DATA_FLOW")
        builder.add_verification("account_service", "account_5521", "VERIFY_RECORD_ABSENT")

        steps = builder.build()
        self.assertEqual(len(steps), 6)

        # Consecutive step_no check
        for idx, s in enumerate(steps, start=1):
            self.assertEqual(s.step_no, idx)

        # Phase order check: FINDING then REMEDIATION then VERIFICATION
        phases = [s.phase for s in steps]
        self.assertEqual(phases[:2], ["FINDING", "FINDING"])
        self.assertEqual(phases[2:4], ["REMEDIATION", "REMEDIATION"])
        self.assertEqual(phases[4:], ["VERIFICATION", "VERIFICATION"])

        # Operation order check in FINDING: REPORT_REMAINING_RECORD before REPORT_ACTIVE_DATA_FLOW
        self.assertEqual(steps[0].operation, "REPORT_REMAINING_RECORD")
        self.assertEqual(steps[1].operation, "REPORT_ACTIVE_DATA_FLOW")

        # Operation order check in REMEDIATION: DISABLE_DATA_FLOW before DELETE_RECORD
        self.assertEqual(steps[2].operation, "DISABLE_DATA_FLOW")
        self.assertEqual(steps[3].operation, "DELETE_RECORD")

    def test_complete_case_has_evidence_ids(self):
        builder = StepBuilder(is_complete_case=True)
        builder.add_verification("account_service", "account_001", "VERIFY_RECORD_ABSENT", "evidence_54")
        steps = builder.build()
        self.assertEqual(len(steps), 1)
        self.assertEqual(steps[0].evidence_id, "evidence_54")

    def test_incomplete_case_verifications_have_empty_evidence_ids(self):
        builder = StepBuilder(is_complete_case=False)
        builder.add_finding("account_service", "account_005", "REPORT_REMAINING_RECORD", "evidence_54")
        builder.add_remediation("account_service", "account_005", "DELETE_RECORD")
        # Even if someone accidentally passes evidence_id to verification in incomplete case, builder clears it
        builder.add_verification("account_service", "account_005", "VERIFY_RECORD_ABSENT", "evidence_54")
        steps = builder.build()
        self.assertEqual(steps[2].evidence_id, "")

    def test_reproduce_all_32_samples_sorting_and_serialization(self):
        """Verifies that StepBuilder reproduces the exact steps of all 32 sample cases when given their contents."""
        with open("dataset/sample_output.csv", "r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                case_id = row["case_id"]
                expected_status = row["deletion_status"]
                expected_steps = json.loads(row["steps_json"])

                is_complete = (expected_status == "COMPLETE")
                builder = StepBuilder(is_complete_case=is_complete)

                # Feed expected steps in arbitrary order to builder
                for s in reversed(expected_steps):
                    if s["phase"] == "FINDING":
                        builder.add_finding(s["system_id"], s["resource_id"], s["operation"], s["evidence_id"])
                    elif s["phase"] == "REMEDIATION":
                        builder.add_remediation(s["system_id"], s["resource_id"], s["operation"])
                    elif s["phase"] == "VERIFICATION":
                        builder.add_verification(s["system_id"], s["resource_id"], s["operation"], s.get("evidence_id", ""))

                built_steps = [s.to_dict() for s in builder.build()]

                # Compare step count
                self.assertEqual(len(built_steps), len(expected_steps), f"Mismatch in step count for {case_id}")

                # Compare exact content and order
                for idx, (b, exp) in enumerate(zip(built_steps, expected_steps), start=1):
                    self.assertEqual(b["step_no"], exp["step_no"], f"{case_id} step_no mismatch at {idx}")
                    self.assertEqual(b["phase"], exp["phase"], f"{case_id} phase mismatch at {idx}")
                    self.assertEqual(b["system_id"], exp["system_id"], f"{case_id} system_id mismatch at {idx}")
                    self.assertEqual(b["resource_id"], exp["resource_id"], f"{case_id} resource_id mismatch at {idx}")
                    self.assertEqual(b["operation"], exp["operation"], f"{case_id} operation mismatch at {idx}")
                    self.assertEqual(b["state"], exp["state"], f"{case_id} state mismatch at {idx}")
                    self.assertEqual(b["evidence_id"], exp["evidence_id"], f"{case_id} evidence_id mismatch at {idx}")


if __name__ == "__main__":
    unittest.main()
