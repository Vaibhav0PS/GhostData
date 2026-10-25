"""Policy engine rules mapping data categories and resources to required actions."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Optional, Tuple, List
from pathlib import Path
import csv
from timeline import parse_utc_iso

# Mapping from resource prefix to system_id and canonical data category
RESOURCE_PREFIX_MAPPING: Dict[str, Tuple[str, str]] = {
    "account": ("account_service", "USER_PROFILE"),
    "search": ("search_service", "SEARCH_INDEX_ENTRY"),
    "support": ("support_platform", "SUPPORT_MESSAGE"),
    "analytics": ("analytics_platform", "ANALYTICS_PROFILE"),
    "export": ("export_service", "USER_EXPORT"),
    "marketing": ("marketing_platform", "MARKETING_PROFILE"),
    "email": ("communication_service", "EMAIL_DELIVERY_LOG"),
    "audit_record": ("security_service", "SECURITY_AUDIT_LOG"),
    "tombstone": ("identity_service", "ACCOUNT_TOMBSTONE"),
    "data_flow": ("integration_service", "DATA_FLOW"),
    "backup": ("backup_service", "BACKUP_ARCHIVE"),
    "object": ("storage_service", "SUPPORT_ATTACHMENT"),
    "cache": ("cache_service", "CACHE_ENTRY"),
    "legal_record": ("legal_service", "LEGAL_HOLD_RECORD"),
    "legal_hold": ("legal_service", "LEGAL_HOLD_RECORD"),
    "secondary": ("identity_service", "SECONDARY_IDENTIFIER"),
    "telemetry": ("analytics_platform", "PRODUCT_TELEMETRY"),
}


def get_resource_prefix(resource_id: str) -> str:
    """Extracts prefix before first underscore or digit."""
    parts = resource_id.split("_")
    if len(parts) >= 2 and parts[0] == "audit" and parts[1] == "record":
        return "audit_record"
    if len(parts) >= 2 and parts[0] == "data" and parts[1] == "flow":
        return "data_flow"
    if len(parts) >= 2 and parts[0] == "legal" and parts[1] == "record":
        return "legal_record"
    if len(parts) >= 2 and parts[0] == 'legal' and parts[1] == 'hold':
        return 'legal_hold'
    return parts[0]


def get_system_and_category(resource_id: str) -> Tuple[str, str]:
    """Returns (system_id, data_category) for a resource ID."""
    prefix = get_resource_prefix(resource_id)
    return RESOURCE_PREFIX_MAPPING.get(prefix, ("unknown_service", "UNKNOWN"))


@dataclass(frozen=True)
class PolicyEvaluation:
    """Result of evaluating a resource against deletion policy."""
    system_id: str
    resource_id: str
    data_category: str
    is_compliant: bool
    finding_operation: Optional[str] = None
    finding_state: Optional[str] = None
    remediation_operation: Optional[str] = None
    remediation_state: Optional[str] = None
    verification_operation: Optional[str] = None
    verification_state: Optional[str] = None


def evaluate_resource_policy(
    resource_id: str,
    observed_state: str,
    has_exposed_pii: bool = False,
    is_retained_by_policy: bool = False,
    is_attachment_only: bool = False,
    rules: Optional[List[Dict[str, str]]] = None,
    data_category: Optional[str] = None,
    system_id_override: Optional[str] = None,
    retention_until: Optional[str] = None,
    audit_at: Optional[str] = None,
    legal_hold_active: Optional[bool] = None,
) -> PolicyEvaluation:
    """Evaluates whether a resource's observed state complies with deletion policy."""
    system_id, category = get_system_and_category(resource_id)
    category = data_category or category
    system_id = system_id_override or system_id
    if is_attachment_only:
        category = 'SUPPORT_ATTACHMENT'
    if rules is None:
        path = Path(__file__).resolve().parent.parent / 'dataset/deletion_rules.csv'
        with path.open(encoding='utf-8') as f:
            rules = list(csv.DictReader(f))
    actions = {r['data_category']: r['required_action'] for r in rules}
    action = actions.get(category)
    if observed_state == 'UNKNOWN':
        raise ValueError(f'Unresolved state for {resource_id}')
    if category not in ('DATA_FLOW', 'BACKUP_ARCHIVE') and action is None:
        raise ValueError(f'No applicable policy for category {category}')
    if category == 'SECURITY_AUDIT_LOG' and retention_until and audit_at:
        if parse_utc_iso(retention_until) < parse_utc_iso(audit_at):
            action = 'DELETE'
    if category == 'LEGAL_HOLD_RECORD' and legal_hold_active is False:
        action = 'DELETE'

    # Ordinary policy categories are evaluated from the supplied policy table.
    if category not in ('DATA_FLOW', 'BACKUP_ARCHIVE'):
        if action == 'RETAIN':
            if observed_state == 'ABSENT':
                raise ValueError(f'Required retained record is absent: {resource_id}')
            return PolicyEvaluation(system_id, resource_id, category, True,
                                    verification_operation='VERIFY_RECORD_PRESENT', verification_state='PRESENT')
        if action == 'DELETE':
            compliant = observed_state == 'ABSENT'
            return PolicyEvaluation(system_id, resource_id, category, compliant,
                finding_operation=None if compliant else 'REPORT_REMAINING_RECORD',
                finding_state=None if compliant else 'PRESENT',
                remediation_operation=None if compliant else 'DELETE_RECORD',
                remediation_state=None if compliant else 'ABSENT',
                verification_operation='VERIFY_RECORD_ABSENT', verification_state='ABSENT')
        if action in ('REDACT', 'ANONYMIZE'):
            if observed_state == 'ABSENT':
                raise ValueError(f'Record required for {action} is absent: {resource_id}')
            required = 'REDACTED' if action == 'REDACT' else 'ANONYMIZED'
            compliant = observed_state == required and not has_exposed_pii
            return PolicyEvaluation(system_id, resource_id, category, compliant,
                finding_operation=None if compliant else 'REPORT_EXPOSED_PII',
                finding_state=None if compliant else 'PRESENT',
                remediation_operation=None if compliant else action + '_RECORD',
                remediation_state=None if compliant else required,
                verification_operation='VERIFY_RECORD_' + required, verification_state=required)

    # 1. Data Flows (integration_service)
    if category == "DATA_FLOW":
        if observed_state not in ('ACTIVE', 'DISABLED'):
            raise ValueError(f'Connector enabled state is unresolved: {resource_id}')
        if observed_state == "ACTIVE":
            return PolicyEvaluation(
                system_id=system_id,
                resource_id=resource_id,
                data_category=category,
                is_compliant=False,
                finding_operation="REPORT_ACTIVE_DATA_FLOW",
                finding_state="ACTIVE",
                remediation_operation="DISABLE_DATA_FLOW",
                remediation_state="DISABLED",
                verification_operation="VERIFY_DATA_FLOW_DISABLED",
                verification_state="DISABLED",
            )
        return PolicyEvaluation(
            system_id=system_id,
            resource_id=resource_id,
            data_category=category,
            is_compliant=True,
            verification_operation="VERIFY_DATA_FLOW_DISABLED",
            verification_state="DISABLED",
        )

    # 2. Backup Restore Risks (backup_service)
    if category == "BACKUP_ARCHIVE":
        if observed_state not in ('ACTIVE', 'PRESENT', 'BLOCKED'):
            raise ValueError(f'Restore permission is unresolved: {resource_id}')
        if observed_state in {"ACTIVE", "PRESENT"}:
            return PolicyEvaluation(
                system_id=system_id,
                resource_id=resource_id,
                data_category=category,
                is_compliant=False,
                finding_operation="REPORT_RESTORE_RISK",
                finding_state="ACTIVE",
                remediation_operation="BLOCK_RESTORE",
                remediation_state="BLOCKED",
                verification_operation="VERIFY_RESTORE_BLOCKED",
                verification_state="BLOCKED",
            )
        return PolicyEvaluation(
            system_id=system_id,
            resource_id=resource_id,
            data_category=category,
            is_compliant=True,
            verification_operation="VERIFY_RESTORE_BLOCKED",
            verification_state="BLOCKED",
        )

    raise ValueError(f'Unsupported policy state for {resource_id}')
