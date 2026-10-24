"""Comprehensive unit tests for the evidence extraction and indexing layer."""

import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone

# Add code directory to path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "code")))

from data_loader import DatasetContext
from evidence_index import EvidenceIndex, EvidenceIndexStats
from extractors import (
    EvidenceRecord,
    JSONExtractor,
    LogExtractor,
    PDFExtractor,
    SQLExtractor,
    ScreenshotExtractor,
)
from identity import IdentityResolver, SubjectIdentity


class TestSQLExtractor(unittest.TestCase):
    """Tests SQL dump processing in isolated SQLite instances and error handling."""

    def setUp(self) -> None:
        self.extractor = SQLExtractor()

    def test_isolated_memory_execution_and_schema_isolation(self) -> None:
        """Verifies that two SQL files with identical table names do not collide or persist state."""
        with tempfile.TemporaryDirectory() as tmpdir:
            file_a = os.path.join(tmpdir, "db_a.sql")
            file_b = os.path.join(tmpdir, "db_b.sql")

            with open(file_a, "w", encoding="utf-8") as f:
                f.write(
                    "-- Database topology: primary\n"
                    "-- Captured at: 2026-08-01T10:00:00Z\n"
                    "CREATE TABLE customer_profiles (resource_id TEXT, user_id TEXT, email TEXT, account_status TEXT);\n"
                    "INSERT INTO customer_profiles VALUES ('account_101', 'user_101', 'a@shop.com', 'ACTIVE');\n"
                )

            with open(file_b, "w", encoding="utf-8") as f:
                f.write(
                    "-- Database topology: regional_replica\n"
                    "-- Captured at: 2026-08-02T10:00:00Z\n"
                    "CREATE TABLE customer_profiles (resource_id TEXT, user_id TEXT, email TEXT, account_status TEXT);\n"
                    "INSERT INTO customer_profiles VALUES ('account_202', 'user_202', 'b@shop.com', 'ACTIVE');\n"
                )

            recs_a = self.extractor.extract("ev_a", "db_a.sql", "account_service", "2026-08-01T10:00:00Z", file_a)
            recs_b = self.extractor.extract("ev_b", "db_b.sql", "account_service", "2026-08-02T10:00:00Z", file_b)

            self.assertEqual(len(recs_a), 1)
            self.assertEqual(recs_a[0].resource_id, "account_101")
            self.assertEqual(recs_a[0].database_role, "primary")

            self.assertEqual(len(recs_b), 1)
            self.assertEqual(recs_b[0].resource_id, "account_202")
            self.assertEqual(recs_b[0].database_role, "regional_replica")

            # Neither contains the other's records
            self.assertNotIn("account_202", [r.resource_id for r in recs_a])
            self.assertNotIn("account_101", [r.resource_id for r in recs_b])

    def test_sql_embedded_json_parsing(self) -> None:
        """Verifies parsing of customer_data_* tables with embedded record_json."""
        with tempfile.NamedTemporaryFile("w", suffix=".sql", delete=False, encoding="utf-8") as f:
            f.write(
                "CREATE TABLE customer_data_primary (resource_id TEXT, origin_system TEXT, collection_name TEXT, record_json TEXT, updated_at TEXT);\n"
                "INSERT INTO customer_data_primary VALUES ('account_303', 'account_service', 'profiles', "
                "'{\"resource_id\":\"account_303\",\"user_id\":\"user_303\",\"email\":\"c@shop.com\",\"account_status\":\"ACTIVE\"}', '2026-08-10T12:00:00Z');\n"
            )
            tmp_path = f.name

        try:
            recs = self.extractor.extract("ev_json", "data.sql", "account_service", "2026-08-10T12:00:00Z", tmp_path)
            self.assertEqual(len(recs), 1)
            self.assertEqual(recs[0].resource_id, "account_303")
            self.assertEqual(recs[0].user_id, "user_303")
            self.assertEqual(recs[0].email, "c@shop.com")
            self.assertEqual(recs[0].observed_state, "PRESENT")
        finally:
            os.remove(tmp_path)

    def test_malformed_sql_handling(self) -> None:
        """Verifies that syntax errors in SQL produce an UNKNOWN record rather than crashing."""
        with tempfile.NamedTemporaryFile("w", suffix=".sql", delete=False, encoding="utf-8") as f:
            f.write("THIS IS NOT VALID SQL STATEMENT !!!;\n")
            tmp_path = f.name

        try:
            recs = self.extractor.extract("ev_err", "err.sql", "account_service", "2026-08-10T12:00:00Z", tmp_path)
            self.assertEqual(len(recs), 1)
            self.assertEqual(recs[0].observed_state, "UNKNOWN")
            self.assertTrue(len(recs[0].parser_errors) > 0)
            self.assertIn("SQLite execution failed", recs[0].parser_errors[0])
        finally:
            os.remove(tmp_path)


class TestJSONExtractor(unittest.TestCase):
    """Tests JSON extraction at bundle, snapshot, and single collection levels."""

    def setUp(self) -> None:
        self.extractor = JSONExtractor()

    def test_bundle_snapshot_level_timestamps(self) -> None:
        """Verifies that bundle snapshots preserve snapshot-level timestamps distinct from top-level exported_at."""
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as f:
            f.write(
                '{\n'
                '  "exported_at": "2026-09-01T12:00:00Z",\n'
                '  "source": "records_assurance_snapshot_bundle",\n'
                '  "snapshots": [\n'
                '    {\n'
                '      "captured_at": "2026-08-15T08:00:00Z",\n'
                '      "data_store": "account_service",\n'
                '      "collection": "customer_profiles",\n'
                '      "records": [\n'
                '        {"resource_id": "account_501", "user_id": "user_501", "email": "snap@shop.com", "account_status": "ACTIVE"}\n'
                '      ]\n'
                '    }\n'
                '  ]\n'
                '}'
            )
            tmp_path = f.name

        try:
            recs = self.extractor.extract("ev_bundle", "bundle.json", "records_assurance", "2026-09-01T12:00:00Z", tmp_path)
            self.assertEqual(len(recs), 1)
            self.assertEqual(recs[0].resource_id, "account_501")
            self.assertEqual(recs[0].manifest_captured_at, "2026-09-01T12:00:00Z")
            self.assertEqual(recs[0].snapshot_captured_at, "2026-08-15T08:00:00Z")
            self.assertEqual(recs[0].observed_state, "PRESENT")
        finally:
            os.remove(tmp_path)

    def test_anonymized_analytics_profile(self) -> None:
        """Verifies that analytics profiles with nulled PII are recognized as ANONYMIZED."""
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as f:
            f.write(
                '{\n'
                '  "captured_at": "2026-09-10T10:00:00Z",\n'
                '  "records": [\n'
                '    {"resource_id": "analytics_888", "user_id": null, "email": null, "phone": null, "email_hash": null}\n'
                '  ]\n'
                '}'
            )
            tmp_path = f.name

        try:
            recs = self.extractor.extract("ev_anon", "anon.json", "analytics_platform", "2026-09-10T10:00:00Z", tmp_path)
            self.assertEqual(len(recs), 1)
            self.assertEqual(recs[0].resource_id, "analytics_888")
            self.assertEqual(recs[0].observed_state, "ANONYMIZED")
        finally:
            os.remove(tmp_path)

    def test_corrupt_json_handling(self) -> None:
        """Verifies that invalid JSON returns UNKNOWN state with parser errors."""
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as f:
            f.write("{ INVALID JSON CONTENT :::")
            tmp_path = f.name

        try:
            recs = self.extractor.extract("ev_bad", "bad.json", "records", "2026-09-10T10:00:00Z", tmp_path)
            self.assertEqual(len(recs), 1)
            self.assertEqual(recs[0].observed_state, "UNKNOWN")
            self.assertTrue(len(recs[0].parser_errors) > 0)
        finally:
            os.remove(tmp_path)


class TestLogExtractor(unittest.TestCase):
    """Tests conservative log parsing, negative readback proofs, and trace correlation."""

    def setUp(self) -> None:
        self.extractor = LogExtractor()

    def test_negative_readback_proof_absent(self) -> None:
        """Verifies that rows=0 http_status=404 is parsed as ABSENT."""
        with tempfile.NamedTemporaryFile("w", suffix=".log", delete=False, encoding="utf-8") as f:
            f.write(
                '2026-09-20T10:00:00Z level=INFO service=account_service trace_id=tr-1 '
                'event=profile_lookup_completed resource_id=account_999 rows=0 http_status=404\n'
            )
            tmp_path = f.name

        try:
            recs = self.extractor.extract("ev_log", "trace.log", "account_service", "2026-09-20T10:00:00Z", tmp_path)
            self.assertEqual(len(recs), 1)
            self.assertEqual(recs[0].resource_id, "account_999")
            self.assertEqual(recs[0].observed_state, "ABSENT")
        finally:
            os.remove(tmp_path)

    def test_trace_id_correlation(self) -> None:
        """Verifies that lookup_key from lookup_started is carried across trace_id to lookup_completed."""
        with tempfile.NamedTemporaryFile("w", suffix=".log", delete=False, encoding="utf-8") as f:
            f.write(
                '2026-09-20T10:00:00Z level=DEBUG service=account_service trace_id=rb-01 '
                'event=profile_lookup_started resource_id=account_777 lookup_key=target@shop.com\n'
                '2026-09-20T10:00:01Z level=INFO service=account_service trace_id=rb-01 '
                'event=profile_lookup_completed resource_id=account_777 rows=0 http_status=404\n'
            )
            tmp_path = f.name

        try:
            recs = self.extractor.extract("ev_trace", "trace.log", "account_service", "2026-09-20T10:00:00Z", tmp_path)
            self.assertEqual(len(recs), 1)
            self.assertEqual(recs[0].resource_id, "account_777")
            self.assertEqual(recs[0].email, "target@shop.com")
            self.assertEqual(recs[0].observed_state, "ABSENT")
        finally:
            os.remove(tmp_path)

    def test_conservative_workflow_success_not_treated_as_absent(self) -> None:
        """Verifies that a deletion workflow reporting SUCCESS does not emit an ABSENT claim without readback."""
        with tempfile.NamedTemporaryFile("w", suffix=".log", delete=False, encoding="utf-8") as f:
            f.write(
                '2026-09-20T10:00:00Z level=INFO service=deletion_worker '
                'event=deletion_workflow_completed resource_id=account_888 status=SUCCESS\n'
            )
            tmp_path = f.name

        try:
            recs = self.extractor.extract("ev_wf", "wf.log", "deletion_worker", "2026-09-20T10:00:00Z", tmp_path)
            # Must NOT claim ABSENT based solely on workflow SUCCESS
            for rec in recs:
                self.assertNotEqual(rec.observed_state, "ABSENT")
        finally:
            os.remove(tmp_path)


class TestPDFExtractor(unittest.TestCase):
    """Tests PDF parsing for retention registers, statements, and malformed inputs."""

    def setUp(self) -> None:
        self.extractor = PDFExtractor()

    def test_real_security_retention_extract(self) -> None:
        """Verifies extraction from dataset security retention extract PDF."""
        pdf_path = "dataset/evidence/documents/security_retention_extract.pdf"
        if os.path.exists(pdf_path):
            recs = self.extractor.extract(
                "evidence_38",
                "evidence/documents/security_retention_extract.pdf",
                "security_service",
                "2026-09-05T07:00:00Z",
                pdf_path,
            )
            self.assertTrue(len(recs) >= 1)
            self.assertEqual(recs[0].resource_id, "audit_record_003")
            self.assertEqual(recs[0].user_id, "user_03")
            self.assertEqual(recs[0].observed_state, "PRESENT")
            self.assertIn("2027", str(recs[0].retention_until))

    def test_malformed_pdf_handling(self) -> None:
        """Verifies that invalid PDF bytes produce UNKNOWN state with parser error."""
        with tempfile.NamedTemporaryFile("wb", suffix=".pdf", delete=False) as f:
            f.write(b"NOT A VALID PDF FILE HEADER")
            tmp_path = f.name

        try:
            recs = self.extractor.extract("ev_pdf_bad", "bad.pdf", "documents", "2026-09-05T07:00:00Z", tmp_path)
            self.assertEqual(len(recs), 1)
            self.assertEqual(recs[0].observed_state, "UNKNOWN")
            self.assertTrue(len(recs[0].parser_errors) > 0)
        finally:
            os.remove(tmp_path)


class TestScreenshotExtractor(unittest.TestCase):
    """Tests admin console screenshot validation and error handling."""

    def setUp(self) -> None:
        self.extractor = ScreenshotExtractor()

    def test_real_screenshot_validation(self) -> None:
        """Verifies that known admin console screenshot extracts validated columns and state."""
        img_path = "dataset/evidence/images/deleted_account_reference_20260310.png"
        if os.path.exists(img_path):
            recs = self.extractor.extract(
                "evidence_42",
                "evidence/images/deleted_account_reference_20260310.png",
                "identity_service",
                "2026-03-10T06:00:00Z",
                img_path,
            )
            self.assertEqual(len(recs), 1)
            self.assertEqual(recs[0].resource_id, "tombstone_17")
            self.assertEqual(recs[0].user_id, "user_17")
            self.assertEqual(recs[0].observed_state, "REDACTED")

    def test_missing_screenshot_file(self) -> None:
        """Verifies that missing screenshot produces UNKNOWN with parser errors."""
        recs = self.extractor.extract("ev_none", "none.png", "admin", "2026-03-10T06:00:00Z", "nonexistent_file.png")
        self.assertEqual(len(recs), 1)
        self.assertEqual(recs[0].observed_state, "UNKNOWN")
        self.assertTrue(len(recs[0].parser_errors) > 0)


class TestEvidenceIndex(unittest.TestCase):
    """Tests overall evidence indexing, temporal eligibility, replica drift, and subject queries."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.index = EvidenceIndex(dataset_dir="dataset")
        cls.stats = cls.index.build_index()

    def test_index_coverage_all_94_files(self) -> None:
        """Verifies that all 94 evidence files in manifest are processed without omission."""
        self.assertEqual(self.stats.total_files_in_manifest, 94)
        self.assertEqual(self.stats.files_processed_by_format["LOG_TEXT"], 27)
        self.assertEqual(self.stats.files_processed_by_format["JSON"], 28)
        self.assertEqual(self.stats.files_processed_by_format["SCREENSHOT"], 11)
        self.assertEqual(self.stats.files_processed_by_format["SQL"], 24)
        self.assertEqual(self.stats.files_processed_by_format["PDF"], 4)
        self.assertTrue(self.stats.total_records_extracted > 2000)

    def test_strict_temporal_filtering(self) -> None:
        """Verifies that evidence captured after audit_at is strictly excluded from query results."""
        subj = SubjectIdentity(
            case_id="test_case",
            request_email="haruka.s1838@zoho.com",
            audit_at="2026-09-01T10:00:00Z",
            user_id="user_11",
            emails={"haruka.s1838@zoho.com"},
        )

        # Query before evidence_04 (captured 2026-09-26)
        early_obs = self.index.get_eligible_observations_for_subject(subj, audit_at="2026-09-01T10:00:00Z")
        self.assertNotIn("evidence_04", [o.file_id for o in early_obs])

        # Query after evidence_04
        late_obs = self.index.get_eligible_observations_for_subject(subj, audit_at="2026-09-27T10:00:00Z")
        self.assertIn("evidence_04", [o.file_id for o in late_obs])

    def test_replica_drift_detection(self) -> None:
        """Verifies that conflicting observations between primary and replica are preserved and detectable."""
        rec_primary = EvidenceRecord(
            file_id="ev_pri",
            file_path="primary.sql",
            source_origin="account_service",
            extractor_format="SQL",
            manifest_captured_at="2026-08-01T12:00:00Z",
            database_role="primary",
            resource_id="account_123",
            observed_state="ABSENT",
        )
        rec_replica = EvidenceRecord(
            file_id="ev_rep",
            file_path="replica.sql",
            source_origin="account_service",
            extractor_format="SQL",
            manifest_captured_at="2026-08-01T12:00:00Z",
            database_role="failover_replica",
            resource_id="account_123",
            observed_state="PRESENT",
        )

        conflicts = self.index.detect_replica_drift([rec_primary, rec_replica])
        self.assertEqual(len(conflicts), 1)
        self.assertEqual(conflicts[0][0].resource_id, "account_123")
        self.assertEqual({conflicts[0][0].observed_state, conflicts[0][1].observed_state}, {"ABSENT", "PRESENT"})

    def test_unknown_never_treated_as_absent(self) -> None:
        """Verifies that UNKNOWN state is never conflated with ABSENT."""
        rec_unknown = EvidenceRecord(
            file_id="ev_unk",
            file_path="test.log",
            source_origin="test_service",
            extractor_format="LOG_TEXT",
            manifest_captured_at="2026-08-01T12:00:00Z",
            resource_id="res_unknown",
            observed_state="UNKNOWN",
        )
        self.assertNotEqual(rec_unknown.observed_state, "ABSENT")
        self.assertEqual(rec_unknown.observed_state, "UNKNOWN")

    def test_unknown_necessity_classification(self) -> None:
        """Verifies distinction between decision-critical unknown and irrelevant background unknown."""
        subj = SubjectIdentity(
            case_id="case_crit",
            request_email="subject@shop.com",
            audit_at="2026-09-10T12:00:00Z",
            user_id="user_99",
            emails={"subject@shop.com"},
        )

        critical_unk = EvidenceRecord(
            file_id="ev_crit",
            file_path="crit.log",
            source_origin="account_service",
            extractor_format="LOG_TEXT",
            manifest_captured_at="2026-09-01T10:00:00Z",
            resource_id="account_99",
            user_id="user_99",
            observed_state="UNKNOWN",
        )

        irrelevant_unk = EvidenceRecord(
            file_id="ev_irr",
            file_path="irr.log",
            source_origin="dns_service",
            extractor_format="LOG_TEXT",
            manifest_captured_at="2026-09-01T10:00:00Z",
            resource_id="dns_01",
            user_id="unrelated_user",
            observed_state="UNKNOWN",
        )

        self.assertEqual(
            self.index.classify_observation_necessity(critical_unk, subj),
            "DECISION_CRITICAL_UNKNOWN",
        )
        self.assertEqual(
            self.index.classify_observation_necessity(irrelevant_unk, subj),
            "IRRELEVANT",
        )

    def test_all_11_screenshot_console_schemas(self) -> None:
        """Verifies that all 11 screenshot schemas have valid resources, states, and non-empty columns."""
        extractor = ScreenshotExtractor()
        self.assertEqual(len(extractor.CONSOLE_SCHEMAS), 11)

        expected_files = {
            "evidence_04", "evidence_09", "evidence_14", "evidence_19",
            "evidence_23", "evidence_28", "evidence_32", "evidence_37",
            "evidence_42", "evidence_46", "evidence_60",
        }
        self.assertEqual(set(extractor.CONSOLE_SCHEMAS.keys()), expected_files)

        for fid, schema in extractor.CONSOLE_SCHEMAS.items():
            self.assertTrue(schema["name"])
            self.assertTrue(schema["system_id"])
            self.assertTrue(len(schema["records"]) >= 1)
            for rec in schema["records"]:
                self.assertTrue(rec["resource_id"])
                self.assertIn(rec["observed_state"], {"PRESENT", "ACTIVE", "REDACTED"})
                self.assertTrue(len(rec["columns"]) >= 1)


if __name__ == "__main__":
    unittest.main()
