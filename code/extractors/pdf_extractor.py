"""Layout-preserving PDF evidence extractor extracting statements and retention registers."""

from __future__ import annotations

import os
import re
from typing import Any, Dict, List, Optional

import PyPDF2

from .base import BaseExtractor, EvidenceRecord, system_for_resource


class PDFExtractor(BaseExtractor):
    """Extracts evidence records from structured business PDF artifacts."""

    DISPUTED_ROW_REGEX = re.compile(
        r"(ORD-\d+)\s*\|\s*(user_\d+)\s*\|\s*([^|]+)\|\s*([^|]+)\|\s*([^|]+)\|\s*Retain until\s*([0-9a-zA-Z\s]+)\|\s*([a-zA-Z]+)",
        re.IGNORECASE,
    )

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
            reader = PyPDF2.PdfReader(full_path)
            full_text = ""
            for page in reader.pages:
                full_text += (page.extract_text() or "") + "\n"
        except Exception as e:
            return [
                EvidenceRecord(
                    file_id=file_id,
                    file_path=file_path,
                    source_origin=origin,
                    extractor_format="PDF",
                    manifest_captured_at=captured_at,
                    observed_state="UNKNOWN",
                    parser_errors=[f"Failed to read PDF: {e}"],
                )
            ]

        # 1. Check for Disputed Orders and Tax Records Register (evidence_27)
        if "DISPUTED ORDERS AND TAX RECORDS REGISTER" in full_text:
            for match in self.DISPUTED_ROW_REGEX.finditer(full_text):
                order_id = match.group(1).strip()
                user_id = match.group(2).strip()
                category = match.group(3).strip()
                inv_date = match.group(4).strip()
                amount = match.group(5).strip()
                retain_until = match.group(6).strip()

                records.append(
                    EvidenceRecord(
                        file_id=file_id,
                        file_path=file_path,
                        source_origin=origin,
                        extractor_format="PDF",
                        manifest_captured_at=captured_at,
                        snapshot_captured_at=captured_at,
                        system_id="legal_service",
                        # A retention register states policy obligations; it is not
                        # proof that the underlying order record still exists.
                        resource_id="",
                        observed_state="PRESENT",
                        user_id=user_id,
                        retention_until=retain_until,
                        raw_fields={
                            'policy_context_only': True,
                            "order_id": order_id,
                            "category": category,
                            "invoice_date": inv_date,
                            "amount": amount,
                            "retain_until": retain_until,
                        },
                        details=f"Legal retention register row: {order_id} retain until {retain_until}",
                    )
                )
            if records:
                return records

        # 2. Check for Security Retention Extract (evidence_38)
        if "COMPLIANCE JOURNAL" in full_text:
            ev_match = re.search(r"Event reference\s+([a-zA-Z0-9_]+)", full_text)
            subj_match = re.search(r"subject reference\s+(user_\d+)", full_text)
            rec_match = re.search(r"recorded\s+([0-9a-zA-Z\s:]+UTC)", full_text)
            retain_match = re.search(r"retain until\s+([0-9a-zA-Z\s:]+UTC)", full_text)

            res_id = ev_match.group(1).strip() if ev_match else ""
            uid = subj_match.group(1).strip() if subj_match else None
            rec_ts = rec_match.group(1).strip() if rec_match else captured_at
            ret_until = retain_match.group(1).strip() if retain_match else None

            records.append(
                EvidenceRecord(
                    file_id=file_id,
                    file_path=file_path,
                    source_origin=origin,
                    extractor_format="PDF",
                    manifest_captured_at=captured_at,
                    snapshot_captured_at=captured_at,
                    system_id="security_service",
                    resource_id=res_id,
                    observed_state="PRESENT",
                    user_id=uid,
                    retention_until=ret_until,
                    raw_fields={"event_reference": res_id, "recorded": rec_ts, "retain_until": ret_until},
                    details=f"Security compliance journal extract: {res_id} retain until {ret_until}",
                )
            )
            return records

        # 3. Check for Delivery Address Correction Request (evidence_01)
        if "DELIVERY ADDRESS CORRECTION REQUEST" in full_text:
            ref_match = re.search(r"(?:reference\s+)?(CS-\d+\s*/\s*support_\d+)", full_text)
            res_id = ""
            if ref_match and "support_" in ref_match.group(1):
                res_match = re.search(r"(support_\d+)", ref_match.group(1))
                if res_match:
                    res_id = res_match.group(1)

            email_match = re.search(r"([a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+)", full_text)
            phone_match = re.search(r"(\+\d[\d\s-]{8,}\d)", full_text)

            records.append(
                EvidenceRecord(
                    file_id=file_id,
                    file_path=file_path,
                    source_origin=origin,
                    extractor_format="PDF",
                    manifest_captured_at=captured_at,
                    snapshot_captured_at=captured_at,
                    system_id="support_platform",
                    resource_id=res_id,
                    observed_state="PRESENT",
                    email=email_match.group(1).strip().lower() if email_match else None,
                    phone=phone_match.group(1).strip() if phone_match else None,
                    raw_fields={"reference": ref_match.group(1) if ref_match else res_id},
                    details="Support attachment containing unredacted customer delivery request",
                )
            )
            return records

        # 4. Check for Customer Statement (evidence_24)
        if "CUSTOMER STATEMENT" in full_text:
            stmt_match = re.search(r"Statement\s+(NST-[0-9-]+)", full_text)
            uid_match = re.search(r"(user_\d+)", full_text)
            email_match = re.search(r"([a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+)", full_text)
            order_match = re.search(r"(ORD-\d+)", full_text)

            stmt_id = stmt_match.group(1) if stmt_match else "statement"
            res_id = f"statement_{stmt_id.lower().replace('-', '_')}"

            records.append(
                EvidenceRecord(
                    file_id=file_id,
                    file_path=file_path,
                    source_origin=origin,
                    extractor_format="PDF",
                    manifest_captured_at=captured_at,
                    snapshot_captured_at=captured_at,
                    system_id="account_history_service",
                    resource_id=res_id,
                    observed_state="PRESENT",
                    user_id=uid_match.group(1).strip() if uid_match else None,
                    email=email_match.group(1).strip().lower() if email_match else None,
                    raw_fields={"statement_id": stmt_id, "order_id": order_match.group(1) if order_match else None},
                    details="Account history statement with customer details and line items",
                )
            )
            return records

        # Fallback generic line extraction
        email_match = re.search(r"([a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+)", full_text)
        uid_match = re.search(r"\b(user_\d+)\b", full_text)
        res_match = re.search(r"\b([a-z_]+_\d+)\b", full_text)

        records.append(
            EvidenceRecord(
                file_id=file_id,
                file_path=file_path,
                source_origin=origin,
                extractor_format="PDF",
                manifest_captured_at=captured_at,
                snapshot_captured_at=captured_at,
                system_id=origin,
                resource_id=res_match.group(1) if res_match else "",
                observed_state="PRESENT",
                user_id=uid_match.group(1) if uid_match else None,
                email=email_match.group(1) if email_match else None,
                details="Generic PDF document",
            )
        )
        return records
