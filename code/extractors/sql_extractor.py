"""SQL evidence extractor operating in isolated in-memory SQLite instances."""

from __future__ import annotations

import json
import re
import sqlite3
from typing import Any, Dict, List, Optional

from .base import BaseExtractor, EvidenceRecord, system_for_resource


class SQLExtractor(BaseExtractor):
    """Extracts evidence records from SQL snapshot exports using isolated in-memory SQLite databases."""

    TOPOLOGY_REGEX = re.compile(r"--\s*Database topology:\s*([^\r\n]+)", re.IGNORECASE)
    CAPTURED_AT_REGEX = re.compile(r"--\s*Captured at:\s*([^\r\n]+)", re.IGNORECASE)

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
                content = f.read()
        except Exception as e:
            return [
                EvidenceRecord(
                    file_id=file_id,
                    file_path=file_path,
                    source_origin=origin,
                    extractor_format="SQL",
                    manifest_captured_at=captured_at,
                    observed_state="UNKNOWN",
                    parser_errors=[f"Failed to read file: {e}"],
                )
            ]

        # Extract topology and embedded snapshot timestamp from header comments
        topo_match = self.TOPOLOGY_REGEX.search(content)
        header_topo = topo_match.group(1).strip() if topo_match else None

        ts_match = self.CAPTURED_AT_REGEX.search(content)
        header_ts = ts_match.group(1).strip() if ts_match else None

        # Execute in an isolated in-memory SQLite database
        conn = sqlite3.connect(":memory:")
        try:
            conn.executescript(content)
            cur = conn.cursor()

            # Check for snapshot_scope table
            scope_captured_at: Optional[str] = None
            cur.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='snapshot_scope'"
            )
            if cur.fetchone():
                try:
                    cur.execute("SELECT captured_at FROM snapshot_scope LIMIT 1")
                    row = cur.fetchone()
                    if row and row[0]:
                        scope_captured_at = str(row[0]).strip()
                except Exception:
                    pass

            embedded_ts = header_ts or scope_captured_at or captured_at

            # Find all user tables
            cur.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' AND name != 'snapshot_scope'"
            )
            tables = [r[0] for r in cur.fetchall()]

            for table in tables:
                # Infer database role per table if evident
                db_role = header_topo
                if not db_role:
                    if "primary" in table:
                        db_role = "primary"
                    elif "failover_replica" in table:
                        db_role = "failover_replica"
                    elif "read_replica" in table:
                        db_role = "read_replica"
                    elif "replica" in table:
                        db_role = "replica"
                    elif "reporting" in table:
                        db_role = "reporting_replica"
                    else:
                        db_role = "standalone"

                # Query columns
                cur.execute(f"PRAGMA table_info({table})")
                cols = [c[1] for c in cur.fetchall()]
                cur.execute(f"SELECT * FROM {table}")
                rows = cur.fetchall()

                for row_tuple in rows:
                    row_dict: Dict[str, Any] = dict(zip(cols, row_tuple))

                    # Handle tables with embedded JSON records (e.g. customer_data_primary)
                    if "record_json" in row_dict and row_dict["record_json"]:
                        json_str = row_dict["record_json"]
                        try:
                            parsed_json = json.loads(json_str)
                            rec = self._parse_json_record(
                                file_id=file_id,
                                file_path=file_path,
                                origin=origin,
                                manifest_captured_at=captured_at,
                                snapshot_captured_at=embedded_ts,
                                database_role=db_role,
                                table_name=table,
                                outer_row=row_dict,
                                inner_json=parsed_json,
                            )
                            records.append(rec)
                            continue
                        except Exception as je:
                            # If JSON decoding fails, record as UNKNOWN
                            records.append(
                                EvidenceRecord(
                                    file_id=file_id,
                                    file_path=file_path,
                                    source_origin=origin,
                                    extractor_format="SQL",
                                    manifest_captured_at=captured_at,
                                    snapshot_captured_at=embedded_ts,
                                    database_role=db_role,
                                    resource_id=str(row_dict.get("resource_id", "")),
                                    observed_state="UNKNOWN",
                                    raw_fields=row_dict,
                                    parser_errors=[f"Corrupt record_json: {je}"],
                                )
                            )
                            continue

                    # Standard table row
                    rec = self._parse_standard_row(
                        file_id=file_id,
                        file_path=file_path,
                        origin=origin,
                        manifest_captured_at=captured_at,
                        snapshot_captured_at=embedded_ts,
                        database_role=db_role,
                        table_name=table,
                        row=row_dict,
                    )
                    records.append(rec)

        except Exception as err:
            records.append(
                EvidenceRecord(
                    file_id=file_id,
                    file_path=file_path,
                    source_origin=origin,
                    extractor_format="SQL",
                    manifest_captured_at=captured_at,
                    observed_state="UNKNOWN",
                    parser_errors=[f"SQLite execution failed: {err}"],
                )
            )
        finally:
            conn.close()

        return records

    def _parse_standard_row(
        self,
        file_id: str,
        file_path: str,
        origin: str,
        manifest_captured_at: str,
        snapshot_captured_at: Optional[str],
        database_role: Optional[str],
        table_name: str,
        row: Dict[str, Any],
    ) -> EvidenceRecord:
        resource_id = str(row.get("resource_id") or "").strip()
        system_id = system_for_resource(resource_id, default=origin)

        # Identifiers
        user_id = row.get("user_id") or row.get("customer_reference") or row.get("subject_reference")
        user_id = str(user_id).strip() if user_id else None

        email = row.get("email") or row.get("customer_email") or row.get("requester_email") or row.get("owner_email")
        email = str(email).strip().lower() if email else None

        phone = row.get("phone") or row.get("requester_phone") or row.get("owner_phone")
        phone = str(phone).strip() if phone else None

        email_hash = row.get("email_hash")
        email_hash = str(email_hash).strip().lower() if email_hash else None

        retention_until = row.get("retention_until")
        retention_until = str(retention_until).strip() if retention_until else None

        # Determine observed state
        observed_state = "PRESENT"

        if "connector" in table_name or resource_id.startswith("data_flow_"):
            enabled = row.get("enabled")
            if enabled in (1, "1", True, "true"):
                observed_state = "ACTIVE"
            elif enabled in (0, "0", False, "false"):
                observed_state = "DISABLED"
            else:
                observed_state = "UNKNOWN"

        elif "backup" in table_name or resource_id.startswith("backup_"):
            allowed = row.get("restore_allowed")
            if allowed in (1, "1", True, "true"):
                observed_state = "ACTIVE"
            elif allowed in (0, "0", False, "false"):
                observed_state = "BLOCKED"
            else:
                observed_state = "UNKNOWN"

        elif "analytics" in table_name or resource_id.startswith("analytics_"):
            # Anonymized analytics records have null/empty PII
            if not email and not user_id and not phone and not email_hash:
                observed_state = "ANONYMIZED"
            else:
                observed_state = "PRESENT"

        elif "customer_profiles" in table_name or resource_id.startswith("account_"):
            status = str(row.get("account_status", "")).upper()
            if status == "TOMBSTONE" or (user_id and not email and not phone):
                observed_state = "REDACTED"
            else:
                observed_state = "PRESENT"

        row_ts = row.get("updated_at") or row.get("indexed_at")
        effective_snapshot_ts = str(row_ts).strip() if row_ts else snapshot_captured_at

        return EvidenceRecord(
            file_id=file_id,
            file_path=file_path,
            source_origin=origin,
            extractor_format="SQL",
            manifest_captured_at=manifest_captured_at,
            snapshot_captured_at=effective_snapshot_ts,
            database_role=database_role,
            system_id=system_id,
            resource_id=resource_id,
            observed_state=observed_state,
            user_id=user_id,
            email=email,
            phone=phone,
            email_hash=email_hash,
            retention_until=retention_until,
            raw_fields=row,
            details=f"SQL table {table_name} role {database_role}",
        )

    def _parse_json_record(
        self,
        file_id: str,
        file_path: str,
        origin: str,
        manifest_captured_at: str,
        snapshot_captured_at: Optional[str],
        database_role: Optional[str],
        table_name: str,
        outer_row: Dict[str, Any],
        inner_json: Dict[str, Any],
    ) -> EvidenceRecord:
        resource_id = str(
            inner_json.get("resource_id") or outer_row.get("resource_id") or ""
        ).strip()
        system_id = system_for_resource(resource_id, default=outer_row.get("origin_system", origin))

        doc = inner_json.get("document") if isinstance(inner_json.get("document"), dict) else {}

        user_id = (
            inner_json.get("user_id")
            or inner_json.get("customer_reference")
            or inner_json.get("subject_reference")
            or doc.get("user_id")
            or doc.get("customer_reference")
            or doc.get("subject_reference")
        )
        user_id = str(user_id).strip() if user_id else None

        email = (
            inner_json.get("email")
            or inner_json.get("customer_email")
            or inner_json.get("requester_email")
            or inner_json.get("owner_email")
            or doc.get("email")
            or doc.get("customer_email")
        )
        email = str(email).strip().lower() if email else None

        phone = inner_json.get("phone") or inner_json.get("requester_phone") or doc.get("phone")
        phone = str(phone).strip() if phone else None

        email_hash = inner_json.get("email_hash") or doc.get("email_hash")
        email_hash = str(email_hash).strip().lower() if email_hash else None

        retention_until = inner_json.get("retention_until")
        retention_until = str(retention_until).strip() if retention_until else None

        observed_state = "PRESENT"
        if resource_id.startswith("data_flow_"):
            en = inner_json.get("enabled")
            observed_state = "ACTIVE" if en in (True, 1, "true", "1") else "DISABLED"
        elif resource_id.startswith("backup_"):
            ra = inner_json.get("restore_allowed")
            observed_state = "ACTIVE" if ra in (True, 1, "true", "1") else "BLOCKED"
        elif resource_id.startswith("analytics_"):
            if not email and not user_id and not phone:
                observed_state = "ANONYMIZED"
        elif resource_id.startswith("account_"):
            st = str(inner_json.get("account_status", "")).upper()
            if st == "TOMBSTONE" or (user_id and not email and not phone):
                observed_state = "REDACTED"

        updated_at = outer_row.get("updated_at")
        effective_ts = str(updated_at).strip() if updated_at else snapshot_captured_at

        return EvidenceRecord(
            file_id=file_id,
            file_path=file_path,
            source_origin=origin,
            extractor_format="SQL",
            manifest_captured_at=manifest_captured_at,
            snapshot_captured_at=effective_ts,
            database_role=database_role,
            system_id=system_id,
            resource_id=resource_id,
            observed_state=observed_state,
            user_id=user_id,
            email=email,
            phone=phone,
            email_hash=email_hash,
            retention_until=retention_until,
            raw_fields={"outer": outer_row, "inner": inner_json},
            details=f"SQL table {table_name} embedded JSON record",
        )
