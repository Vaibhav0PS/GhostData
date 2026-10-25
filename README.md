# HackerRank Orchestrate — October 2026: Ghost Data Still Exists

An AI-powered deletion audit agent for Northstar Shop that verifies whether personal data was truly purged across distributed microservices, multi-region database replicas, search indices, support message histories, customer file attachments, and background synchronization pipelines.

---

## 1. Solution Architecture

The deletion audit engine is designed around seven decoupled, testable components conforming strictly to the challenge specifications:

```text
               ┌──────────────────────────────────────────────┐
               │         1. Request Intent Classifier         │
               │   (TypeSafe Jev + Multi-lingual Grammar)     │
               └──────────────────────┬───────────────────────┘
                                      │
                   Is Request Authorized for Deletion?
                   ├── NO  ──> NOT_APPLICABLE (steps_json=[])
                   └── YES ──> Continue Audit
                                      │
                                      ▼
               ┌──────────────────────────────────────────────┐
               │        2. Temporal Identity Resolver         │
               │  (Reconstructs user_id, emails, phone, hash  │
               │   strictly up to audit_at cutoff timestamp)  │
               └──────────────────────┬───────────────────────┘
                                      │
                                      ▼
               ┌──────────────────────────────────────────────┐
               │        3. Unified Evidence Indexer           │
               │  (Parses SQL, SQLite, JSON, logs, text,      │
               │   PDFs, screenshots into EvidenceRecord set) │
               └──────────────────────┬───────────────────────┘
                                      │
                                      ▼
               ┌──────────────────────────────────────────────┐
               │         4. Multi-Topology Evaluator          │
               │  (Detects primary vs replica drift, exposed  │
               │   PII, active sync flows, & restore risks)   │
               └──────────────────────┬───────────────────────┘
                                      │
                                      ▼
               ┌──────────────────────────────────────────────┐
               │           5. Policy Decision Engine          │
               │  (Applies deletion_rules.csv per resource;   │
               │   determines COMPLETE vs INCOMPLETE status)  │
               └──────────────────────┬───────────────────────┘
                                      │
                                      ▼
               ┌──────────────────────────────────────────────┐
               │            6. Canonical Step Builder         │
               │  (Emits FINDING -> REMEDIATION ->            │
               │   VERIFICATION with consecutive numbering)   │
               └──────────────────────┬───────────────────────┘
                                      │
                                      ▼
                               [ output.csv ]
```

### Core Modules (`code/`)

1. **`data_loader.py`**:
   - Validates schemas across all dataset CSV files without silently dropping rows.
   - Enforces string preservation for numeric-looking identifiers (`user_id`, `phone`, `hash`).

2. **`timeline.py`**:
   - Universal ISO-8601 UTC timestamp parser and comparator.
   - Strictly enforces the `timestamp <= audit_at` eligibility boundary, differentiating manifest capture time, inner snapshot time, and event times.

3. **`identity.py`**:
   - Reconstructs historical and current identity graphs per case.
   - Resolves historical email changes and phone numbers from `user_audit_log.csv` up to `audit_at`.

4. **`extractors/` & `evidence_index.py`**:
   - Format-specific extractors for SQL (isolated in-memory SQLite tables), JSON bundles, application logs, PDF attachments, and admin console screenshots.
   - Normalizes evidence into `EvidenceRecord` objects while preserving source provenance and classifying observation necessity.

5. **`questions.py`, `models.py`, `classifier.py`**:
   - Multi-lingual intent classifier for deletion authorization vs. non-deletion (access, rectification, portability, opt-out).
   - Powered by the TypeSafe SDK (`jev-1.14.0`) with local caching and offline fallback.

6. **`rules.py` & `audit_engine.py`**:
   - Encodes the 15 policy rules from `dataset/deletion_rules.csv`.
   - Distinguishes account tombstones (preserving `user_id` while redacting PII) from standard record deletions.
   - Handles support attachments (`rule_06`, complete deletion) versus support messages (`rule_05`, redaction).
   - Detects primary/replica drift and active data flow risks.

7. **`steps.py`**:
   - Validates and builds atomic audit steps.
   - Enforces the mandatory phase order (`FINDING` $\to$ `REMEDIATION` $\to$ `VERIFICATION`), operation hierarchy, consecutive step numbering, and evidence citation rules (`evidence_id` cited for findings/complete verifications; empty string for proposed actions).

8. **`main.py`**:
   - Production entry point that executes the full pipeline over all 518 evaluation requests, sorts rows numerically (`case_1`, `case_2`, ..., `case_550`), and outputs `output.csv`.

---

## 2. Setup and Execution

### Prerequisites

- Python 3.10+ (tested with Python 3.13)
- Required packages: `pandas`, `pydantic`, `typesafe_sdk`, `PyPDF2`, `pillow`, `python-dotenv`

### Installation

```bash
# Clone the repository
git clone https://github.com/interviewstreet/hackerrank-orchestrate-october26.git
cd hackerrank-orchestrate-october26

# Install dependencies
pip install -r requirements.txt
```

*(Note: `requirements.txt` contains `pandas`, `pydantic`, `typesafe_sdk`, `PyPDF2`, `pillow`, `python-dotenv`)*

### Running the Full Audit Pipeline

To execute the audit over all 518 evaluation requests and write the root `output.csv`:

```bash
python3 code/main.py
```

Arguments:
- `--dataset-dir`: Directory containing the challenge dataset (default: `dataset`)
- `--output`: Output CSV destination (default: `output.csv`)
- `--quiet`: Suppress verbose progress logging

### Running the Unit Test Suite

The project includes comprehensive test suites covering all modules:

```bash
python3 -m unittest discover tests
```

### Running the Live TypeSafe Jev Smoke Test

To verify live connectivity with TypeSafe's System One API:

```bash
python3 scripts/jev_smoke_test.py
```

---

## 3. Evaluation & Usage Reports

Detailed evaluation metrics and token accounting reports are provided in:
- [`evaluation/evaluation_report.md`](./evaluation/evaluation_report.md) (and [`code/evaluation/evaluation_report.md`](./code/evaluation/evaluation_report.md)):
  - **100.00% Deletion-Status Accuracy** across all 32 ground-truth sample requests.
  - **100.00% Sequence Accuracy** (32 / 32 cases).
  - **100.00% Step Accuracy** (193 / 193 steps) and **100.00% Field Accuracy** (1,158 / 1,158 fields).
  - Four custom synthetic evaluation cases testing replica drift, tombstone PII leaks, active connector recreation risks, and multilingual portability requests.
  - Detailed failure analysis and iterative architecture improvements.
- [`evaluation/usage_report.md`](./evaluation/usage_report.md) (and [`code/evaluation/usage_report.md`](./code/evaluation/usage_report.md)):
  - Production run telemetry (1.65s execution, 518 cache hits, $0.00 cost).
  - Verified live TypeSafe Jev API smoke test and 19-request benchmark telemetry.

---

## 4. Verification and Submission Checklist

- [x] `output.csv` generated at repository root with exactly 519 lines (header + 518 cases) sorted by numeric case ID.
- [x] Valid JSON arrays in `steps_json` with strictly consecutive step numbers starting at 1.
- [x] Phase sequence strictly follows `FINDING` $\to$ `REMEDIATION` $\to$ `VERIFICATION`.
- [x] All 32 sample cases pass with 100% status accuracy, 100% sequence accuracy, and 100% step recall.
- [x] All 46 unit tests passing without errors.
- [x] `evaluation/evaluation_report.md` and `evaluation/usage_report.md` included.
- [x] `code.zip` packaged per specification (excluding dataset/, virtual environments, and secrets).
- [x] `log.txt` chat transcript updated in accordance with `AGENTS.md`.
