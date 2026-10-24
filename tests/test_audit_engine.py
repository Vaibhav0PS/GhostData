"""Unit tests for the end-to-end AuditEngine."""

import json
import sys
import unittest
from pathlib import Path

# Add code directory to path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "code"))

import pandas as pd
from audit_engine import AuditEngine


class TestAuditEngine(unittest.TestCase):
    """Tests for the end-to-end deletion audit engine."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.engine = AuditEngine(dataset_dir="dataset")

    def test_not_applicable_requests(self) -> None:
        """Verifies that non-deletion requests produce NOT_APPLICABLE with empty steps."""
        non_del_req = {
            "case_id": "case_534",
            "email": "mlim7637@gmail.com",
            "requested_at": "2026-08-28T09:00:00Z",
            "reported_status": "NOT_STARTED",
            "reported_at": "2026-08-28T09:00:00Z",
            "audit_at": "2026-09-10T09:00:00Z",
            "request_text": "Please stop the promotional emails. I still need the account and my order history, so I am not asking for deletion.",
        }
        res = self.engine.audit_case(non_del_req)
        self.assertEqual(res.deletion_status, "NOT_APPLICABLE")
        self.assertEqual(res.steps, [])
        self.assertEqual(res.steps_json, "[]")

    def test_sample_case_05_incomplete_drift(self) -> None:
        """Verifies that case_05 detects failover replica drift on account_005 as INCOMPLETE."""
        df_samples = pd.read_csv("dataset/sample_deletion_requests.csv")
        r5 = df_samples[df_samples["case_id"] == "case_05"].iloc[0].to_dict()
        res = self.engine.audit_case(r5)

        self.assertEqual(res.deletion_status, "INCOMPLETE")
        self.assertTrue(len(res.steps) >= 3)

        # First step must be FINDING on account_005
        s1 = res.steps[0]
        self.assertEqual(s1.phase, "FINDING")
        self.assertEqual(s1.resource_id, "account_005")
        self.assertEqual(s1.operation, "REPORT_REMAINING_RECORD")
        self.assertEqual(s1.evidence_id, "evidence_54")

    def test_sample_case_11_incomplete_multi_phase(self) -> None:
        """Verifies that case_11 generates all required findings, remediations, and verifications."""
        df_samples = pd.read_csv("dataset/sample_deletion_requests.csv")
        r11 = df_samples[df_samples["case_id"] == "case_11"].iloc[0].to_dict()
        res = self.engine.audit_case(r11)

        self.assertEqual(res.deletion_status, "INCOMPLETE")
        phases = [s.phase for s in res.steps]
        self.assertIn("FINDING", phases)
        self.assertIn("REMEDIATION", phases)
        self.assertIn("VERIFICATION", phases)

        # Finding on data_flow_9522, search_052, analytics_2034, support_864
        finding_ops = {s.resource_id: s.operation for s in res.steps if s.phase == "FINDING"}
        self.assertIn("data_flow_9522", finding_ops)
        self.assertIn("search_052", finding_ops)

    def test_consecutive_step_numbering(self) -> None:
        """Verifies that step_no starts at 1 and increases consecutively with no gaps."""
        df_samples = pd.read_csv("dataset/sample_deletion_requests.csv")
        for _, row in df_samples.iloc[:5].iterrows():
            res = self.engine.audit_case(row.to_dict())
            if res.steps:
                step_nos = [s.step_no for s in res.steps]
                self.assertEqual(step_nos, list(range(1, len(res.steps) + 1)))


if __name__ == "__main__":
    unittest.main()
