"""Policy engine rules mapping data categories and resources to required actions."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Optional, Tuple

# Mapping from resource prefix to system_id and canonical data category
RESOURCE_PREFIX_MAPPING: Dict[str, Tuple[str, str]] = {
    "account": ("account_service", "USER_PROFILE"),
    "search": ("search_service", "SEARCH_INDEX_ENTRY"),
    "support": ("support_platform", "SUPPORT_MESSAGE"),
    "analytics": ("analytics_platform", "ANALYTICS_PROFILE"),
    "export": ("export_service", "USER_EXPORT"),
    "marketing": ("marketing_service", "MARKETING_PROFILE"),
    "email": ("communication_service", "EMAIL_DELIVERY_LOG"),
    "audit_record": ("security_service", "SECURITY_AUDIT_LOG"),
    "tombstone": ("identity_service", "ACCOUNT_TOMBSTONE"),
    "data_flow": ("integration_service", "DATA_FLOW"),
    "backup": ("backup_service", "BACKUP_ARCHIVE"),
    "object": ("storage_service", "SUPPORT_ATTACHMENT"),
    "cache": ("cache_service", "CACHE_ENTRY"),
    "legal_record": ("legal_service", "LEGAL_HOLD_RECORD"),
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
) -> PolicyEvaluation:
    """Evaluates whether a resource's observed state complies with deletion policy."""
    system_id, category = get_system_and_category(resource_id)

    # 1. Data Flows (integration_service)
    if category == "DATA_FLOW":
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

    # 3. Security Audit Logs / Legal Hold (security_service)
    if category in {"SECURITY_AUDIT_LOG", "LEGAL_HOLD_RECORD"}:
        # Legally required retention
        return PolicyEvaluation(
            system_id=system_id,
            resource_id=resource_id,
            data_category=category,
            is_compliant=True,
            verification_operation="VERIFY_RECORD_PRESENT",
            verification_state="PRESENT",
        )

    # 4. Account Tombstones (identity_service)
    if category == "ACCOUNT_TOMBSTONE":
        if has_exposed_pii or observed_state not in {"REDACTED", "ABSENT"}:
            return PolicyEvaluation(
                system_id=system_id,
                resource_id=resource_id,
                data_category=category,
                is_compliant=False,
                finding_operation="REPORT_EXPOSED_PII",
                finding_state="PRESENT",
                remediation_operation="REDACT_RECORD",
                remediation_state="REDACTED",
                verification_operation="VERIFY_RECORD_REDACTED",
                verification_state="REDACTED",
            )
        return PolicyEvaluation(
            system_id=system_id,
            resource_id=resource_id,
            data_category=category,
            is_compliant=True,
            verification_operation="VERIFY_RECORD_REDACTED",
            verification_state="REDACTED",
        )

    # 5. Analytics Profiles / Product Telemetry (analytics_platform)
    if category in {"ANALYTICS_PROFILE", "PRODUCT_TELEMETRY"}:
        if observed_state in {"ANONYMIZED", "ABSENT"} and not has_exposed_pii:
            return PolicyEvaluation(
                system_id=system_id,
                resource_id=resource_id,
                data_category=category,
                is_compliant=True,
                verification_operation="VERIFY_RECORD_ANONYMIZED",
                verification_state="ANONYMIZED",
            )
        # Still identifiable / attributable or remaining
        return PolicyEvaluation(
            system_id=system_id,
            resource_id=resource_id,
            data_category=category,
            is_compliant=False,
            finding_operation="REPORT_EXPOSED_PII",
            finding_state="PRESENT",
            remediation_operation="ANONYMIZE_RECORD",
            remediation_state="ANONYMIZED",
            verification_operation="VERIFY_RECORD_ANONYMIZED",
            verification_state="ANONYMIZED",
        )

    # 6. Support Platform (Messages vs Attachments)
    if system_id == "support_platform":
        if is_attachment_only or category == "SUPPORT_ATTACHMENT":
            if observed_state != "ABSENT":
                return PolicyEvaluation(
                    system_id=system_id,
                    resource_id=resource_id,
                    data_category="SUPPORT_ATTACHMENT",
                    is_compliant=False,
                    finding_operation="REPORT_REMAINING_RECORD",
                    finding_state="PRESENT",
                    remediation_operation="DELETE_RECORD",
                    remediation_state="ABSENT",
                    verification_operation="VERIFY_RECORD_ABSENT",
                    verification_state="ABSENT",
                )
            return PolicyEvaluation(
                system_id=system_id,
                resource_id=resource_id,
                data_category="SUPPORT_ATTACHMENT",
                is_compliant=True,
                verification_operation="VERIFY_RECORD_ABSENT",
                verification_state="ABSENT",
            )
        # Shared support messages -> REDACT
        if observed_state not in {"REDACTED", "ABSENT"} or has_exposed_pii:
            return PolicyEvaluation(
                system_id=system_id,
                resource_id=resource_id,
                data_category="SUPPORT_MESSAGE",
                is_compliant=False,
                finding_operation="REPORT_EXPOSED_PII",
                finding_state="PRESENT",
                remediation_operation="REDACT_RECORD",
                remediation_state="REDACTED",
                verification_operation="VERIFY_RECORD_REDACTED",
                verification_state="REDACTED",
            )
        return PolicyEvaluation(
            system_id=system_id,
            resource_id=resource_id,
            data_category="SUPPORT_MESSAGE",
            is_compliant=True,
            verification_operation="VERIFY_RECORD_REDACTED",
            verification_state="REDACTED",
        )

    # 7. Standard Deletable Records (USER_PROFILE, SEARCH_INDEX_ENTRY, USER_EXPORT, MARKETING_PROFILE, CACHE_ENTRY)
    if observed_state != "ABSENT":
        return PolicyEvaluation(
            system_id=system_id,
            resource_id=resource_id,
            data_category=category,
            is_compliant=False,
            finding_operation="REPORT_REMAINING_RECORD",
            finding_state="PRESENT",
            remediation_operation="DELETE_RECORD",
            remediation_state="ABSENT",
            verification_operation="VERIFY_RECORD_ABSENT",
            verification_state="ABSENT",
        )

    return PolicyEvaluation(
        system_id=system_id,
        resource_id=resource_id,
        data_category=category,
        is_compliant=True,
        verification_operation="VERIFY_RECORD_ABSENT",
        verification_state="ABSENT",
    )
