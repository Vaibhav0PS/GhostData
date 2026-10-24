"""JSON evidence extractor inspecting bundles and single collections at file and snapshot levels."""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from .base import BaseExtractor, EvidenceRecord, system_for_resource


class JSONExtractor(BaseExtractor):
    """Extracts evidence records from JSON snapshot bundles, collections, and readbacks."""

    def extract(
        self,
        file_id: str,
        file_path: str,
        origin: str,
        captured_at: str,
        full_path: str,
    ) -> List[EvidenceRecord]:
        records: List[EvidenceRecord] = []

        try:
            with open(full_path, "r", encoding="utf-8", errors="replace") as f:
                data = json.load(f)
        except Exception as e:
            return [
                EvidenceRecord(
                    file_id=file_id,
                    file_path=file_path,
                    source_origin=origin,
                    extractor_format="JSON",
                    manifest_captured_at=captured_at,
                    observed_state="UNKNOWN",
                    parser_errors=[f"Failed to parse JSON file: {e}"],
                )
            ]

        if not isinstance(data, dict):
            # Unexpected top-level array or primitive
            return [
                EvidenceRecord(
                    file_id=file_id,
                    file_path=file_path,
                    source_origin=origin,
                    extractor_format="JSON",
                    manifest_captured_at=captured_at,
                    observed_state="UNKNOWN",
                    parser_errors=["Top-level JSON is not a dictionary"],
                )
            ]

        top_exported_at = data.get("exported_at") or data.get("captured_at") or captured_at

        # Case 1: Multi-snapshot bundle format
        if "snapshots" in data and isinstance(data["snapshots"], list):
            for snapshot in data["snapshots"]:
                if not isinstance(snapshot, dict):
                    continue

                snap_captured_at = snapshot.get("captured_at") or top_exported_at
                data_store = snapshot.get("data_store", origin)
                collection = snapshot.get("collection", "")
                raw_records = snapshot.get("records", [])

                if isinstance(raw_records, list):
                    for raw_rec in raw_records:
                        if isinstance(raw_rec, dict):
                            rec = self._parse_single_record(
                                file_id=file_id,
                                file_path=file_path,
                                origin=origin,
                                manifest_captured_at=captured_at,
                                snapshot_captured_at=snap_captured_at,
                                system_default=data_store,
                                collection=collection,
                                record_dict=raw_rec,
                            )
                            records.append(rec)

        # Case 2: Single collection or report format
        elif "records" in data and isinstance(data["records"], list):
            collection = data.get("collection", "")
            data_source = data.get("source") or data.get("origin") or origin
            for raw_rec in data["records"]:
                if isinstance(raw_rec, dict):
                    rec = self._parse_single_record(
                        file_id=file_id,
                        file_path=file_path,
                        origin=origin,
                        manifest_captured_at=captured_at,
                        snapshot_captured_at=top_exported_at,
                        system_default=data_source,
                        collection=collection,
                        record_dict=raw_rec,
                    )
                    records.append(rec)

        else:
            # Top-level standalone object representing a single record or unknown format
            if "resource_id" in data:
                rec = self._parse_single_record(
                    file_id=file_id,
                    file_path=file_path,
                    origin=origin,
                    manifest_captured_at=captured_at,
                    snapshot_captured_at=top_exported_at,
                    system_default=origin,
                    collection="",
                    record_dict=data,
                )
                records.append(rec)
            else:
                records.append(
                    EvidenceRecord(
                        file_id=file_id,
                        file_path=file_path,
                        source_origin=origin,
                        extractor_format="JSON",
                        manifest_captured_at=captured_at,
                        snapshot_captured_at=top_exported_at,
                        observed_state="UNKNOWN",
                        raw_fields=data,
                        parser_errors=["Unrecognized JSON structure: no snapshots or records list"],
                    )
                )

        return records

    def _parse_single_record(
        self,
        file_id: str,
        file_path: str,
        origin: str,
        manifest_captured_at: str,
        snapshot_captured_at: Optional[str],
        system_default: str,
        collection: str,
        record_dict: Dict[str, Any],
    ) -> EvidenceRecord:
        # Check for nested document (common in search index records: {"document": {...}})
        doc_dict = record_dict.get("document", {}) if isinstance(record_dict.get("document"), dict) else {}

        resource_id = str(
            record_dict.get("resource_id") or doc_dict.get("resource_id") or ""
        ).strip()
        system_id = system_for_resource(resource_id, default=system_default)

        user_id = (
            record_dict.get("user_id")
            or record_dict.get("customer_reference")
            or record_dict.get("subject_reference")
            or doc_dict.get("customer_reference")
            or doc_dict.get("user_id")
        )
        user_id = str(user_id).strip() if user_id else None

        email = (
            record_dict.get("email")
            or record_dict.get("customer_email")
            or record_dict.get("requester_email")
            or record_dict.get("owner_email")
            or doc_dict.get("email")
        )
        # Check if subject_reference looks like an email
        subj_ref = record_dict.get("subject_reference")
        if not email and subj_ref and "@" in str(subj_ref):
            email = str(subj_ref)

        email = str(email).strip().lower() if email else None

        phone = (
            record_dict.get("phone")
            or record_dict.get("requester_phone")
            or record_dict.get("owner_phone")
            or doc_dict.get("phone")
        )
        phone = str(phone).strip() if phone else None

        email_hash = record_dict.get("email_hash") or doc_dict.get("email_hash")
        email_hash = str(email_hash).strip().lower() if email_hash else None

        retention_until = record_dict.get("retention_until")
        retention_until = str(retention_until).strip() if retention_until else None

        # Determine observed state
        result_flag = str(record_dict.get("result", "")).upper()
        if result_flag == "NOT_FOUND":
            observed_state = "ABSENT"
        elif result_flag in ("FOUND", "HIT"):
            observed_state = "PRESENT"
        elif resource_id.startswith("data_flow_"):
            en = record_dict.get("enabled")
            if en in (True, 1, "true", "1"):
                observed_state = "ACTIVE"
            elif en in (False, 0, "false", "0"):
                observed_state = "DISABLED"
            else:
                observed_state = "UNKNOWN"
        elif resource_id.startswith("backup_"):
            ra = record_dict.get("restore_allowed")
            if ra in (True, 1, "true", "1"):
                observed_state = "ACTIVE"
            elif ra in (False, 0, "false", "0"):
                observed_state = "BLOCKED"
            else:
                observed_state = "UNKNOWN"
        elif resource_id.startswith("analytics_"):
            # Anonymized analytics records
            if not email and not user_id and not phone and not email_hash:
                observed_state = "ANONYMIZED"
            else:
                observed_state = "PRESENT"
        elif resource_id.startswith("account_"):
            status = str(record_dict.get("account_status", "")).upper()
            if status == "TOMBSTONE" or (user_id and not email and not phone):
                observed_state = "REDACTED"
            else:
                observed_state = "PRESENT"
        else:
            observed_state = "PRESENT"

        # Embedded record timestamp if present
        rec_ts = record_dict.get("recorded_at") or record_dict.get("captured_at") or record_dict.get("updated_at")
        effective_ts = str(rec_ts).strip() if rec_ts else snapshot_captured_at

        return EvidenceRecord(
            file_id=file_id,
            file_path=file_path,
            source_origin=origin,
            extractor_format="JSON",
            manifest_captured_at=manifest_captured_at,
            snapshot_captured_at=effective_ts,
            system_id=system_id,
            resource_id=resource_id,
            observed_state=observed_state,
            user_id=user_id,
            email=email,
            phone=phone,
            email_hash=email_hash,
            retention_until=retention_until,
            raw_fields=record_dict,
            details=f"JSON collection {collection}",
        )
