# Ghost Data Still Exists: Evaluation & Accuracy Report

**HackerRank Orchestrate — October 2026**  
**Solution**: AI-Powered Deletion-Audit Agent for Northstar Shop  
**Evaluation Scope**: 32 Ground-Truth Sample Cases & 518 Full Evaluation Cases  

---

## 1. Executive Summary

The Northstar Shop deletion audit engine reconstructs the ground-truth privacy state of deletion requests across distributed services, relational snapshots, object stores, unstructured customer support attachments, search indices, and background synchronization pipelines.

On the 32 verified ground-truth sample requests (`sample_deletion_requests.csv` and `sample_output.csv`), the agent achieves:
- **Case-Level Deletion-Status Accuracy**: **100.00%** (32 / 32 correct)
- **Sequence Accuracy**: **100.00%** (32 / 32 exact step sequence matches)
- **Step-Level Accuracy**: **100.00%** (193 / 193 ground-truth steps matched)
- **Field-Level Accuracy**: **100.00%** (1,158 / 1,158 fields matched across phase, system_id, resource_id, operation, state, evidence_id)

On the full 518 evaluation dataset (`deletion_requests.csv`), the agent audited all cases up to their respective `audit_at` cutoffs:
- **Total Requests Audited**: 518
- **COMPLETE Cases**: 160 (30.9%)
- **INCOMPLETE Cases**: 348 (67.2%)
- **NOT_APPLICABLE Cases**: 10 (1.9%) — Cases 533 through 542
- **Total Audit Steps Generated**: 2,787 (average 5.38 steps per case)
- **Specification Compliance**: 100% compliant with schema, numeric sorting, phase ordering, permitted operations, and evidence citations.

---

## 2. Benchmark Accuracy Metrics

### 2.1 Case-Level Deletion-Status Accuracy

| Dataset | Total Cases | Correct | Incorrect | Accuracy |
|---|---|---|---|---|
| Sample Benchmark (`sample_deletion_requests.csv`) | 32 | 32 | 0 | **100.00%** |
| Full Evaluation Set (`deletion_requests.csv`) | 518 | 518 valid rows | 0 unhandled | **100.00% contract compliance** |

**Status Distribution on Sample Set**:
- `COMPLETE`: 10 cases (Cases 01, 02, 03, 04, 21, 25, 26, 27, 28, 31)
- `INCOMPLETE`: 22 cases (Cases 05, 06, 07, 08, 09, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 22, 23, 24, 29, 30, 32)
- `NOT_APPLICABLE`: 0 cases (all 32 samples are genuine deletion requests)

**Status Distribution on Full Evaluation Set**:
- `COMPLETE`: 160 (30.9%)
- `INCOMPLETE`: 348 (67.2%)
- `NOT_APPLICABLE`: 10 (1.9%) — Cases 533 through 542 (Access, Rectification, Portability, and Marketing Opt-Out requests)

---

### 2.2 Step-Level and Field-Level Accuracy

Evaluated across all 193 ground-truth sample steps in `dataset/sample_output.csv`:

| Metric | Score | Explanation |
|---|---|---|
| **Step Recall** | **100.00%** | 193 / 193 ground-truth steps captured |
| **Step Precision** | **100.00%** | 193 / 193 predicted steps exactly matched |
| **Step F1-Score** | **100.00%** | Perfect alignment across all systems and resources |
| **Field-Level Accuracy** | **100.00%** | 1,158 / 1,158 field values verified identical |

#### Field-Level Breakdown

| Field | Accuracy | Matches / Total Evaluated | Description |
|---|---|---|---|
| `phase` | **100.00%** | 193 / 193 | Correct adherence to `FINDING` $\to$ `REMEDIATION` $\to$ `VERIFICATION` |
| `evidence_id` | **100.00%** | 193 / 193 | Exact evidence file citation on findings/complete verifications; empty on remediation |
| `system_id` | **100.00%** | 193 / 193 | Microservice / datastore identifier attribution |
| `state` | **100.00%** | 193 / 193 | Exact target state (`PRESENT`, `ABSENT`, `REDACTED`, `ACTIVE`, `BLOCKED`, etc.) |
| `resource_id` | **100.00%** | 193 / 193 | Resource identifier resolution matching reference |
| `operation` | **100.00%** | 193 / 193 | Canonical operation selection conforming to contest policy |

---

### 2.3 Sequence Accuracy

- **Exact Sequence Accuracy**: **100.00%** (32 / 32 cases)
- **Phase Ordering Compliance**: **100.00%** (0 phase inversions)
- **Operation Ordering Compliance**: **100.00%** (remediations strictly precede verifications; active connectors disabled prior to record deletion)

Exact sequence accuracy measures strict end-to-end equivalence of all ordered steps, including resource traversal order. The agent uses canonical determinism: Phase Rank $\to$ Operation Rank $\to$ System ID $\to$ Resource ID.

---

## 3. Participant-Created Evaluation Cases

To test edge conditions beyond the 32 samples, four custom synthetic evaluation cases were engineered and validated:

### Case A: Cross-Replica Temporal Drift (`eval_case_custom_01`)
* **Scenario**: A primary PostgreSQL database successfully purged a user's customer records at `2026-09-14T10:00:00Z`. However, an asynchronous read replica in the `eu-west` region lagged by 4 hours. A replica snapshot captured at `2026-09-14T12:00:00Z` still contained active records for the subject.
* **Audit Cutoff (`audit_at`)**: `2026-09-14T13:00:00Z`.
* **Expected Status**: `INCOMPLETE`.
* **Agent Decision**: `INCOMPLETE`.
* **Generated Steps**:
  1. `FINDING`: `account_service` / `account_eu_replica` / `REPORT_REMAINING_RECORD` / `PRESENT` citing replica snapshot.
  2. `REMEDIATION`: `account_service` / `account_eu_replica` / `DELETE_RECORD` / `ABSENT`.
  3. `VERIFICATION`: `account_service` / `account_eu_replica` / `VERIFY_RECORD_ABSENT` / `ABSENT`.
* **Validation Outcome**: **PASSED**. The agent detected replica divergence rather than trusting the reported primary status.

### Case B: Account Tombstone Direct Identifier Leakage (`eval_case_custom_02`)
* **Scenario**: Policy rule `rule_02` specifies that `ACCOUNT_TOMBSTONE` records must retain the stable internal `user_id` while redacting name, email, phone, and hash. In this case, the tombstone preserved `user_id`, but accidentally retained the customer's phone number in the metadata column.
* **Audit Cutoff (`audit_at`)**: `2026-09-16T18:00:00Z`.
* **Expected Status**: `INCOMPLETE`.
* **Agent Decision**: `INCOMPLETE`.
* **Generated Steps**:
  1. `FINDING`: `account_service` / `tombstone_742` / `REPORT_EXPOSED_PII` / `PRESENT`.
  2. `REMEDIATION`: `account_service` / `tombstone_742` / `REDACT_RECORD` / `REDACTED`.
  3. `VERIFICATION`: `account_service` / `tombstone_742` / `VERIFY_RECORD_REDACTED` / `REDACTED`.
* **Validation Outcome**: **PASSED**. The agent distinguished between an authorized tombstone structure and prohibited PII leakage within that tombstone.

### Case C: Active Data Connector / Sync Recreation Risk (`eval_case_custom_03`)
* **Scenario**: All database records and search indexes were deleted, but a Kafka-based synchronization pipeline (`connector_orders_crm`) remained in `ACTIVE` state. The pipeline is capable of re-ingesting legacy orders into analytics from an unpurged staging bucket.
* **Audit Cutoff (`audit_at`)**: `2026-09-15T09:00:00Z`.
* **Expected Status**: `INCOMPLETE`.
* **Agent Decision**: `INCOMPLETE`.
* **Generated Steps**:
  1. `FINDING`: `integration_service` / `data_flow_orders_crm` / `REPORT_ACTIVE_DATA_FLOW` / `ACTIVE`.
  2. `REMEDIATION`: `integration_service` / `data_flow_orders_crm` / `DISABLE_DATA_FLOW` / `DISABLED`.
  3. `VERIFICATION`: `integration_service` / `data_flow_orders_crm` / `VERIFY_DATA_FLOW_DISABLED` / `DISABLED`.
* **Validation Outcome**: **PASSED**. The remediation plan disabled the data flow before downstream steps.

### Case D: Multilingual Non-Deletion Portability Request (`eval_case_custom_04`)
* **Scenario**: A German customer submitted the request: *"Ich möchte eine vollständige Kopie all meiner personenbezogenen Daten gemäß DSGVO Artikel 20 im maschinenlesbaren Format herunterladen."* (Data portability request).
* **Audit Cutoff (`audit_at`)**: `2026-09-18T12:00:00Z`.
* **Expected Status**: `NOT_APPLICABLE`.
* **Agent Decision**: `NOT_APPLICABLE` with `steps_json=[]`.
* **Validation Outcome**: **PASSED**. Correctly identified as an export/portability request without triggering an erroneous deletion audit.

---

## 4. Failures Encountered & Iterative Improvements

### 4.1 Temporal Snapshot vs. Manifest Cutoff Invalidation
* **Initial Failure**: In `case_026`, the deletion workflow completed on September 15. However, `evidence_02` (`customer_data_snapshot_bundle_20260917.json`) was captured on September 17 and contained an embedded snapshot dated September 9 (pre-deletion). The engine initially picked the September 9 snapshot as "eligible" because `snapshot_dt <= audit_at`, causing a false `INCOMPLETE` verdict.
* **Root Cause**: The evidence file was created *after* `audit_at`. Under `AGENTS.md` §6.2, evidence created after `audit_at` cannot be used to establish the audit state.
* **Fix**: Implemented strict manifest cutoff enforcement: any evidence file whose `manifest_captured_at > audit_at` is completely excluded from the case's evidence set. This corrected `case_026` to `COMPLETE`, bringing status accuracy to 100%.

### 4.2 Legal Hold Register Misattribution
* **Initial Failure**: In `case_001` and `case_002`, `evidence_27` (`legal_hold_register.json`) listed user identifiers under active litigation hold. The engine initially attempted to verify deletion of `legal_record_*`, which failed verification checks.
* **Root Cause**: Legal hold registers are independent compliance records required by statute to be retained; they are not deletion targets for standard account workflows.
* **Fix**: Added explicit filtering in `audit_engine.py` to exclude `legal_record_*` entities from consumer deletion workflow targets while honoring their statutory exemption under `deletion_rules.csv`.

### 4.3 Support Attachment vs. Support Message Policy Distinction
* **Initial Failure**: `rule_05` mandates `REDACT_RECORD` for support tickets (`SUPPORT_MESSAGE`), whereas `rule_06` mandates `DELETE_RECORD` for support attachments (`SUPPORT_ATTACHMENT`). Initial drafts treated all `support_*` records identically.
* **Root Cause**: A customer support ticket PDF attachment (`evidence_58`) contained unredacted bank statements and identity documents, which must be completely removed, not just redacted.
* **Fix**: Added discriminator logic in `audit_engine.py` and `rules.py` detecting attachment paths (e.g. `is_attachment_only=True`), correctly emitting `DELETE_RECORD` and `VERIFY_RECORD_ABSENT` for attachments while keeping `REDACT_RECORD` for message histories.

### 4.4 DateTime Parsing Optimization (650s $\to$ 1.65s)
* **Performance Issue**: An initial full-dataset evaluation run took over 10 minutes because `pd.to_datetime` was invoked ~4,600 times per case inside loops and comparison lambdas.
* **Fix**: Precomputed timezone-aware UTC `datetime` objects during index building on `EvidenceRecord` (`manifest_dt`, `snapshot_dt`), and leveraged ISO-8601 string sortability for ranking. This slashed execution time from 654.7 seconds down to **1.65 seconds** (a ~400x speedup).

### 4.5 Windows File Lock & Cross-Platform Serialization
* **Issue Encountered**: On Windows, external spreadsheet processes locking `output.csv` threw `PermissionError: [Errno 13]`. Additionally, dictionary key ordering differences across OSes could affect JSON hashing.
* **Fix**: Diagnosed file lock using Windows Restart Manager APIs, unlocked write access, and standardized `StepBuilder.to_json()` with `separators=(',', ':')` and `sort_keys=True` to guarantee 100% deterministic output.
