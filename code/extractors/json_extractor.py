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

        # Case 2: Multi-service resource export format (e.g. multi-resource bundle files)
        elif "service_exports" in data and isinstance(data["service_exports"], dict):
            for svc_name, categories in data["service_exports"].items():
                if not isinstance(categories, dict):
                    continue
                for cat_name, items in categories.items():
                    if not isinstance(items, list):
                        continue
                    for item in items:
                        if isinstance(item, dict):
                            rec = self._parse_service_export_item(
                                file_id=file_id,
                                file_path=file_path,
                                origin=origin,
                                manifest_captured_at=captured_at,
                                top_exported_at=top_exported_at,
                                service_name=svc_name,
                                category=cat_name,
                                item=item,
                            )
                            records.append(rec)

        # Case 3: Single collection or report format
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
        lookup_val = record_dict.get("lookup_value")
        if not user_id and lookup_val and str(lookup_val).startswith("user_"):
            user_id = str(lookup_val)
        user_id = str(user_id).strip() if user_id else None

        email = (
            record_dict.get("email")
            or record_dict.get("customer_email")
            or record_dict.get("requester_email")
            or record_dict.get("owner_email")
            or doc_dict.get("email")
        )
        # Check if subject_reference or lookup_value looks like an email
        subj_ref = record_dict.get("subject_reference")
        if not email and subj_ref and "@" in str(subj_ref):
            email = str(subj_ref)
        if not email and lookup_val and "@" in str(lookup_val):
            email = str(lookup_val)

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

        retention_until = record_dict.get("retention_until") or record_dict.get("retained_until")
        retention_until = str(retention_until).strip() if retention_until else None

        # Determine observed state
        result_flag = str(record_dict.get("result", "")).upper()
        if result_flag in ("NOT_FOUND", "MISS"):
            observed_state = "ABSENT"
        elif result_flag in ("FOUND", "HIT", "IDENTIFIABLE"):
            observed_state = "PRESENT"
        elif result_flag == "ACTIVE":
            observed_state = "ACTIVE"
        elif result_flag == "DISABLED":
            observed_state = "DISABLED"
        elif result_flag == "BLOCKED":
            observed_state = "BLOCKED"
        elif result_flag == "ANONYMIZED":
            observed_state = "ANONYMIZED"
        elif result_flag == "REDACTED":
            observed_state = "REDACTED"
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
        elif resource_id.startswith("tombstone_"):
            if not email and not phone and not email_hash:
                observed_state = "REDACTED"
            else:
                observed_state = "PRESENT"
        elif resource_id.startswith("support_"):
            if not email and not phone:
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

    def _parse_service_export_item(
        self,
        file_id: str,
        file_path: str,
        origin: str,
        manifest_captured_at: str,
        top_exported_at: str,
        service_name: str,
        category: str,
        item: Dict[str, Any],
    ) -> EvidenceRecord:
        resource_id = str(item.get("resource_id", "")).strip()
        system_id = system_for_resource(resource_id, default=service_name)
        effective_ts = str(item.get("observed_at") or top_exported_at).strip()

        user_id = None
        email = None
        phone = None
        email_hash = None
        retention_until = None
        observed_state = "UNKNOWN"

        if service_name == "account_service":
            prof = item.get("profile") or {}
            user_id = prof.get("customer_reference")
            email = prof.get("email")
            phone = prof.get("phone")
            email_hash = prof.get("email_hash")
            status_code = item.get("status_code")
            if status_code == 200:
                observed_state = "PRESENT"
            elif status_code == 404:
                observed_state = "ABSENT"

        elif service_name == "analytics_platform":
            user_id = item.get("customer_reference")
            email = item.get("email")
            phone = item.get("phone")
            email_hash = item.get("email_hash")
            if not email and not user_id and not phone and not email_hash:
                observed_state = "ANONYMIZED"
            else:
                observed_state = "PRESENT"

        elif service_name == "backup_service":
            user_id = item.get("customer_reference")
            email = item.get("customer_email")
            ra = item.get("restore_allowed")
            if ra in (True, 1, "true", "1"):
                observed_state = "ACTIVE"
            elif ra in (False, 0, "false", "0"):
                observed_state = "BLOCKED"

        elif service_name == "export_service":
            user_id = item.get("customer_reference")
            email = item.get("owner_email")
            phone = item.get("owner_phone")
            observed_state = "PRESENT"

        elif service_name == "integration_service":
            user_id = item.get("customer_reference")
            email = item.get("customer_email")
            en = item.get("enabled")
            if en in (True, 1, "true", "1"):
                observed_state = "ACTIVE"
            elif en in (False, 0, "false", "0"):
                observed_state = "DISABLED"

        elif service_name == "search_service":
            hits = item.get("hits") or {}
            docs = hits.get("documents") or []
            total = hits.get("total", 0)
            if docs and isinstance(docs[0], dict):
                user_id = docs[0].get("customer_reference")
                email = docs[0].get("email") or item.get("query")
                phone = docs[0].get("phone")
                email_hash = docs[0].get("email_hash")
            else:
                email = item.get("query")

            if total > 0:
                observed_state = "PRESENT"
            else:
                observed_state = "ABSENT"

        elif service_name == "security_service":
            user_id = item.get("subject_reference")
            retention_until = item.get("retention_until")
            observed_state = "PRESENT"

        elif service_name == "support_platform":
            user_id = item.get("customer_reference")
            email = item.get("requester_email")
            phone = item.get("requester_phone")
            if not email and not phone:
                observed_state = "REDACTED"
            else:
                observed_state = "PRESENT"

        user_id = str(user_id).strip() if user_id else None
        email = str(email).strip().lower() if email else None
        phone = str(phone).strip() if phone else None
        email_hash = str(email_hash).strip().lower() if email_hash else None
        retention_until = str(retention_until).strip() if retention_until else None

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
            raw_fields=item,
            details=f"Service export {service_name}:{category}",
        )
