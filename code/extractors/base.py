"""Base evidence record models and abstract extractor interface."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set

from timeline import evaluate_evidence_file_eligibility, parse_utc_iso


def system_for_resource(resource_id: str, default: str = "") -> str:
    """Derives canonical system_id from resource prefix if recognized."""
    res = resource_id.lower().strip()
    if res.startswith("account_"):
        return "account_service"
    if res.startswith("analytics_"):
        return "analytics_platform"
    if res.startswith("audit_record_"):
        return "security_service"
    if res.startswith("backup_"):
        return "backup_service"
    if res.startswith("data_flow_"):
        return "integration_service"
    if res.startswith("export_"):
        return "export_service"
    if res.startswith("search_"):
        return "search_service"
    if res.startswith("support_"):
        return "support_platform"
    if res.startswith("tombstone_"):
        return "identity_service"
    if res.startswith("marketing_"):
        return "marketing_platform"
    return default


ALLOWED_OBSERVED_STATES = {
    "PRESENT",
    "ABSENT",
    "REDACTED",
    "ANONYMIZED",
    "ACTIVE",
    "DISABLED",
    "BLOCKED",
    "UNKNOWN",
}


@dataclass
class EvidenceRecord:
    """Normalized atomic evidence observation extracted from any format."""

    file_id: str
    file_path: str
    source_origin: str
    extractor_format: str
    manifest_captured_at: str
    snapshot_captured_at: Optional[str] = None
    database_role: Optional[str] = None
    system_id: str = ""
    resource_id: str = ""
    observed_state: str = "UNKNOWN"
    user_id: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    email_hash: Optional[str] = None
    retention_until: Optional[str] = None
    raw_fields: Dict[str, Any] = field(default_factory=dict)
    details: str = ""
    parser_errors: List[str] = field(default_factory=list)
    manifest_dt: Any = None
    snapshot_dt: Any = None

    def __post_init__(self) -> None:
        if self.manifest_captured_at:
            try:
                self.manifest_dt = parse_utc_iso(self.manifest_captured_at)
            except Exception:
                self.manifest_dt = None
        if self.snapshot_captured_at:
            try:
                self.snapshot_dt = parse_utc_iso(self.snapshot_captured_at)
            except Exception:
                self.snapshot_dt = None

        if self.resource_id and not self.system_id:
            self.system_id = system_for_resource(self.resource_id, default=self.source_origin)
        if self.email:
            self.email = self.email.strip().lower()
        if self.email_hash:
            self.email_hash = self.email_hash.strip().lower()
        if self.phone:
            self.phone = self.phone.strip()
        if self.user_id:
            self.user_id = self.user_id.strip()

        if self.observed_state not in ALLOWED_OBSERVED_STATES:
            self.parser_errors.append(
                f"Unrecognized observed_state '{self.observed_state}', resetting to UNKNOWN"
            )
            self.observed_state = "UNKNOWN"

    def is_temporally_eligible(self, audit_at: str) -> bool:
        """Determines eligibility using strict timeline contracts."""
        return evaluate_evidence_file_eligibility(
            file_id=self.file_id,
            manifest_captured_at=self.manifest_captured_at,
            audit_at=audit_at,
            inner_snapshot_at=self.snapshot_captured_at,
        )

    def contains_direct_identifiers(self, include_subject: bool = False) -> bool:
        """Inspect actual retained fields, not lookup selectors on absent reads."""
        if self.observed_state == 'ABSENT':
            return False
        empty = (None, '', 'null', 'None', '[REDACTED]', 'REDACTED', 'redacted', '-')
        fields = {'name', 'full_name', 'display_name', 'customer_name', 'email',
                  'customer_email', 'requester_email', 'owner_email', 'phone',
                  'requester_phone', 'owner_phone', 'email_hash', 'address', 'postal_address'}
        if include_subject:
            fields |= {'user_id', 'customer_reference', 'subject_reference'}
        def scan(value):
            if isinstance(value, dict):
                return any((k in fields and v not in empty) or scan(v) for k, v in value.items())
            if isinstance(value, list):
                return any(scan(v) for v in value)
            return False
        direct = False if self.raw_fields.get('_identity_selector_only') else (
            self.email or self.phone or self.email_hash or (include_subject and self.user_id))
        return bool(direct or scan(self.raw_fields))

    def matches_subject(self, subject: Any) -> bool:
        """Checks whether this evidence record links to the subject identity."""
        if not subject.is_resolved and not subject.emails:
            return False

        # Match direct stable user_id
        if self.user_id and subject.user_id and self.user_id == subject.user_id:
            return True

        # Match known emails
        if self.email and self.email in subject.emails:
            return True

        # Match known phones
        if self.phone and self.phone in subject.phones:
            return True

        # Match email hashes
        if self.email_hash and self.email_hash in subject.email_hashes:
            return True

        # Match linked resource IDs
        if self.resource_id and self.resource_id in subject.linked_resource_ids:
            return True

        return False


class BaseExtractor(ABC):
    """Abstract interface for format-specific evidence extractors."""

    @abstractmethod
    def extract(
        self,
        file_id: str,
        file_path: str,
        origin: str,
        captured_at: str,
        full_path: str,
    ) -> List[EvidenceRecord]:
        """Extracts normalized evidence records from a single file."""
        raise NotImplementedError
