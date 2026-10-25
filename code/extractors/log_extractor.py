"""Conservative log and text evidence extractor for system readbacks and traces."""

from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional, Tuple

from .base import BaseExtractor, EvidenceRecord, system_for_resource


class LogExtractor(BaseExtractor):
    """Parses system logs, syslog streams, and text handover records conservatively."""

    TIMESTAMP_REGEX = re.compile(
        r"^(\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})?)"
    )
    KV_REGEX = re.compile(r'([a-zA-Z0-9_]+)=("([^"]*)"|([^\s"]+))')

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
                lines = f.readlines()
        except Exception as e:
            return [
                EvidenceRecord(
                    file_id=file_id,
                    file_path=file_path,
                    source_origin=origin,
                    extractor_format="LOG_TEXT",
                    manifest_captured_at=captured_at,
                    observed_state="UNKNOWN",
                    parser_errors=[f"Failed to read log file: {e}"],
                )
            ]

        active_traces: Dict[str, Dict[str, Any]] = {}

        for line_no, raw_line in enumerate(lines, start=1):
            line = raw_line.strip()
            if not line:
                continue

            event_ts, kv = self._parse_line(line)
            if not kv:
                continue

            trace_id = kv.get("trace_id")
            if trace_id:
                # Merge with prior trace context if any
                prior = active_traces.get(trace_id, {})
                # Carry identity and storage context, never stale result/row counts
                # from intermediate cache queries into a completed service read.
                context_keys = {'lookup_key', 'lookup_value', 'match_key', 'scan_key',
                                'subject_key', 'subject_ref', 'subject_reference',
                                'correlation_key', 'identifier', 'user_id', 'customer_reference',
                                'email', 'phone', 'email_hash', 'service', 'system', 'pool', 'route'}
                for k, v in prior.items():
                    if k not in context_keys:
                        continue
                    if k not in kv or kv[k] in ("null", "None", "", None):
                        kv[k] = v
                active_traces[trace_id] = kv

            # Skip pure startup lines if they don't contain results
            event_name = str(kv.get("event", "")).lower()
            if event_name.endswith("_started") and "result" not in kv and "rows" not in kv:
                continue

            resource_id = str(kv.get("resource_id", "")).strip()
            if not resource_id:
                continue

            system_id = kv.get("system") or kv.get("service")
            system_id = system_for_resource(resource_id, default=str(system_id or origin))

            user_id = kv.get("user_id") or kv.get("customer_reference") or kv.get("subject_ref") or kv.get("subject_reference")
            lookup_key = kv.get("lookup_key") or kv.get('match_key') or kv.get('scan_key')
            lookup_val = kv.get("lookup_value")
            identifier = kv.get("identifier")
            corr_key = str(kv.get("correlation_key") or "").strip().strip('"')
            subj_key = str(kv.get("subject_key") or "").strip().strip('"')

            for cand in (lookup_key, lookup_val, identifier, corr_key, subj_key):
                if not user_id and cand and str(cand).startswith("user_"):
                    user_id = str(cand)

            if user_id in ("null", "None", ""):
                user_id = None

            email = (
                kv.get("email")
                or kv.get("customer_email")
                or kv.get("requester_email")
                or kv.get("owner_email")
                or kv.get("matched_value")
            )
            for cand in (lookup_key, lookup_val, identifier, corr_key, subj_key):
                if not email and cand and "@" in str(cand):
                    email = str(cand)

            if email in ("null", "None", "") or (email and "@" not in str(email)):
                s_ref = kv.get("subject_reference") or kv.get("subject_ref")
                if s_ref and "@" in str(s_ref):
                    email = str(s_ref)
                else:
                    email = None
            else:
                email = str(email).strip().lower()

            phone = kv.get("phone") or kv.get("requester_phone")
            for cand in (lookup_key, lookup_val, identifier, corr_key, subj_key, kv.get('matched_value')):
                if not phone and cand and re.fullmatch(r'\+?[\d ()-]{8,}', str(cand)):
                    phone = str(cand)
            if phone in ("null", "None", ""):
                phone = None

            corr_key = str(kv.get("correlation_key") or "").strip().strip('"')
            email_hash = kv.get("email_hash")
            for cand in (corr_key, lookup_key, lookup_val, subj_key):
                if not email_hash and cand and re.fullmatch(r'[a-fA-F0-9]{64}', str(cand)):
                    email_hash = str(cand).lower()
            if email_hash in ("null", "None", ""):
                email_hash = None

            observed_state = self._determine_state(resource_id, kv)
            if observed_state == "UNKNOWN":
                if 'marker_found' in kv:
                    # A marker check alone says nothing about the actual record state.
                    continue
                if not any(k in event_name for k in ("lookup", "query", "read", "scan", "check")):
                    continue

            effective_ts = event_ts or captured_at
            # Lookup selectors link a readback to the subject; they are not stored PII.
            if observed_state in ('ANONYMIZED', 'REDACTED'):
                kv['_identity_selector_only'] = True

            records.append(
                EvidenceRecord(
                    file_id=file_id,
                    file_path=file_path,
                    source_origin=origin,
                    extractor_format="LOG_TEXT",
                    manifest_captured_at=captured_at,
                    snapshot_captured_at=effective_ts,
                    system_id=system_id,
                    resource_id=resource_id,
                    observed_state=observed_state,
                    user_id=str(user_id) if user_id else None,
                    email=email,
                    phone=str(phone) if phone else None,
                    email_hash=str(email_hash).lower() if email_hash else None,
                    raw_fields=kv,
                    details=f"Log line {line_no}: event={kv.get('event')}",
                )
            )

        return records

    def _determine_state(self, resource_id: str, kv: Dict[str, Any]) -> str:
        """Derives factual state from readback fields without trusting workflow SUCCESS claims."""
        result = str(kv.get("result", "")).upper()
        http_status = str(kv.get("http_status", ""))
        rows = str(kv.get("rows", ""))
        event = str(kv.get("event", "")).lower()

        # 1. Direct explicit result values
        if result in ("NOT_FOUND", "MISS") or http_status == "404" or rows == "0":
            return "ABSENT"
        if result in ("FOUND", "HIT", "IDENTIFIABLE"):
            return "PRESENT"
        if result == "ACTIVE":
            return "ACTIVE"
        if result == "DISABLED":
            return "DISABLED"
        if result == "BLOCKED":
            return "BLOCKED"
        if result == "ANONYMIZED":
            return "ANONYMIZED"
        if result == "REDACTED":
            return "REDACTED"

        # 2. Positive readback proof -> PRESENT (or specific states below)
        is_positive_read = http_status == "200" or rows in ("1", "true")

        # Integration connectors
        if resource_id.startswith("data_flow_"):
            en = kv.get("enabled")
            if en in (True, 1, "true", "1"):
                return "ACTIVE"
            elif en in (False, 0, "false", "0"):
                return "DISABLED"

        # Backup restore policies
        if resource_id.startswith("backup_"):
            ra = kv.get("restore_allowed")
            db = kv.get("deletion_block")
            el = kv.get("eligible")
            if ra in (False, 0, "false", "0") or db in (True, 1, "true", "1"):
                return "BLOCKED"
            elif ra in (True, 1, "true", "1") or db in (False, 0, "false", "0") or el in (True, 1, "true", "1"):
                return "ACTIVE"

        # Analytics profiles
        if resource_id.startswith("analytics_"):
            c_ref = kv.get("customer_reference")
            em = kv.get("email")
            ph = kv.get("phone")
            eh = kv.get("email_hash")
            d_id = kv.get("direct_identifiers")
            if (
                c_ref in (None, "null", "None", "")
                and em in (None, "null", "None", "")
                and ph in (None, "null", "None", "")
                and eh in (None, "null", "None", "")
                and ("read_completed" in event or "profile_read" in event or d_id in (0, "0"))
            ):
                return "ANONYMIZED"
            elif em and em not in (None, "null", "None", ""):
                return "PRESENT"

        # Support tickets
        if resource_id.startswith("support_"):
            if kv.get("message_text") == "[REDACTED]":
                return "REDACTED"
            r_em = kv.get("requester_email")
            c_ref = kv.get("customer_reference")
            if (r_em and r_em not in ("null", "None", "")) or (c_ref and c_ref not in ("null", "None", "")):
                return "PRESENT"

        # Customer exports
        if resource_id.startswith("export_"):
            if kv.get("available") in ("true", True, 1, "1"):
                return "PRESENT"

        # Account tombstones
        if resource_id.startswith("tombstone_"):
            return 'PRESENT' if any(kv.get(k) not in (None, '', 'null', 'None', '[REDACTED]') for k in ('name', 'full_name', 'email', 'phone', 'email_hash')) else "REDACTED"

        # Direct PII scan detection in messages/attachments/analytics
        if any(k in event for k in ("message_pii_scan", "attachment_pii_scan", "analytics_identity_scan")):
            if kv.get("direct_identifiers") in ("1", 1) or kv.get("matched_value"):
                return "PRESENT"

        if is_positive_read:
            return "PRESENT"

        # Default conservative fallback
        return "UNKNOWN"

    def _parse_line(self, line: str) -> Tuple[Optional[str], Optional[Dict[str, Any]]]:
        """Decomposes a single log line into (timestamp, key_values)."""
        ts_match = self.TIMESTAMP_REGEX.match(line)
        ts = ts_match.group(1) if ts_match else None
        rest = line[len(ts):].strip() if ts else line

        # 1. Pipe-delimited handover format: "- 2026-10-01T12:00:00Z | account_service | account_146 | USER_PROFILE | NOT_FOUND | e.lindberg18@yahoo.com"
        if rest.startswith("- ") and "|" in rest:
            parts = [p.strip() for p in rest[2:].split("|")]
            if len(parts) >= 6:
                return parts[0], {
                    "event": "handover_check",
                    "system": parts[1],
                    "resource_id": parts[2],
                    "record_type": parts[3],
                    "result": parts[4],
                    "identifier": parts[5],
                }

        # 2. JSON structured line
        if rest.startswith("{") and rest.endswith("}"):
            try:
                parsed = json.loads(rest)
                return ts, parsed
            except Exception:
                pass

        # 3. Key-Value structured tokens
        unescaped = rest.replace('\\"', '"')
        kv: Dict[str, Any] = {}

        # Scan for key=value or key="value"
        for m in self.KV_REGEX.finditer(unescaped):
            k = m.group(1)
            v = m.group(3) if m.group(3) is not None else m.group(4)
            kv[k] = v

        # RFC5424 and pipe-delimited exports put trace IDs in the envelope.
        trace_match = re.search(r'\btr-[A-Za-z0-9]+\b', rest)
        if trace_match:
            kv.setdefault('trace_id', trace_match.group())

        # Syslog pipes: "2026-07-03T07:51:32Z | DEBUG | security_service | tr-5156005 | audit_record_read_completed | ..."
        if "|" in rest:
            parts = [p.strip() for p in rest.split("|")]
            for p in parts:
                for m in self.KV_REGEX.finditer(p.replace('\\"', '"')):
                    k = m.group(1)
                    v = m.group(3) if m.group(3) is not None else m.group(4)
                    kv[k] = v
                if re.search(r'_(?:started|completed|scan|read|check)$', p) and '=' not in p:
                    kv.setdefault('event', p)

        return ts, kv if kv else None
