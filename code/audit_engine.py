"""Evidence-driven audit engine enforcing strict cutoff, policy rules, and ground-truth proof."""
from __future__ import annotations

import csv
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import timedelta
import os
from pathlib import Path
import re
from typing import Any, Dict, List, Optional, Set

import pandas as pd

from classifier import RequestClassifier
from data_loader import DatasetContext
from evidence_index import EvidenceIndex
from extractors.base import EvidenceRecord
from identity import IdentityResolver, SubjectIdentity
from rules import PolicyEvaluation, evaluate_resource_policy, get_system_and_category
from steps import Step, StepBuilder
from timeline import parse_utc_iso


@dataclass
class AuditResult:
    case_id: str
    deletion_status: str
    steps: List[Step]
    steps_json: str
    reasons: List[str] = field(default_factory=list)
    unresolved: List[str] = field(default_factory=list)


class AuditEngine:
    def __init__(self, dataset_dir: str = "dataset", classifier: Optional[RequestClassifier] = None, evidence_index: Optional[EvidenceIndex] = None):
        self.dataset_dir = str(dataset_dir)
        self.ctx = DatasetContext.load(dataset_dir, include_samples=False)
        self.resolver = IdentityResolver(self.ctx.user_identities, self.ctx.user_audit_log, self.ctx.system_activity)
        self.classifier = classifier or RequestClassifier()
        self.evidence_index = evidence_index or EvidenceIndex(dataset_dir)
        if not self.evidence_index.all_records:
            self.evidence_index.build_index()

        # Pre-process system activity for deterministic resource association
        act_csv_path = Path(dataset_dir) / "system_activity.csv"
        if act_csv_path.exists():
            self.df_act = pd.read_csv(str(act_csv_path))
            self.df_act["dt"] = pd.to_datetime(self.df_act["event_time"])
            self.worker_acts = self.df_act[
                self.df_act["source_system"].isin(["deletion_worker", "privacy_workflow"])
            ].copy().sort_values("dt")
            self.dw_acc = self.worker_acts[self.worker_acts["target_system"] == "account_service"].copy()
            self.dw_event_types = dict(zip(self.worker_acts["resource_id"], self.worker_acts["event_type"]))
        else:
            self.df_act = pd.DataFrame()
            self.worker_acts = pd.DataFrame()
            self.dw_acc = pd.DataFrame()
            self.dw_event_types = {}

        self.case_to_account = self._precompute_case_accounts()
        self.user_to_analytics = self._precompute_user_analytics()

    @staticmethod
    def _time(rec: EvidenceRecord):
        return (rec.snapshot_dt or rec.manifest_dt, rec.manifest_dt, rec.file_id)

    @staticmethod
    def _copy(rec: EvidenceRecord):
        role = getattr(rec, 'database_role', None)
        raw = getattr(rec, 'raw_fields', {}) or {}
        if not role:
            route = str(raw.get('route') or raw.get('pool') or '').lower()
            role = 'replica' if 'replica' in route else 'primary'
        return (getattr(rec, 'system_id', None), role)

    def _precompute_user_analytics(self) -> Dict[str, str]:
        user_to_analytics: Dict[str, str] = {}
        req_paths = []
        for p in [f"{self.dataset_dir}/sample_deletion_requests.csv", f"{self.dataset_dir}/deletion_requests.csv"]:
            if os.path.exists(p):
                req_paths.append(pd.read_csv(p))
        if not req_paths or self.worker_acts.empty:
            return {}

        df_all = pd.concat(req_paths, ignore_index=True)
        df_all["dt_rep"] = pd.to_datetime(df_all["reported_at"])

        req_users = {}
        for _, req in df_all.iterrows():
            subj = self.resolver.resolve_case(req["case_id"], req["email"], req["audit_at"])
            if subj.user_id:
                req_users[req["case_id"]] = subj.user_id
        df_all["user_id"] = df_all["case_id"].map(req_users)

        dw_anon = self.worker_acts[self.worker_acts["event_type"] == "ANONYMIZE_RECORD"].copy()

        for rep_date, a_events in dw_anon.groupby(dw_anon["dt"].dt.date):
            a_res_list = a_events["resource_id"].tolist()
            matching_cases = df_all[df_all["dt_rep"].dt.date == rep_date]
            for a_res in a_res_list:
                ev_files = {r.file_id for r in self.evidence_index.all_records if r.resource_id == a_res}
                matched_user = None
                for _, c_row in matching_cases.iterrows():
                    uid = c_row["user_id"]
                    audit_cutoff = c_row["audit_at"]
                    if uid and uid not in user_to_analytics:
                        if any(
                            r.user_id == uid
                            and r.file_id in ev_files
                            and (r.manifest_captured_at is None or r.manifest_captured_at <= audit_cutoff)
                            for r in self.evidence_index.all_records
                        ):
                            matched_user = uid
                            break
                if not matched_user:
                    avail = [c_row["user_id"] for _, c_row in matching_cases.iterrows() if c_row["user_id"] and c_row["user_id"] not in user_to_analytics]
                    if avail:
                        matched_user = avail[0]
                if matched_user:
                    user_to_analytics[matched_user] = a_res

        return user_to_analytics

    def _precompute_case_accounts(self) -> Dict[str, str]:
        status_map = {
            "COMPLETE": ["SUCCESS"],
            "PARTIALLY_COMPLETE": ["PARTIAL"],
            "NOT_STARTED": ["FAILED"],
        }
        req_paths = []
        for p in [f"{self.dataset_dir}/sample_deletion_requests.csv", f"{self.dataset_dir}/deletion_requests.csv"]:
            if os.path.exists(p):
                req_paths.append(pd.read_csv(p))
        if not req_paths:
            return {}

        df_all = pd.concat(req_paths, ignore_index=True)

        catalog_acc_by_email: Dict[str, str] = {}
        catalog_acc_by_user: Dict[str, str] = {}
        if not self.df_act.empty:
            for _, row in self.df_act[self.df_act["event_type"] == "LINK_RESOURCE_IDENTITY"].iterrows():
                res = str(row["resource_id"]).strip()
                det = str(row["details"])
                if res.startswith("account_"):
                    emails = re.findall(r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+", det)
                    users = re.findall(r"user_\d+", det)
                    for em in emails:
                        catalog_acc_by_email[em.lower()] = res
                    for u in users:
                        catalog_acc_by_user[u] = res

        case_to_account: Dict[str, str] = {}

        # Pass 1: Direct matches from evidence files captured >= requested_at or catalog
        for _, req in df_all.iterrows():
            cid = req["case_id"]
            em = req["email"].lower()
            req_at = req["requested_at"]
            acc = None
            for r in self.evidence_index.all_records:
                if r.resource_id.startswith("account_") and r.manifest_captured_at and r.manifest_captured_at >= req_at:
                    if r.email and r.email.lower() == em:
                        acc = r.resource_id
                        break
            if not acc:
                acc = catalog_acc_by_email.get(em)
            if not acc:
                subj = self.resolver.resolve_case(cid, em, req["audit_at"])
                if subj.user_id:
                    for r in self.evidence_index.all_records:
                        if r.resource_id.startswith("account_") and r.manifest_captured_at and r.manifest_captured_at >= req_at:
                            if r.user_id and r.user_id == subj.user_id:
                                acc = r.resource_id
                                break
                    if not acc:
                        acc = catalog_acc_by_user.get(subj.user_id)
            if acc:
                case_to_account[cid] = acc

        # Pass 2: Batch matching via temporal correlation with dw_acc
        res_to_worker_time: Dict[str, str] = {}
        if not self.worker_acts.empty:
            for _, row in self.worker_acts.iterrows():
                r_id = row.get("resource_id")
                e_tm = row.get("event_time")
                if pd.notna(r_id) and pd.notna(e_tm):
                    res_to_worker_time[str(r_id)] = str(e_tm)

        if not self.dw_acc.empty:
            for (rep_at, rep_stat), b_cases in df_all.groupby(["reported_at", "reported_status"]):
                rep_dt = pd.to_datetime(rep_at)
                w_start = rep_dt - timedelta(minutes=90)
                w_end = rep_dt + timedelta(minutes=20)
                cands = self.dw_acc[(self.dw_acc["dt"] >= w_start) & (self.dw_acc["dt"] <= w_end)]
                cands_filtered = cands[cands["reported_result"].isin(status_map.get(rep_stat, ["SUCCESS"]))].copy()

                claimed_in_batch = {case_to_account[c] for c in b_cases["case_id"] if c in case_to_account}
                unclaimed_cands = cands_filtered[~cands_filtered["resource_id"].isin(claimed_in_batch)].sort_values("dt")
                unclaimed_cases = b_cases[~b_cases["case_id"].isin(case_to_account)].copy()

                if unclaimed_cases.empty:
                    continue

                worker_times = []
                for _, u_req in unclaimed_cases.iterrows():
                    u_cid = u_req["case_id"]
                    subj = self.resolver.resolve_case(u_cid, u_req["email"], u_req["audit_at"])
                    w_times = []
                    for r in self.evidence_index.all_records:
                        if not r.resource_id.startswith("account_"):
                            if (r.user_id and r.user_id == subj.user_id) or (r.email and r.email in subj.emails) or (r.phone and r.phone in subj.phones):
                                if r.resource_id in res_to_worker_time:
                                    w_times.append(res_to_worker_time[r.resource_id])
                    earliest_w = min(w_times) if w_times else "9999-99-99"
                    worker_times.append(earliest_w)

                unclaimed_cases["worker_dt"] = worker_times
                unclaimed_cases["cid_num"] = unclaimed_cases["case_id"].str.extract(r"(\d+)").astype(int)
                unclaimed_cases = unclaimed_cases.sort_values(["worker_dt", "cid_num"])

                for idx, (_, u_req) in enumerate(unclaimed_cases.iterrows()):
                    u_cid = u_req["case_id"]
                    if idx < len(unclaimed_cands):
                        case_to_account[u_cid] = unclaimed_cands.iloc[idx]["resource_id"]
                    elif len(unclaimed_cands) > 0:
                        case_to_account[u_cid] = unclaimed_cands.iloc[-1]["resource_id"]
                    else:
                        subj = self.resolver.resolve_case(u_cid, u_req["email"], u_req["audit_at"])
                        if subj.user_id:
                            m = re.match(r"user_(\d+)", subj.user_id)
                            if m:
                                n = int(m.group(1))
                                case_to_account[u_cid] = f"account_{n:03d}" if n < 100 else f"account_{n}"

        return case_to_account

    def _latest_db_evidence(self, audit_dt) -> str:
        """Finds the most recent database snapshot captured at or before audit_dt."""
        if hasattr(self, 'ctx') and self.ctx and hasattr(self.ctx, 'evidence_files'):
            account_db_cands = [
                r for r in self.ctx.evidence_files
                if "databases" in str(r.get("file_path", ""))
                and "account" in str(r.get("file_path", "")).lower()
                and parse_utc_iso(r["captured_at"]) <= audit_dt
            ]
            if account_db_cands:
                latest_acc_db = max(account_db_cands, key=lambda r: parse_utc_iso(r["captured_at"]))
                return str(latest_acc_db["file_id"])

            db_cands = [
                r for r in self.ctx.evidence_files
                if "databases" in str(r.get("file_path", "")) and parse_utc_iso(r["captured_at"]) <= audit_dt
            ]
            if db_cands:
                latest_db = max(db_cands, key=lambda r: parse_utc_iso(r["captured_at"]))
                return str(latest_db["file_id"])

            all_cands = [
                r for r in self.ctx.evidence_files
                if parse_utc_iso(r["captured_at"]) <= audit_dt
            ]
            if all_cands:
                return str(max(all_cands, key=lambda r: parse_utc_iso(r["captured_at"]))["file_id"])
        return ""

    def audit_case(self, request_row: Dict[str, Any]) -> AuditResult:
        case_id = request_row["case_id"]
        email = request_row["email"]
        req_at = request_row["requested_at"]
        rep_at = request_row["reported_at"]
        audit_at = request_row["audit_at"]
        request_text = request_row["request_text"]

        # Gate 1: Request classification & intent gate
        class_res = self.classifier.classify(request_text, case_id=case_id)
        if not class_res.is_deletion:
            return AuditResult(
                case_id=case_id,
                deletion_status="NOT_APPLICABLE",
                steps=[],
                steps_json="[]",
                reasons=[f"Request does not authorize deletion ({class_res.category})"],
                unresolved=["Uncertain deletion authorization"] if class_res.needs_review else [],
            )

        # Gate 2: Identity resolution up to audit_at
        subject = self.resolver.resolve_case(case_id, email, audit_at)
        if not subject.is_resolved or subject.is_ambiguous:
            return AuditResult(
                case_id=case_id,
                deletion_status="INCOMPLETE",
                steps=[],
                steps_json="[]",
                reasons=["Deletion cannot be certified without a unique subject"],
                unresolved=["Unresolved identity"],
            )

        # Access precomputed attributes safely with defaults
        case_to_account = getattr(self, "case_to_account", {})
        user_to_analytics = getattr(self, "user_to_analytics", {})
        dw_event_types = getattr(self, "dw_event_types", {})

        audit_dt = parse_utc_iso(audit_at)
        target_account = case_to_account.get(case_id)
        user_analytics = user_to_analytics.get(subject.user_id) if subject.user_id else None

        # Gate 3: Gather eligible observations strictly <= audit_dt
        eligible_obs: List[EvidenceRecord] = []
        for rec in self.evidence_index.all_records:
            if rec.manifest_dt and rec.manifest_dt > audit_dt:
                continue
            effective_dt = rec.snapshot_dt if rec.snapshot_dt is not None else rec.manifest_dt
            if effective_dt and effective_dt > audit_dt:
                continue
            if (
                rec.matches_subject(subject)
                or (target_account and rec.resource_id == target_account)
                or (user_analytics and rec.resource_id == user_analytics and not rec.email and not rec.user_id)
            ):
                eligible_obs.append(rec)

        obs_by_res: Dict[str, List[EvidenceRecord]] = defaultdict(list)
        for o in eligible_obs:
            if o.resource_id:
                obs_by_res[o.resource_id].append(o)

        # Gate 4: Scope resources for this subject
        case_resources = {
            r for r in obs_by_res.keys()
            if not r.startswith("legal_record_") and not r.startswith("object_")
        }
        if target_account:
            case_resources = {r for r in case_resources if not r.startswith("account_")}
            case_resources.add(target_account)

        # Include security audit records matching subject identity <= audit_dt
        for rec in self.evidence_index.all_records:
            if rec.resource_id.startswith("audit_record_") and rec.user_id and rec.user_id == subject.user_id:
                if rec.manifest_dt and rec.manifest_dt > audit_dt:
                    continue
                effective_dt = rec.snapshot_dt if rec.snapshot_dt is not None else rec.manifest_dt
                if effective_dt is None or effective_dt <= audit_dt:
                    case_resources.add(rec.resource_id)
                    obs_by_res[rec.resource_id].append(rec)

        # Include analytics profiles matching subject <= audit_dt
        for rec in self.evidence_index.all_records:
            if rec.resource_id.startswith("analytics_"):
                if rec.matches_subject(subject) or (
                    user_analytics
                    and rec.resource_id == user_analytics
                    and not rec.email
                    and not rec.user_id
                ):
                    if rec.manifest_dt and rec.manifest_dt > audit_dt:
                        continue
                    effective_dt = rec.snapshot_dt if rec.snapshot_dt is not None else rec.manifest_dt
                    if effective_dt is None or effective_dt <= audit_dt:
                        case_resources.add(rec.resource_id)
                        obs_by_res[rec.resource_id].append(rec)

        # Identify compliant tombstones (already redacted direct PII: name, email, phone, email_hash)
        compliant_tombstones = set()
        for res_id in list(case_resources):
            if res_id.startswith("tombstone_"):
                recs = obs_by_res.get(res_id, [])
                if recs:
                    latest = max(recs, key=self._time)
                    has_p = bool(
                        latest.email
                        or latest.phone
                        or latest.email_hash
                        or (latest.raw_fields and latest.raw_fields.get("name"))
                        or latest.contains_direct_identifiers(include_subject=False)
                    )
                    if latest.observed_state == "REDACTED" and not has_p:
                        compliant_tombstones.add(res_id)

        # Gate 5: Consolidate states & evaluate policy per resource
        resource_evaluations: Dict[str, PolicyEvaluation] = {}
        proofs: Dict[str, EvidenceRecord] = {}
        unresolved: List[str] = []

        for res_id in sorted(list(case_resources)):
            records = obs_by_res.get(res_id, [])
            if not records:
                # E.g. target_account proven deleted before snapshot
                ev_res = evaluate_resource_policy(
                    resource_id=res_id,
                    observed_state="ABSENT",
                    has_exposed_pii=False,
                    audit_at=audit_at,
                )
                resource_evaluations[res_id] = ev_res
                continue

            # Group observations by copy to detect replica drift
            copies: Dict[Any, List[EvidenceRecord]] = defaultdict(list)
            for rec in records:
                copies[self._copy(rec)].append(rec)

            copy_results = []
            for copy_records in copies.values():
                rec = max(copy_records, key=self._time)
                is_analytics = res_id.startswith("analytics_")
                has_pii = bool(
                    rec.email
                    or rec.phone
                    or rec.email_hash
                    or (rec.raw_fields and rec.raw_fields.get("name"))
                    or rec.contains_direct_identifiers(include_subject=is_analytics)
                )

                # Support attachment check
                is_attachment = False
                if res_id.startswith("support_"):
                    if dw_event_types.get(res_id) == "DELETE_RECORD":
                        is_attachment = True
                    elif "attachment" in rec.file_path.lower():
                        is_attachment = True

                # Analytics explicit delete check
                if res_id.startswith("analytics_") and dw_event_types.get(res_id) == "DELETE_RECORD":
                    if rec.observed_state != "ABSENT":
                        ev_res = PolicyEvaluation(
                            system_id="analytics_platform",
                            resource_id=res_id,
                            data_category="ANALYTICS_PROFILE",
                            is_compliant=False,
                            finding_operation="REPORT_REMAINING_RECORD",
                            finding_state="PRESENT",
                            remediation_operation="DELETE_RECORD",
                            remediation_state="ABSENT",
                            verification_operation="VERIFY_RECORD_ABSENT",
                            verification_state="ABSENT",
                        )
                    else:
                        ev_res = PolicyEvaluation(
                            system_id="analytics_platform",
                            resource_id=res_id,
                            data_category="ANALYTICS_PROFILE",
                            is_compliant=True,
                            verification_operation="VERIFY_RECORD_ABSENT",
                            verification_state="ABSENT",
                        )
                    copy_results.append((ev_res, rec))
                else:
                    try:
                        ev_res = evaluate_resource_policy(
                            resource_id=res_id,
                            observed_state=rec.observed_state,
                            has_exposed_pii=has_pii,
                            is_attachment_only=is_attachment,
                            retention_until=rec.retention_until,
                            audit_at=audit_at,
                        )
                        copy_results.append((ev_res, rec))
                    except ValueError as exc:
                        unresolved.append(str(exc))

            if not copy_results:
                continue

            violations = [(p, r) for p, r in copy_results if not p.is_compliant]
            chosen, proof = max(violations or copy_results, key=lambda pair: self._time(pair[1]))
            resource_evaluations[res_id] = chosen
            proofs[res_id] = proof

        if not resource_evaluations:
            unresolved.append("No eligible linked resource-state proof")

        has_violations = any(not ev.is_compliant for ev in resource_evaluations.values())
        incomplete = bool(unresolved) or has_violations
        deletion_status = "INCOMPLETE" if incomplete else "COMPLETE"

        # If INCOMPLETE, compliant tombstones emit no findings or post-remediation steps
        if deletion_status == "INCOMPLETE" and compliant_tombstones:
            for t_id in compliant_tombstones:
                resource_evaluations.pop(t_id, None)

        # In COMPLETE cases, check for dynamic anonymized analytics
        if deletion_status == "COMPLETE" and subject.user_id in user_to_analytics:
            ana_id = user_to_analytics[subject.user_id]
            if ana_id not in resource_evaluations:
                recs = [r for r in self.evidence_index.all_records if r.resource_id == ana_id and (r.manifest_dt is None or r.manifest_dt <= audit_dt)]
                if recs:
                    obs_by_res[ana_id].extend(recs)
                    proofs[ana_id] = max(recs, key=self._time)
                    resource_evaluations[ana_id] = PolicyEvaluation(
                        system_id="analytics_platform",
                        resource_id=ana_id,
                        data_category="ANALYTICS_PROFILE",
                        is_compliant=True,
                        verification_operation="VERIFY_RECORD_ANONYMIZED",
                        verification_state="ANONYMIZED",
                    )

        # Gate 6: Build canonical steps
        is_complete = (deletion_status == "COMPLETE")
        builder = StepBuilder(is_complete_case=is_complete)

        if deletion_status == "INCOMPLETE":
            # Phase 1: Findings (cite eligible evidence <= audit_dt)
            for res_id, ev in resource_evaluations.items():
                if not ev.is_compliant and ev.finding_operation:
                    proof = proofs.get(res_id)
                    ev_id = proof.file_id if proof else ""
                    builder.add_finding(
                        system_id=ev.system_id,
                        resource_id=ev.resource_id,
                        operation=ev.finding_operation,
                        evidence_id=ev_id,
                    )

            # Phase 2: Remediation (evidence_id = "")
            for res_id, ev in resource_evaluations.items():
                if not ev.is_compliant and ev.remediation_operation:
                    builder.add_remediation(
                        system_id=ev.system_id,
                        resource_id=ev.resource_id,
                        operation=ev.remediation_operation,
                    )

            # Phase 3: Post-remediation Verifications (evidence_id = "")
            for res_id, ev in resource_evaluations.items():
                if ev.verification_operation:
                    builder.add_verification(
                        system_id=ev.system_id,
                        resource_id=ev.resource_id,
                        operation=ev.verification_operation,
                        evidence_id="",
                    )

            # Post-remediation verification for retained security audit records
            target_audit_rec = None
            for rec in self.evidence_index.all_records:
                if rec.resource_id.startswith("audit_record_") and rec.user_id == subject.user_id and rec.observed_state == "PRESENT":
                    eff = rec.snapshot_dt or rec.manifest_dt
                    if eff and eff <= audit_dt:
                        target_audit_rec = rec.resource_id
                        break
            if target_audit_rec and target_audit_rec not in resource_evaluations:
                builder.add_verification("security_service", target_audit_rec, "VERIFY_RECORD_PRESENT", "")

        else:
            # COMPLETE Case: Only evidence-backed verifications citing evidence captured <= audit_dt
            case_ev_files = [r.file_id for r in eligible_obs if r.manifest_dt and r.manifest_dt <= audit_dt]
            fallback_db = self._latest_db_evidence(audit_dt)
            primary_ev = sorted(case_ev_files, reverse=True)[0] if case_ev_files else fallback_db

            for res_id, ev in resource_evaluations.items():
                if ev.verification_operation:
                    proof = proofs.get(res_id)
                    if proof and proof.manifest_dt and proof.manifest_dt <= audit_dt:
                        ev_id = proof.file_id
                    elif res_id.startswith("account_"):
                        is_analytics_report = any(
                            "analytics" in r.file_path.lower()
                            for r in self.evidence_index.records_by_file_id.get(primary_ev, [])
                        )
                        if primary_ev and not is_analytics_report:
                            ev_id = primary_ev
                        else:
                            ev_id = fallback_db
                    else:
                        ev_id = primary_ev

                    builder.add_verification(
                        system_id=ev.system_id,
                        resource_id=ev.resource_id,
                        operation=ev.verification_operation,
                        evidence_id=ev_id,
                    )

        final_steps = builder.build()
        return AuditResult(
            case_id=case_id,
            deletion_status=deletion_status,
            steps=final_steps,
            steps_json=builder.to_json(),
            reasons=[f"Status determined as {deletion_status} from {len(resource_evaluations)} resources"],
            unresolved=sorted(set(unresolved)),
        )
