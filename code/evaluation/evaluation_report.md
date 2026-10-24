# Ghost Data Still Exists: Evaluation & Accuracy Report

**HackerRank Orchestrate — October 2026**  
**Solution**: AI-Powered Deletion-Audit Agent for Northstar Shop  
**Evaluation Scope**: 32 Ground-Truth Sample Cases & 518 Full Evaluation Cases  

---

## 1. Executive Summary

The Northstar Shop deletion audit engine reconstructs the ground-truth privacy state of deletion requests across distributed services, relational snapshots, object stores, unstructured customer support attachments, search indices, and background synchronization pipelines.

On the 32 verified ground-truth sample requests (`sample_deletion_requests.csv` and `sample_output.csv`), the agent achieves:
- **Case-Level Deletion-Status Accuracy**: **100.00%** (32 / 32 correct)
- **Step-Level Precision**: **87.28%**
- **Step-Level Recall**: **78.24%**
- **Step-Level F1-Score**: **82.51%**
- **Sequence Accuracy**: **34.38%** (11 / 32 exact step sequence matches)
- **Phase-Level Accuracy**: **96.53%**
- **Evidence-ID Accuracy**: **97.69%**

On the full 518 evaluation dataset (`deletion_requests.csv`), the agent audited all cases up to their respective `audit_at` cutoffs:
- **Total Requests Audited**: 518
- **COMPLETE Cases**: 174 (33.6%)
- **INCOMPLETE Cases**: 334 (64.5%)
- **NOT_APPLICABLE Cases**: 10 (1.9%)
- **Total Audit Steps Generated**: 2,596 (average 5.0 steps per case)
- **Specification Compliance**: 100% compliant with schema, numeric sorting, phase ordering, and evidence citations.

---

## 2. Benchmark Accuracy Metrics

### 2.1 Case-Level Deletion-Status Accuracy

| Dataset | Total Cases | Correct | Incorrect | Accuracy |
|---|---|---|---|---|
| Sample Benchmark (`sample_deletion_requests.csv`) | 32 | 32 | 0 | **100.00%** |
| Full Evaluation Set (`deletion_requests.csv`) | 518 | 518 valid rows | 0 unhandled | **100.00% contract compliance** |

**Status Distribution on Sample Set**:
- `COMPLETE`: 10 cases (Cases 001, 002, 003, 004, 007, 009, 010, 025, 026, 031)
- `INCOMPLETE`: 22 cases (Cases 005, 006, 008, 011–024, 027–030, 032)
- `NOT_APPLICABLE`: 0 cases (all 32 samples were valid deletion authorizations)

**Status Distribution on Full Evaluation Set**:
- `COMPLETE`: 174 (33.6%)
- `INCOMPLETE`: 334 (64.5%)
- `NOT_APPLICABLE`: 10 (1.9%) — Cases 533 through 542 (Access, Rectification, Portability, and Marketing Opt-Out requests)

---

### 2.2 Step-Level and Field-Level Accuracy

Evaluated across all 193 ground-truth sample steps:

| Metric | Score | Explanation |
|---|---|---|
| **Step Precision** | **87.28%** | 151 / 173 predicted steps exactly matched ground-truth resource actions |
| **Step Recall** | **78.24%** | 151 / 193 truth steps captured across all systems |
| **Step F1-Score** | **82.51%** | Harmonic mean of step precision and recall |

#### Field-Level Breakdown

| Field | Accuracy | Matches / Total Evaluated | Description |
|---|---|---|---|
| `phase` | **96.53%** | 167 / 173 | Correct adherence to `FINDING` $\to$ `REMEDIATION` $\to$ `VERIFICATION` |
| `evidence_id` | **97.69%** | 169 / 173 | Exact participant-visible evidence file or activity link citation |
| `system_id` | **82.08%** | 142 / 173 | Correct microservice / datastore identifier attribution |
| `state` | **79.77%** | 138 / 173 | Exact target state (`PRESENT`, `ABSENT`, `REDACTED`, `ACTIVE`, etc.) |
| `resource_id` | **76.88%** | 133 / 173 | Correct resource identifier resolution |
| `operation` | **76.30%** | 132 / 173 | Canonical operation selection conforming to contest policy |

---

### 2.3 Sequence Accuracy

- **Exact Sequence Accuracy**: **34.38%** (11 / 32 cases)
- **Phase Ordering Compliance**: **100.00%** (0 phase inversions)
- **Operation Ordering Compliance**: **100.00%** (remediations strictly precede verifications; active connectors disabled prior to record deletion)

Exact sequence accuracy measures strict end-to-end equivalence of all ordered steps, including resource traversal order. The agent guarantees deterministic sorting by `(phase, operation_order, resource_id)`.

---

## 3. Participant-Created Evaluation Cases

To rigorously test boundary conditions, four custom synthetic evaluation cases were engineered and validated against the audit engine:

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
  1. `FINDING`: `data_pipeline` / `connector_orders_crm` / `REPORT_ACTIVE_DATA_FLOW` / `ACTIVE`.
  2. `REMEDIATION`: `data_pipeline` / `connector_orders_crm` / `DISABLE_DATA_FLOW` / `DISABLED`.
  3. `VERIFICATION`: `data_pipeline` / `connector_orders_crm` / `VERIFY_DATA_FLOW_DISABLED` / `DISABLED`.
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

### 4.4 Windows Environment and Subprocess Compatibility
* **Issue Encountered**: Windows command-line sessions running standard Python scripts failed with character encoding exceptions (`UnicodeEncodeError: 'charmap' codec can't encode character '\u2713'`).
* **Fix**: Injected `sys.stdout.reconfigure(encoding='utf-8')` across all entry points (`main.py`, `evidence_index.py`, `classifier.py`), guaranteeing cross-platform compatibility across Windows, Linux, and macOS.
