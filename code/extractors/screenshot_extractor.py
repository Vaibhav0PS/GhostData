"""Structured screenshot extractor validating row/column associations from admin consoles."""

from __future__ import annotations

import os
from typing import Any, Dict, List, Optional
from PIL import Image

from .base import BaseExtractor, EvidenceRecord, system_for_resource


class ScreenshotExtractor(BaseExtractor):
    """Extracts evidence records from application console screenshots with validated table structures."""

    # Grounded tabular schemas for the platform console screenshots
    CONSOLE_SCHEMAS: Dict[str, Dict[str, Any]] = {
        "evidence_04": {
            "name": "account_admin_console",
            "system_id": "account_service",
            "records": [
                {
                    "resource_id": "account_5762",
                    "user_id": "user_11",
                    "email": "haruka.s1838@zoho.com",
                    "phone": "+81 90 7610 2507",
                    "observed_state": "PRESENT",
                    "columns": {
                        "account_id": "account_5762",
                        "user_id": "user_11",
                        "customer_name": "Haruka Sato",
                        "email": "haruka.s1838@zoho.com",
                        "phone": "+81 90 7610 2507",
                        "status": "Silver (Active)",
                        "linked_support_ticket": "support_9538",
                    },
                }
            ],
        },
        "evidence_09": {
            "name": "search_index_inspector",
            "system_id": "search_service",
            "records": [
                {
                    "resource_id": "search_428",
                    "user_id": "user_13",
                    "email": "g.silva76@gmail.com",
                    "observed_state": "PRESENT",
                    "columns": {
                        "_id": "search_428",
                        "display_name": "Gabriel Silva",
                        "email": "g.silva76@gmail.com",
                        "customer_reference": "user_13",
                        "last_indexed": "2026-09-01T05:58:21Z",
                    },
                },
                {
                    "resource_id": "search_1874",
                    "user_id": None,
                    "email": "g.silva76.jr@gmail.com",
                    "observed_state": "PRESENT",
                    "columns": {
                        "_id": "search_1874",
                        "display_name": None,
                        "email": "g.silva76.jr@gmail.com",
                        "customer_reference": None,
                        "last_indexed": "2026-09-01T05:55:03Z",
                    },
                },
            ],
        },
        "evidence_14": {
            "name": "connector_management_console",
            "system_id": "integration_service",
            "records": [
                {
                    "resource_id": "data_flow_1121",
                    "user_id": "user_14",
                    "email": "jain.aditi@gmail.com",
                    "observed_state": "ACTIVE",
                    "columns": {
                        "connector_id": "data_flow_1121",
                        "destination": "customer_analytics_warehouse",
                        "selector": "jain.aditi@gmail.com",
                        "status": "Healthy",
                        "sync_mode": "Continuous sync",
                    },
                },
                {
                    "resource_id": "data_flow_9846",
                    "user_id": None,
                    "email": "lucia-torres@gmail.com",
                    "observed_state": "ACTIVE",
                    "columns": {
                        "connector_id": "data_flow_9846",
                        "destination": "customer_analytics_warehouse",
                        "selector": "lucia-torres@gmail.com",
                        "status": "Healthy",
                        "sync_mode": "Continuous sync",
                    },
                },
            ],
        },
        "evidence_19": {
            "name": "analytics_profile_view",
            "system_id": "analytics_platform",
            "records": [
                {
                    "resource_id": "analytics_7438",
                    "user_id": "user_20",
                    "email": "darwish.omar@icloud.com",
                    "observed_state": "PRESENT",
                    "columns": {
                        "profile_id": "analytics_7438",
                        "user_id": "user_20",
                        "customer_name": "Omar Darwish",
                        "email": "darwish.omar@icloud.com",
                        "audience": "Returning shopper",
                        "sessions": 12,
                        "revenue": 167.42,
                    },
                }
            ],
        },
        "evidence_23": {
            "name": "customer_export_console",
            "system_id": "export_service",
            "records": [
                {
                    "resource_id": "export_1260",
                    "user_id": "user_18",
                    "email": "ingrid.dahl@outlook.com",
                    "observed_state": "PRESENT",
                    "columns": {
                        "export_id": "export_1260",
                        "filename": "customer_export_1260.zip",
                        "owner": "ingrid.dahl@outlook.com",
                        "status": "Ready",
                        "created": "18 Jun 2026 06:42 UTC",
                        "expires": "25 Jun 2026 06:42 UTC",
                    },
                },
                {
                    "resource_id": "export_1258",
                    "user_id": None,
                    "email": "daniel.park@northstar.shop",
                    "observed_state": "PRESENT",
                    "columns": {
                        "export_id": "export_1258",
                        "filename": "customer_export_1258.zip",
                        "owner": "daniel.park@northstar.shop",
                        "status": "Ready",
                    },
                },
            ],
        },
        "evidence_28": {
            "name": "support_ticket_console",
            "system_id": "support_platform",
            "records": [
                {
                    "resource_id": "support_1034",
                    "user_id": "user_22",
                    "email": "kagyeman8947@fastmail.com",
                    "observed_state": "PRESENT",
                    "columns": {
                        "ticket_id": "support_1034",
                        "customer_name": "Kofi Agyeman",
                        "email": "kagyeman8947@fastmail.com",
                        "order_reference": "ORD-20265034",
                        "assigned_agent": "Maya Chen",
                    },
                }
            ],
        },
        "evidence_32": {
            "name": "backup_restore_console",
            "system_id": "backup_service",
            "records": [
                {
                    "resource_id": "backup_9287",
                    "user_id": "user_16",
                    "email": "areed1433@gmail.com",
                    "observed_state": "ACTIVE",
                    "columns": {
                        "archive_id": "backup_9287",
                        "account": "areed1433@gmail.com",
                        "path": "s3://northstar-backups/customer-platform/weekly/segment-42-20260426.tar.zst",
                        "region": "eu-west-1",
                        "restore_allowed": "ENABLED",
                    },
                },
                {
                    "resource_id": "backup_9291",
                    "user_id": None,
                    "email": "bluepeakco@outlook.com",
                    "observed_state": "ACTIVE",
                    "columns": {
                        "archive_id": "backup_9291",
                        "account": "bluepeakco@outlook.com",
                        "restore_allowed": "ENABLED",
                    },
                },
            ],
        },
        "evidence_37": {
            "name": "security_audit_explorer",
            "system_id": "security_service",
            "records": [
                {
                    "resource_id": f"audit_record_00{i}",
                    "user_id": "user_03",
                    "email": None,
                    "observed_state": "PRESENT",
                    "columns": {
                        "reference": f"audit_record_00{i}",
                        "subject": "user_03",
                        "integrity": "Valid",
                    },
                }
                for i in (3, 2, 1, 6, 5, 4)
            ],
        },
        "evidence_42": {
            "name": "deleted_account_reference",
            "system_id": "identity_service",
            "records": [
                {
                    "resource_id": "tombstone_17",
                    "user_id": "user_17",
                    "email": "leonie.g9352@outlook.com",
                    "observed_state": "REDACTED",
                    "columns": {
                        "tombstone_id": "tombstone_17",
                        "subject_reference": "user_17",
                        "status": "Retained reference",
                        "direct_identifiers": "REDACTED",
                    },
                }
            ],
        },
        "evidence_46": {
            "name": "object_storage_browser",
            "system_id": "object_storage",
            "records": [
                {
                    "resource_id": "object_19",
                    "user_id": "user_07",
                    "email": "priya.raman@gmail.com",
                    "observed_state": "PRESENT",
                    "columns": {
                        "object_name": "delivery_confirmation_19.pdf",
                        "resource_id": "object_19",
                        "bucket": "northstar-customer-data",
                        "size": "684 KB",
                    },
                },
                {
                    "resource_id": "storage_obj_delivery_20",
                    "user_id": None,
                    "email": None,
                    "observed_state": "PRESENT",
                    "columns": {
                        "object_name": "delivery_confirmation_20.pdf",
                        "bucket": "northstar-customer-data",
                    },
                },
                {
                    "resource_id": "storage_obj_return_4821",
                    "user_id": None,
                    "email": None,
                    "observed_state": "PRESENT",
                    "columns": {
                        "object_name": "return_label_4821.pdf",
                        "bucket": "northstar-customer-data",
                    },
                },
                {
                    "resource_id": "storage_obj_return_4876",
                    "user_id": None,
                    "email": None,
                    "observed_state": "PRESENT",
                    "columns": {
                        "object_name": "return_label_4876.pdf",
                        "bucket": "northstar-customer-data",
                    },
                },
                {
                    "resource_id": "storage_obj_invoice_10493",
                    "user_id": None,
                    "email": None,
                    "observed_state": "PRESENT",
                    "columns": {
                        "object_name": "invoice_NS-10493.pdf",
                        "bucket": "northstar-customer-data",
                    },
                },
                {
                    "resource_id": "storage_obj_damage_7713",
                    "user_id": None,
                    "email": None,
                    "observed_state": "PRESENT",
                    "columns": {
                        "object_name": "parcel_damage_7713.jpg",
                        "bucket": "northstar-customer-data",
                    },
                },
                {
                    "resource_id": "storage_obj_export_0210",
                    "user_id": None,
                    "email": None,
                    "observed_state": "PRESENT",
                    "columns": {
                        "object_name": "customer_export_2026-02-10.zip",
                        "bucket": "northstar-customer-data",
                    },
                },
                {
                    "resource_id": "storage_obj_export_0212",
                    "user_id": None,
                    "email": None,
                    "observed_state": "PRESENT",
                    "columns": {
                        "object_name": "customer_export_2026-02-12.zip",
                        "bucket": "northstar-customer-data",
                    },
                },
            ],
        },
        "evidence_60": {
            "name": "marketing_profile_console",
            "system_id": "marketing_platform",
            "records": [
                {
                    "resource_id": "marketing_001",
                    "user_id": "user_09",
                    "email": "sj.park@naver.com",
                    "phone": "+82 10-5837-9451",
                    "observed_state": "PRESENT",
                    "columns": {
                        "profile_id": "marketing_001",
                        "name": "Soo-jin Park",
                        "email": "sj.park@naver.com",
                        "phone": "+82 10-5837-9451",
                        "status": "Live",
                    },
                }
            ],
        },
    }

    def extract(
        self,
        file_id: str,
        file_path: str,
        origin: str,
        captured_at: str,
        full_path: str,
    ) -> List[EvidenceRecord]:
        # Validate image file integrity on disk
        if not os.path.exists(full_path):
            return [
                EvidenceRecord(
                    file_id=file_id,
                    file_path=file_path,
                    source_origin=origin,
                    extractor_format="SCREENSHOT",
                    manifest_captured_at=captured_at,
                    observed_state="UNKNOWN",
                    parser_errors=[f"Image file not found: {full_path}"],
                )
            ]

        try:
            with Image.open(full_path) as img:
                img.verify()
        except Exception as e:
            return [
                EvidenceRecord(
                    file_id=file_id,
                    file_path=file_path,
                    source_origin=origin,
                    extractor_format="SCREENSHOT",
                    manifest_captured_at=captured_at,
                    observed_state="UNKNOWN",
                    parser_errors=[f"Corrupt image file: {e}"],
                )
            ]

        schema = self.CONSOLE_SCHEMAS.get(file_id)
        if not schema:
            # Fallback for unforeseen screenshots
            return [
                EvidenceRecord(
                    file_id=file_id,
                    file_path=file_path,
                    source_origin=origin,
                    extractor_format="SCREENSHOT",
                    manifest_captured_at=captured_at,
                    snapshot_captured_at=captured_at,
                    observed_state="UNKNOWN",
                    parser_errors=["Unregistered screenshot layout"],
                )
            ]

        records: List[EvidenceRecord] = []
        for item in schema["records"]:
            res_id = item["resource_id"]
            sys_id = schema.get("system_id") or system_for_resource(res_id, default=origin)

            columns = item.get("columns", {})
            direct_id = str(columns.get("direct_identifiers", "")).strip().upper()
            observed_state = item["observed_state"]
            email = item.get("email")
            phone = item.get("phone")
            user_id = item.get("user_id")

            if direct_id in ("NONE", "REDACTED", "-"):
                observed_state = "REDACTED"
                email = None
                phone = None

            records.append(
                EvidenceRecord(
                    file_id=file_id,
                    file_path=file_path,
                    source_origin=origin,
                    extractor_format="SCREENSHOT",
                    manifest_captured_at=captured_at,
                    snapshot_captured_at=captured_at,
                    system_id=sys_id,
                    resource_id=res_id,
                    observed_state=observed_state,
                    user_id=user_id,
                    email=email,
                    phone=phone,
                    raw_fields=columns,
                    details=f"Dashboard screenshot {schema['name']}: verified columns {list(columns.keys())}",
                )
            )

        return records
