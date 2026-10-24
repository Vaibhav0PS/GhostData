"""Temporal filtering and eligibility rules for the deletion-audit timeline."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Callable, Dict, Iterable, List, Optional, Union


class TimestampKind(str, Enum):
    """Categorizes the provenance of timestamps encountered in the system."""

    MANIFEST_CAPTURED_AT = "MANIFEST_CAPTURED_AT"
    SNAPSHOT_CAPTURED_AT = "SNAPSHOT_CAPTURED_AT"
    ACTIVITY_EVENT_TIME = "ACTIVITY_EVENT_TIME"
    IDENTITY_AUDIT_TIME = "IDENTITY_AUDIT_TIME"


def parse_utc_iso(ts_value: Union[str, datetime]) -> datetime:
    """Parses an ISO-8601 UTC timestamp into a timezone-aware datetime."""
    if isinstance(ts_value, datetime):
        if ts_value.tzinfo is None:
            return ts_value.replace(tzinfo=timezone.utc)
        return ts_value.astimezone(timezone.utc)

    raw = str(ts_value).strip()
    if not raw:
        raise ValueError("Cannot parse empty timestamp string.")

    # Handle standard trailing 'Z'
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"

    # Replace spaces with 'T' if format is YYYY-MM-DD HH:MM:SS
    if " " in raw and "T" not in raw:
        raw = raw.replace(" ", "T")

    dt = datetime.fromisoformat(raw)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def is_eligible(
    timestamp: Union[str, datetime],
    audit_at: Union[str, datetime],
) -> bool:
    """Returns True if timestamp <= audit_at in UTC. Inclusive comparison."""
    t_dt = parse_utc_iso(timestamp)
    cut_dt = parse_utc_iso(audit_at)
    return t_dt <= cut_dt


@dataclass(frozen=True)
class ProvenanceRecord:
    """Captures provenance and eligibility status of a temporal evidence candidate."""

    source_id: str
    kind: TimestampKind
    event_timestamp: datetime
    audit_at: datetime
    is_eligible: bool
    details: Optional[Dict[str, Any]] = None


def evaluate_evidence_file_eligibility(
    file_id: str,
    manifest_captured_at: Union[str, datetime],
    audit_at: Union[str, datetime],
    inner_snapshot_at: Optional[Union[str, datetime]] = None,
) -> bool:
    """Evaluates whether an evidence file can be cited or used to establish state.

    Rules:
    1. Manifest captured_at must be <= audit_at.
    2. If an inner snapshot timestamp is provided, it must also be <= audit_at.
    3. A file captured after audit_at cannot be cited or used, even if an inner
       snapshot records an earlier time (strict provenance contract §2B).
    """
    manifest_dt = parse_utc_iso(manifest_captured_at)
    audit_dt = parse_utc_iso(audit_at)

    if manifest_dt > audit_dt:
        return False

    if inner_snapshot_at is not None:
        inner_dt = parse_utc_iso(inner_snapshot_at)
        if inner_dt > audit_dt:
            return False

    return True


def filter_by_cutoff(
    records: Iterable[Dict[str, Any]],
    time_key: str,
    audit_at: Union[str, datetime],
) -> List[Dict[str, Any]]:
    """Filters records whose time_key <= audit_at."""
    audit_dt = parse_utc_iso(audit_at)
    eligible: List[Dict[str, Any]] = []

    for r in records:
        val = r.get(time_key)
        if val is None:
            continue
        try:
            r_dt = parse_utc_iso(val)
            if r_dt <= audit_dt:
                eligible.append(r)
        except Exception:
            continue

    return eligible
