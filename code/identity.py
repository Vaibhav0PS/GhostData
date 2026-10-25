"""Subject identity resolution and historical identifier tracking."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set, Tuple

from timeline import is_eligible, parse_utc_iso


def normalize_email(email: Optional[str]) -> str:
    """Normalizes an email address by stripping and lowercasing."""
    if not email:
        return ""
    return email.strip().lower()


def normalize_phone(phone: Optional[str]) -> str:
    """Normalizes phone string by stripping whitespace."""
    if not phone:
        return ""
    return phone.strip()


def normalize_hash(h: Optional[str]) -> str:
    """Normalizes an email hash by stripping and lowercasing."""
    if not h:
        return ""
    return h.strip().lower()


@dataclass
class SubjectIdentity:
    """Reconstructed identity graph for a single deletion audit case."""

    case_id: str
    request_email: str
    audit_at: str
    user_id: Optional[str] = None
    is_resolved: bool = False
    is_ambiguous: bool = False
    ambiguous_candidate_ids: List[str] = field(default_factory=list)

    # All known identifiers up to audit_at
    names: Set[str] = field(default_factory=set)
    emails: Set[str] = field(default_factory=set)
    phones: Set[str] = field(default_factory=set)
    email_hashes: Set[str] = field(default_factory=set)

    # Linked resource references
    linked_resource_ids: Set[str] = field(default_factory=set)
    audit_events: List[Dict[str, Any]] = field(default_factory=list)


class IdentityResolver:
    """Resolves identities from current snapshots and temporal audit logs."""

    def __init__(
        self,
        user_identities: List[Dict[str, str]],
        user_audit_log: List[Dict[str, str]],
        system_activity: Optional[List[Dict[str, str]]] = None,
    ) -> None:
        self.identities_by_user_id: Dict[str, Dict[str, str]] = {}
        self.current_user_by_email: Dict[str, Set[str]] = {}
        self.audit_log_entries = user_audit_log
        self.system_activity = system_activity or []

        # Index current identities
        for row in user_identities:
            uid = row["user_id"].strip()
            self.identities_by_user_id[uid] = row
            curr_email = normalize_email(row.get("email"))
            if curr_email:
                self.current_user_by_email.setdefault(curr_email, set()).add(uid)

    def resolve_case(
        self,
        case_id: str,
        request_email: str,
        audit_at: str,
    ) -> SubjectIdentity:
        """Resolves subject identity for a specific case_id as of audit_at."""
        norm_req_email = normalize_email(request_email)
        subject = SubjectIdentity(
            case_id=case_id,
            request_email=norm_req_email,
            audit_at=audit_at,
        )

        if not norm_req_email:
            return subject

        # Collect candidate user IDs matching this email at or before audit_at
        candidate_user_ids: Set[str] = set()

        # 1. Check current identity snapshot
        if norm_req_email in self.current_user_by_email:
            for uid in self.current_user_by_email[norm_req_email]:
                row = self.identities_by_user_id[uid]
                if row.get('updated_at') and is_eligible(row['updated_at'], audit_at):
                    candidate_user_ids.add(uid)

        # 2. Check historical identity changes at or before audit_at
        eligible_audit_rows: List[Dict[str, str]] = []
        for row in self.audit_log_entries:
            evt_time = row.get("event_time", "")
            if not is_eligible(evt_time, audit_at):
                continue

            uid = row.get("user_id", "").strip()
            field_name = row.get("field_name", "").strip()
            old_val = row.get("old_value", "").strip()
            new_val = row.get("new_value", "").strip()

            if field_name == "email":
                if normalize_email(old_val) == norm_req_email or normalize_email(new_val) == norm_req_email:
                    if uid:
                        candidate_user_ids.add(uid)

        # Ambiguity check
        if len(candidate_user_ids) > 1:
            subject.is_ambiguous = True
            subject.ambiguous_candidate_ids = sorted(list(candidate_user_ids))
            return subject

        if not candidate_user_ids:
            return subject

        target_uid = next(iter(candidate_user_ids))
        subject.user_id = target_uid
        subject.is_resolved = True

        # Populate current identity fields
        curr_row = self.identities_by_user_id.get(target_uid)
        if curr_row and curr_row.get('updated_at') and is_eligible(curr_row['updated_at'], audit_at):
            name = curr_row.get("name", "").strip()
            if name:
                subject.names.add(name)
            em = normalize_email(curr_row.get("email"))
            if em:
                subject.emails.add(em)
            ph = normalize_phone(curr_row.get("phone"))
            if ph:
                subject.phones.add(ph)
            eh = normalize_hash(curr_row.get("email_hash"))
            if eh:
                subject.email_hashes.add(eh)

        # Include request email in email set
        subject.emails.add(norm_req_email)

        # Reconstruct historical identifiers up to audit_at
        for row in self.audit_log_entries:
            if row.get("user_id", "").strip() != target_uid:
                continue
            evt_time = row.get("event_time", "")
            if not is_eligible(evt_time, audit_at):
                continue

            subject.audit_events.append(row)
            fname = row.get("field_name", "").strip()
            old_val = row.get("old_value", "").strip()
            new_val = row.get("new_value", "").strip()

            for val in (old_val, new_val):
                if not val:
                    continue
                if fname == "email":
                    subject.emails.add(normalize_email(val))
                elif fname == "phone":
                    subject.phones.add(normalize_phone(val))
                elif fname == "email_hash":
                    subject.email_hashes.add(normalize_hash(val))
                elif fname == "name":
                    subject.names.add(val)

        # Extract linked resource IDs from system_activity LINK_RESOURCE_IDENTITY rows
        for row in self.system_activity:
            if row.get("event_type") != "LINK_RESOURCE_IDENTITY":
                continue
            evt_time = row.get("event_time", "")
            if not is_eligible(evt_time, audit_at):
                continue

            details = row.get("details", "")
            res_id = row.get("resource_id", "").strip()
            # If details mentions target_uid or any known email
            identifiers = set(re.findall(r'\buser_[A-Za-z0-9]+\b|[\w.+-]+@[\w.-]+\.[A-Za-z]+', details))
            if target_uid in identifiers or any(em in identifiers for em in subject.emails if em):
                if res_id:
                    subject.linked_resource_ids.add(res_id)

        return subject
