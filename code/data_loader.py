"""Data loading and schema validation for the deletion-audit dataset."""

from __future__ import annotations

import csv
import os
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence


class DataValidationError(ValueError):
    """Raised when dataset CSV files fail schema, type, or integrity checks."""


REQUIRED_SCHEMAS: Dict[str, Sequence[str]] = {
    "deletion_requests": (
        "case_id",
        "email",
        "requested_at",
        "reported_status",
        "reported_at",
        "audit_at",
        "request_text",
    ),
    "sample_deletion_requests": (
        "case_id",
        "email",
        "requested_at",
        "reported_status",
        "reported_at",
        "audit_at",
        "request_text",
    ),
    "user_identities": (
        "user_id",
        "name",
        "email",
        "phone",
        "email_hash",
        "updated_at",
    ),
    "user_audit_log": (
        "audit_id",
        "user_id",
        "event_time",
        "field_name",
        "old_value",
        "new_value",
    ),
    "system_activity": (
        "activity_id",
        "event_time",
        "event_type",
        "source_system",
        "target_system",
        "resource_id",
        "reported_result",
        "details",
    ),
    "deletion_rules": (
        "rule_id",
        "data_category",
        "condition",
        "required_action",
    ),
    "evidence_files": (
        "file_id",
        "file_path",
        "origin",
        "captured_at",
    ),
    "sample_output": (
        "case_id",
        "deletion_status",
        "steps_json",
    ),
}

UNIQUE_KEYS: Dict[str, str] = {
    "deletion_requests": "case_id",
    "sample_deletion_requests": "case_id",
    "user_identities": "user_id",
    "user_audit_log": "audit_id",
    "system_activity": "activity_id",
    "deletion_rules": "rule_id",
    "evidence_files": "file_id",
    "sample_output": "case_id",
}


def load_csv_file(
    file_path: str,
    schema_name: str,
    required_columns: Optional[Sequence[str]] = None,
    unique_key: Optional[str] = None,
) -> List[Dict[str, str]]:
    """Loads a CSV file, preserving all values as raw strings, and validating schema."""
    if not os.path.exists(file_path):
        raise FileNotFoundError(f"Required dataset file not found: {file_path}")

    expected_cols = required_columns or REQUIRED_SCHEMAS.get(schema_name)
    key_col = unique_key or UNIQUE_KEYS.get(schema_name)

    records: List[Dict[str, str]] = []
    seen_keys = set()

    with open(file_path, mode="r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames is None:
            raise DataValidationError(f"File {file_path} is empty or missing headers.")

        if expected_cols:
            missing = set(expected_cols) - set(reader.fieldnames)
            if missing:
                raise DataValidationError(
                    f"File {file_path} is missing expected columns: {sorted(list(missing))}. "
                    f"Found columns: {reader.fieldnames}"
                )

        for row_idx, raw_row in enumerate(reader, start=2):
            # Preserve all fields as string, stripped of outer whitespace if string
            row: Dict[str, str] = {}
            for col in reader.fieldnames:
                val = raw_row.get(col)
                if val is None:
                    raise DataValidationError(
                        f"Row {row_idx} in {file_path} has missing column '{col}'."
                    )
                row[col] = str(val).strip()

            if key_col:
                key_val = row.get(key_col, "")
                if not key_val:
                    raise DataValidationError(
                        f"Row {row_idx} in {file_path} has empty unique key '{key_col}'."
                    )
                if key_val in seen_keys:
                    raise DataValidationError(
                        f"Duplicate key '{key_val}' for column '{key_col}' at row {row_idx} in {file_path}."
                    )
                seen_keys.add(key_val)

            records.append(row)

    if not records:
        raise DataValidationError(f"File {file_path} contains 0 data rows.")

    return records


@dataclass(frozen=True)
class DatasetContext:
    """Holds validated raw dataset collections for the audit pipeline."""

    deletion_requests: List[Dict[str, str]]
    user_identities: List[Dict[str, str]]
    user_audit_log: List[Dict[str, str]]
    system_activity: List[Dict[str, str]]
    deletion_rules: List[Dict[str, str]]
    evidence_files: List[Dict[str, str]]
    sample_requests: Optional[List[Dict[str, str]]] = None
    sample_output: Optional[List[Dict[str, str]]] = None

    @classmethod
    def load(
        cls,
        dataset_dir: str = "dataset",
        include_samples: bool = True,
    ) -> DatasetContext:
        """Loads and validates all standard dataset files."""
        def path_for(filename: str) -> str:
            return os.path.join(dataset_dir, filename)

        requests = load_csv_file(path_for("deletion_requests.csv"), "deletion_requests")
        identities = load_csv_file(path_for("user_identities.csv"), "user_identities")
        audit_log = load_csv_file(path_for("user_audit_log.csv"), "user_audit_log")
        activity = load_csv_file(path_for("system_activity.csv"), "system_activity")
        rules = load_csv_file(path_for("deletion_rules.csv"), "deletion_rules")
        evidence = load_csv_file(path_for("evidence_files.csv"), "evidence_files")

        samples_req = None
        samples_out = None
        if include_samples:
            s_req_path = path_for("sample_deletion_requests.csv")
            s_out_path = path_for("sample_output.csv")
            if os.path.exists(s_req_path):
                samples_req = load_csv_file(s_req_path, "sample_deletion_requests")
            if os.path.exists(s_out_path):
                samples_out = load_csv_file(s_out_path, "sample_output")

        return cls(
            deletion_requests=requests,
            user_identities=identities,
            user_audit_log=audit_log,
            system_activity=activity,
            deletion_rules=rules,
            evidence_files=evidence,
            sample_requests=samples_req,
            sample_output=samples_out,
        )
