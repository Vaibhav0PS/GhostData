"""Evidence indexing layer normalizing and indexing multi-format evidence records."""

from __future__ import annotations

import os
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set, Tuple

from data_loader import DatasetContext, load_csv_file
from extractors import (
    BaseExtractor,
    EvidenceRecord,
    JSONExtractor,
    LogExtractor,
    PDFExtractor,
    SQLExtractor,
    ScreenshotExtractor,
)
from identity import SubjectIdentity, normalize_email, normalize_hash, normalize_phone
from timeline import evaluate_evidence_file_eligibility


@dataclass
class EvidenceIndexStats:
    """Diagnostic statistics for evidence extraction coverage."""

    total_files_in_manifest: int = 0
    files_processed_by_format: Dict[str, int] = field(default_factory=lambda: defaultdict(int))
    records_extracted_by_format: Dict[str, int] = field(default_factory=lambda: defaultdict(int))
    total_records_extracted: int = 0
    unresolved_unknown_records: int = 0
    parser_error_count: int = 0


class EvidenceIndex:
    """Loads, extracts, normalizes, and indexes all participant-visible evidence."""

    def __init__(self, dataset_dir: str = "dataset") -> None:
        self.dataset_dir = dataset_dir
        self.extractors: Dict[str, BaseExtractor] = {
            "sql": SQLExtractor(),
            "json": JSONExtractor(),
            "log": LogExtractor(),
            "txt": LogExtractor(),
            "pdf": PDFExtractor(),
            "png": ScreenshotExtractor(),
        }

        # Extracted records
        self.records_by_file_id: Dict[str, List[EvidenceRecord]] = defaultdict(list)
        self.records_by_resource_id: Dict[str, List[EvidenceRecord]] = defaultdict(list)
        self.records_by_user_id: Dict[str, List[EvidenceRecord]] = defaultdict(list)
        self.records_by_email: Dict[str, List[EvidenceRecord]] = defaultdict(list)
        self.records_by_phone: Dict[str, List[EvidenceRecord]] = defaultdict(list)
        self.records_by_hash: Dict[str, List[EvidenceRecord]] = defaultdict(list)

        self.all_records: List[EvidenceRecord] = []
        self.manifest_rows: List[Dict[str, str]] = []
        self.stats = EvidenceIndexStats()

    def build_index(self, evidence_files: Optional[List[Dict[str, str]]] = None) -> EvidenceIndexStats:
        """Processes and indexes all evidence files."""
        if evidence_files is None:
            manifest_path = os.path.join(self.dataset_dir, "evidence_files.csv")
            evidence_files = load_csv_file(manifest_path, "evidence_files")

        self.manifest_rows = evidence_files
        self.stats.total_files_in_manifest = len(evidence_files)

        for row in evidence_files:
            file_id = row["file_id"].strip()
            rel_path = row["file_path"].strip()
            origin = row["origin"].strip()
            captured_at = row["captured_at"].strip()

            full_path = os.path.join(self.dataset_dir, rel_path)
            ext = rel_path.split(".")[-1].lower()

            extractor = self.extractors.get(ext)
            if not extractor:
                rec = EvidenceRecord(
                    file_id=file_id,
                    file_path=rel_path,
                    source_origin=origin,
                    extractor_format=ext.upper(),
                    manifest_captured_at=captured_at,
                    observed_state="UNKNOWN",
                    parser_errors=[f"Unsupported file extension: {ext}"],
                )
                self._index_record(rec)
                self.stats.files_processed_by_format["unsupported"] += 1
                continue

            extracted_list = extractor.extract(
                file_id=file_id,
                file_path=rel_path,
                origin=origin,
                captured_at=captured_at,
                full_path=full_path,
            )

            fmt_name = extracted_list[0].extractor_format if extracted_list else ext.upper()
            self.stats.files_processed_by_format[fmt_name] += 1

            for rec in extracted_list:
                self._index_record(rec)

        self.stats.total_records_extracted = len(self.all_records)
        return self.stats

    def _index_record(self, rec: EvidenceRecord) -> None:
        """Stores a normalized record across identifier and resource lookup indices."""
        self.all_records.append(rec)
        self.records_by_file_id[rec.file_id].append(rec)

        self.stats.records_extracted_by_format[rec.extractor_format] += 1
        if rec.observed_state == "UNKNOWN":
            self.stats.unresolved_unknown_records += 1
        if rec.parser_errors:
            self.stats.parser_error_count += len(rec.parser_errors)

        if rec.resource_id:
            self.records_by_resource_id[rec.resource_id].append(rec)

        if rec.user_id:
            self.records_by_user_id[rec.user_id].append(rec)

        if rec.email:
            norm_em = normalize_email(rec.email)
            self.records_by_email[norm_em].append(rec)

        if rec.phone:
            norm_ph = normalize_phone(rec.phone)
            self.records_by_phone[norm_ph].append(rec)

        if rec.email_hash:
            norm_h = normalize_hash(rec.email_hash)
            self.records_by_hash[norm_h].append(rec)

    def get_eligible_observations_for_subject(
        self,
        subject: SubjectIdentity,
        audit_at: str,
    ) -> List[EvidenceRecord]:
        """Returns all temporally eligible evidence observations linked to the subject.

        Preserves conflicting observations (e.g. primary vs replica drift).
        Never treats UNKNOWN as ABSENT.
        Strictly excludes records captured after audit_at.
        """
        candidate_records: Set[int] = set()

        # 1. Match by user_id
        if subject.user_id:
            for idx, rec in enumerate(self.all_records):
                if rec.user_id and rec.user_id == subject.user_id:
                    candidate_records.add(idx)

        # 2. Match by email
        for email in subject.emails:
            norm_em = normalize_email(email)
            if not norm_em:
                continue
            for idx, rec in enumerate(self.all_records):
                if rec.email and normalize_email(rec.email) == norm_em:
                    candidate_records.add(idx)

        # 3. Match by phone
        for phone in subject.phones:
            norm_ph = normalize_phone(phone)
            if not norm_ph:
                continue
            for idx, rec in enumerate(self.all_records):
                if rec.phone and normalize_phone(rec.phone) == norm_ph:
                    candidate_records.add(idx)

        # 4. Match by email_hash
        for h in subject.email_hashes:
            norm_h = normalize_hash(h)
            if not norm_h:
                continue
            for idx, rec in enumerate(self.all_records):
                if rec.email_hash and normalize_hash(rec.email_hash) == norm_h:
                    candidate_records.add(idx)

        # 5. Match by linked resource IDs
        for res_id in subject.linked_resource_ids:
            for idx, rec in enumerate(self.all_records):
                if rec.resource_id and rec.resource_id == res_id:
                    candidate_records.add(idx)

        eligible: List[EvidenceRecord] = []
        for idx in sorted(list(candidate_records)):
            rec = self.all_records[idx]
            # Strict temporal filtering via timeline contract
            if rec.is_temporally_eligible(audit_at):
                eligible.append(rec)

        return eligible

    def classify_observation_necessity(
        self,
        record: EvidenceRecord,
        subject: SubjectIdentity,
    ) -> str:
        """Distinguishes decision-critical facts/unknowns from harmless background observations.

        Returns:
            - 'DECISION_CRITICAL_UNKNOWN': Concerns a subject's resource but state is unresolved.
            - 'DECISION_FACT': Factual observation directly establishing state of a subject's resource.
            - 'IRRELEVANT': Operational trace, health check, background task, or unrelated entity.
        """
        if record.matches_subject(subject):
            if record.observed_state == "UNKNOWN":
                return "DECISION_CRITICAL_UNKNOWN"
            return "DECISION_FACT"
        return "IRRELEVANT"

    def get_decision_critical_unknowns(
        self,
        subject: SubjectIdentity,
        audit_at: str,
    ) -> List[EvidenceRecord]:
        """Returns temporally eligible observations on the subject that remain unresolved (UNKNOWN)."""
        eligible = self.get_eligible_observations_for_subject(subject, audit_at)
        return [r for r in eligible if r.observed_state == "UNKNOWN"]

    def detect_replica_drift(
        self,
        observations: List[EvidenceRecord],
    ) -> List[Tuple[EvidenceRecord, EvidenceRecord]]:
        conflicts: List[Tuple[EvidenceRecord, EvidenceRecord]] = []
        grouped: Dict[str, List[EvidenceRecord]] = defaultdict(list)
        for obs in observations:
            if obs.resource_id:
                grouped[obs.resource_id].append(obs)

        for res_id, recs in grouped.items():
            if len(recs) < 2:
                continue
            # Compare observed states
            states = {r.observed_state for r in recs if r.observed_state != "UNKNOWN"}
            if len(states) > 1:
                # E.g. one primary says ABSENT while replica says PRESENT
                for i in range(len(recs)):
                    for j in range(i + 1, len(recs)):
                        if recs[i].observed_state != recs[j].observed_state:
                            conflicts.append((recs[i], recs[j]))

        return conflicts
