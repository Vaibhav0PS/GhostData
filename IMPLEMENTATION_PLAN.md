# Implementation Plan: Ghost Data Still Exists (Deletion Audit Agent)

Goal: for each of the 518 requests in `dataset/deletion_requests.csv`, decide `COMPLETE`, `INCOMPLETE` or `NOT_APPLICABLE`, and write an ordered `steps_json` list. Output goes to `output.csv` in the repo root.

Items marked **(verify)** are things I did not confirm in the data. Check them while building.

---

## 1. What the data looks like (from a first look)

| Item | Finding |
|---|---|
| Requests | 518 (reported status: 254 COMPLETE, 152 PARTIALLY_COMPLETE, 112 NOT_STARTED) |
| Users | 850 rows in `user_identities.csv` |
| Identity history | 306 rows in `user_audit_log.csv` (fields changed: `email` 107, `email_hash` 107, `phone` 92) |
| Activity log | 4,011 rows in `system_activity.csv`. Event types include DELETE_RECORD, SYNC_RECORD, INDEX_RECORD, CREATE_EXPORT, BLOCK_RESTORE, DISABLE_DATA_FLOW, RESTORE_BACKUP, CLASSIFY_REQUEST, LINK_RESOURCE_IDENTITY. Results: SUCCESS 2,914, FAILED 721, PARTIAL 376 |
| Evidence | 94 files: 29 records (JSON/txt), 26 logs, 24 SQL snapshots, 11 images (PNG), 4 PDFs |
| Samples | 32 cases with answers. All are COMPLETE or INCOMPLETE; none are NOT_APPLICABLE |

Systems that appear in sample answers: `account_service`, `search_service`, `support_platform`, `analytics_platform`, `export_service`, `identity_service`, `integration_service`, `backup_service`, `security_service`.

Resource ID shapes: `account_005`, `search_052`, `support_864`, `analytics_2034`, `data_flow_9522`, `backup_3120`, `audit_record_9394`, `tombstone_440`.

---

## 2. Key rules to encode

### 2.1 Rules table to actions (`deletion_rules.csv`)

| Data category | Required action | Remediation step | Final check |
|---|---|---|---|
| USER_PROFILE, SECONDARY_IDENTIFIER, SEARCH_INDEX_ENTRY, CACHE_ENTRY, USER_EXPORT, MARKETING_PROFILE | DELETE | `DELETE_RECORD` | `VERIFY_RECORD_ABSENT` |
| SUPPORT_ATTACHMENT (only the subject's) | DELETE | `DELETE_RECORD` | `VERIFY_RECORD_ABSENT` |
| SUPPORT_MESSAGE (shared context), EMAIL_DELIVERY_LOG (has email), ACCOUNT_TOMBSTONE | REDACT | `REDACT_RECORD` | `VERIFY_RECORD_REDACTED` |
| ANALYTICS_PROFILE, PRODUCT_TELEMETRY (still attributable) | ANONYMIZE | `ANONYMIZE_RECORD` | `VERIFY_RECORD_ANONYMIZED` |
| SECURITY_AUDIT_LOG (in retention), LEGAL_HOLD_RECORD, BACKUP_ARCHIVE | RETAIN | none | `VERIFY_RECORD_PRESENT` |
| Active sync/import flow | n/a | `DISABLE_DATA_FLOW` | `VERIFY_DATA_FLOW_DISABLED` |
| Backup that can restore user data | n/a | `BLOCK_RESTORE` | `VERIFY_RESTORE_BLOCKED` |

The category-to-system mapping (for example which `system_id` a SEARCH_INDEX_ENTRY belongs to) should be learned from the samples and the evidence. **(verify)**

### 2.2 Tombstones
A tombstone keeps the stable `user_id` but must have name, email, phone and email hash removed. If any of those are still filled in, report `REPORT_EXPOSED_PII` and plan a `REDACT_RECORD`. If they are all null, the tombstone is fine.

### 2.3 Step ordering (verified against sample case_11)
- Phases in order: FINDING, REMEDIATION, VERIFICATION.
- Within a phase, order by operation as in this table, then `system_id`, then `resource_id` (ascending):
  - FINDING: REPORT_REMAINING_RECORD, REPORT_EXPOSED_PII, REPORT_ACTIVE_DATA_FLOW, REPORT_RESTORE_RISK
  - REMEDIATION: DISABLE_DATA_FLOW, BLOCK_RESTORE, DELETE_RECORD, REDACT_RECORD, ANONYMIZE_RECORD
  - VERIFICATION: VERIFY_RECORD_ABSENT, VERIFY_RECORD_PRESENT, VERIFY_RECORD_REDACTED, VERIFY_RECORD_ANONYMIZED, VERIFY_DATA_FLOW_DISABLED, VERIFY_RESTORE_BLOCKED
- `step_no` runs 1, 2, 3 and so on with no gaps.

### 2.4 Evidence IDs
- Findings and COMPLETE-case verification steps cite a `file_id`, `activity_id` or `audit_id`.
- Remediation and the future verification steps of INCOMPLETE cases use `""`.
- Never cite evidence captured after the case's `audit_at`.

### 2.5 Patterns seen in the 32 samples (use as hints, then confirm)
- Almost every case has `VERIFY_RECORD_ABSENT` for the `account_service` account record.
- Retained security audit records get `VERIFY_RECORD_PRESENT` (`security_service`).
- INCOMPLETE answers also verify records that were fine, not only the ones that were fixed (case_11 verifies the account, a retained audit record, and so on). **(verify exactly which "already fine" records get included)**
- COMPLETE answers contain only verification steps, all citing evidence.

---

## 2A. The hard parts (checked against the data)

1. **The `audit_at` cutoff is central, not an edge case.** 511 of 518 requests have at least one evidence file captured *after* their `audit_at`, so nearly every case tempts you to use evidence that is too new. Build a per-resource timeline with the cutoff from the start and test it explicitly. JSON bundles also contain inner snapshots with their own `captured_at` times, so filter at that level too, not only by the file's manifest date.
2. **The conditional rules are the real work.** Most rules in `deletion_rules.csv` have conditions: attachment belongs only to the subject, conversation has shared context, record is still attributable, within retention period, legal hold active. The category-to-action table is the easy part. Deciding whether the condition holds, from the evidence, is the hard part, and the 32 samples show it only partly.
3. **PDFs are not optional.** The legal-hold and retention registers (for example "Retain until 04 May 2033") decide the RETAIN cases.
4. **Work per `case_id`, not per email.** All 518 request emails resolve to a user (418 by current email, 100 by an old one), but one email (`ingrid.dahl@outlook.com`) appears in two requests, so key everything on `case_id`.
5. **Classification is a small job.** There are 375 distinct request texts. The non-English ones come from only 5 templates (Portuguese, Korean, Spanish, Japanese, French) covering 62 requests, and all five are plainly deletion requests. The tricky texts are English non-deletion ones such as "do not close the account" or "correct it without removing any of my records", where a keyword check fails.

---

## 2B. Which evidence is allowed for a case (one rule, used everywhere)

The spec says: use only information available **at or before** `audit_at`; later evidence must not change the answer; never cite an evidence item captured after `audit_at`. There are three different timestamps, and every extractor must treat them the same way, so put this rule in **one function** (for example `is_eligible(...)` in `code/timeline.py`) that all extractors call.

| Timestamp | Where it lives | Used for |
|---|---|---|
| Manifest `captured_at` | `evidence_files.csv`, one per `file_id` | **Citation eligibility.** A file may be cited only if `captured_at <= audit_at` |
| Embedded snapshot `captured_at` (and similar inner times such as `exported_at`) | Inside JSON bundles, SQL headers and logs | **State at `audit_at`.** Use a snapshot only if its own time `<= audit_at`; for each resource take the latest eligible snapshot |
| Activity `event_time` | `system_activity.csv` | Claims and flow events. Ignore any row with `event_time > audit_at`. A row can be cited by its `activity_id` if it is eligible |

Rules:
1. **Comparison is `<=`.** Equal to `audit_at` is allowed. Sample case_11 cites `evidence_03` (captured 2026-10-01T12:00:00Z) and its `audit_at` is the same instant.
2. **Parse every time to UTC datetimes** before comparing (all values here end in `Z`); do not compare strings.
3. **If timestamps conflict**, take the stricter reading by default: a file whose manifest time is after `audit_at` is neither cited nor used for state, even if it contains an older snapshot. **This default is an assumption, since the spec does not cover it. Test it against the 32 samples** and change it in the one function if the samples disagree.
4. **Never cite an item that is itself ineligible**, and never let an ineligible item change the status.
5. Write unit tests for this function first, including: equal timestamps, a late manifest date with an early inner snapshot, and an activity row just after the cutoff.

---

## 3. Architecture

Prefer deterministic code for everything that can be done with it. Use an LLM only where code struggles.

```
requests
   |
   v
[1] Classify request (deletion or not)          <- LLM/multilingual, plus CLASSIFY_REQUEST activity as a hint
   |
   v
[2] Resolve identity                            <- user_identities + user_audit_log
   |       (all emails, phones, email hashes, user_id, linked resource_ids)
   v
[3] Gather candidate evidence                   <- activity rows + evidence files, filtered by audit_at
   |
   v
[4] Extract state of each resource at audit_at  <- SQL via sqlite, JSON, logs, txt; pdftotext for PDF, tesseract OCR for PNG (vision model fallback only)
   |
   v
[5] Apply deletion_rules                        <- decide delete/redact/anonymize/retain per record
   |
   v
[6] Detect data flows and restore risks         <- sync, import, restore activity vs. disable/block events
   |
   v
[7] Decide status and build steps               <- deterministic ordering and numbering
   |
   v
[8] Validate and write output.csv
```

### Stage notes

**[1] Classify request.** Requests are written in many languages (English, Spanish, French, Portuguese, Korean, Japanese and others). A keyword check does not work: 43 requests had no English deletion keyword but are clearly deletion requests in other languages. Use Jev as the initial classifier. Add a fallback model only if testing shows it is needed (see Section 3A). Many requests share the same template, so classify each distinct text only once and cache the result. Cross-check with `CLASSIFY_REQUEST` rows ("classified ... as non-deletion") in the activity log. NOT_APPLICABLE cases output `[]`.

**[2] Resolve identity.** Work per `case_id`, not per email (one email appears in two requests). Match the request email against current emails and against `old_value` / `new_value` in the audit log, to get the `user_id`. Then collect every email, phone and email hash the user has ever had, because older systems may still hold old values. Only use audit-log rows up to `audit_at`.

**[3] Gather evidence.** Find activity rows and evidence files that mention any of the user's identifiers or resource IDs. `evidence_files.csv` does not say which user a file is about, so match by file contents. `LINK_RESOURCE_IDENTITY` rows in the activity log link resource IDs to emails and user IDs and may help. **(verify)**

**[4] Extract state.** One extractor per format:
- SQL: load each file into SQLite and query. Compare primary vs. replica tables to find replication drift (case_05 is exactly this).
- JSON snapshot bundles: read `data_store`, `collection` and `records`.
- Logs and text: parse lines with regex.
- PDFs: `pdftotext -layout`. Images: `tesseract --psm 6` OCR, then match IDs, emails and names in the text (noisy OCR is fine if the IDs come through). Use a vision model only if OCR misses IDs. Cache results so each file is read only once.

**[5]/[6] Rules and flows.** For each record that mentions the user, compare its current state with what the rules require. Do not trust `reported_result`. A SUCCESS in the log does not mean the record is gone. For data flows, a flow counts as active unless a later DISABLE_DATA_FLOW succeeded (and the evidence agrees). For backups, look for restore paths without a block.

**[7] Status.**
- NOT_APPLICABLE if the request is not a deletion request.
- INCOMPLETE if any record violates its rule, any flow is active, or any restore path is open.
- COMPLETE otherwise (and every required retained record still exists).

---

## 3A. Model strategy (decided)

Principle: plain code does everything it can. Models are used only for the two jobs code cannot do well: understanding multilingual request text, and reading any image that OCR cannot handle.

### Models and roles

| Job | Model | Why |
|---|---|---|
| Classify request (deletion or not) | **Jev** (TypeSafe "System 1" model), first pass | Built for classification and decisions; returns a choice, probabilities and a confidence value through an API |
| Fallback, **only if** the Jev test shows it is needed (for example weak on the 5 non-English templates) | One general model via the **NVIDIA API** (optional) | Keep to one model behind the wrapper so `usage_report.md` stays simple |
| Read PDFs and screenshots | **Code first:** `pdftotext` for PDFs, `tesseract` OCR for PNGs. A vision model via the NVIDIA API only as a fallback if OCR misses IDs | Review reports the PDFs extract cleanly and OCR still catches IDs and emails (verify on all 15 files). Jev takes text/JSON only |
| Everything else (identity, SQL/JSON/log parsing, rules, step building, validation) | **No model** | Deterministic, free, same output every run |

### How Jev is used
- Send each distinct request text as a **Choice** question, for example: "Does this request authorize deletion?" with options `deletion`, `access`, `correction`, `export`, `marketing_opt_out`, `other`.
- Accept the answer if confidence is above a threshold (tune it on the samples).
- Below the threshold, either ask one fallback model (only if testing shows Jev needs it) or mark the case `needs_review` (an internal state, not an output status; see Section 3C). Do not build a multi-model cascade; the job is small.
- Only 10 `CLASSIFY_REQUEST` rows ("... as non-deletion") exist in `system_activity.csv`. Use them as a **cross-check**, not as the main signal or a tiebreaker.
- **First, a 10-minute test call to Jev** on the sample texts and the 5 non-English templates before building anything around it. The API behavior is unconfirmed, and the README allows any model, so you are free to swap it out.

### Language caveat
- Reported (second-hand, **verify against the Jev docs**): English is the best language; Korean, Japanese, Chinese and Hindi are supported; accuracy outside English may vary.
- The dataset also has Spanish, French and Portuguese requests, which were **not** on that list. Test them explicitly.
- Test plan: run Jev on all 32 sample requests (all are deletion requests, so all should come back as `deletion`), plus every distinct non-English template in `deletion_requests.csv`. Record any misses in `evaluation_report.md` under "failures found".

### Build these in from day one
1. **One model wrapper** (`code/models.py`). The rest of the code calls things like `classify_request(text)` and `read_image(path)`; the wrapper decides which model handles it. Swapping a model should not touch the audit logic.
2. **A cache** keyed by the input text or file hash. Each distinct text or file is sent to a model once. Saves cost and tokens, and makes re-runs fast and repeatable.
3. **A usage counter per model**: calls, input tokens, output tokens, estimated cost. This feeds `usage_report.md` directly (per-model and overall totals are required).
4. **Fallback and failure handling**: timeouts, retries (limited), and a safe default when a model fails (mark the case for review rather than guessing silently).
5. **Determinism**: temperature 0 where the model allows it; save the model's answers in the cache so the final `output.csv` does not change between runs.

### Open questions to settle first
- Jev token counts: **resolved (per the Jev API page, verify with a real call).** Responses include `usage.input_tokens` and `usage.output_tokens`; record the actual values from every response in the usage counter. Still to verify: pricing (the page says output tokens are currently free and does not state an input price), rate limits (not mentioned), and account access.
- Jev confidence is a 0 to 1 score where higher means more certain. It is **not** a measured probability of being correct, so test its accuracy on labeled requests (the 32 samples plus hand-labeled tricky English non-deletion texts) before choosing a threshold. `noul` (true/false) answers return a probability instead, where values near 0.5 mean uncertain.
- NVIDIA API: which models are available, which accept images, rate limits, and how tokens and cost are reported.
- Does any image still need a vision model after `tesseract` OCR? Decide per file, only for IDs that OCR misses. (Jev's models page lists input as text only for `jev-1.14.0`, `jev-1.13.0`, `jev-latest` and `jev-preview`. An API page mentioned image assets needing a vision-language model, which conflicts; treat Jev as text-only unless a real call proves otherwise.)

### Secrets
- Keep the Jev key (`TYPESAFE_API_KEY`) and any NVIDIA key in **environment variables** or an uncommitted `.env` file (add `.env` to `.gitignore`).
- Never paste keys into chat, code, config, `log.txt`, the reports or `code.zip`.

---

## 3B. TypeSafe agent skill (OPTIONAL, safe to skip)

A reviewer suggested dropping this: it is not part of the submission, and installing a third-party skill into your coding agent is extra risk for little gain. The Jev API can be used without it. Keep this section only if you decide you want it.

Source: https://docs.typesafe.ai/agent-skill (summarized from the docs page; re-check it before relying on the details).

**What it is:** a drop-in skill for coding agents (Claude Code, Codex and others). It teaches the agent about the TypeSafe/Jev API: the question types (Choice, Score, Noul), design patterns, and good practice for writing evaluations. It helps the agent that is writing your code; it is **not** part of the program you submit.

**Install (pick one method only, to avoid duplicate copies):**
- Claude Code:
  ```bash
  claude plugin marketplace add typesafe-ai/skills
  claude plugin install typesafe@typesafe-ai
  ```
- Other agents: `npx skills add typesafe-ai/skills --skill typesafe-ai` (project-local by default; `-g` for global).
- Manual: copy the whole `skills/typesafe-ai` folder, including its reference files, into the agent's skills directory.

**Use it:**
- Claude Code: `/typesafe:typesafe-ai`. Other agents: say "use the TypeSafe skill" in the prompt.
- Update later with `claude plugin marketplace update typesafe-ai` then `claude plugin update typesafe@typesafe-ai` (restart or `/reload-plugins`), or `npx skills update`.
- A stale skill can make the agent invent request/response fields. If you see that, update the skill and retry.

**Authentication:** export the key as `TYPESAFE_API_KEY` (keys are created at https://console.typesafe.ai/keys). Never paste the key into chat, code or `log.txt`.

**Good practices from the docs, applied to this project:**
- Talk through the plan with the agent and review it before it implements anything.
- Keep all Jev questions, answer options and thresholds in **one file** (`code/questions.py`) so they are easy to review.
- Do not accept the agent's assumptions without checking them against the samples.
- Use a confidence threshold only where needed. If you just want the best option, take the highest-confidence one.
- Tuning: a threshold that is too high causes false negatives; too low causes false positives. If routing looks wrong, make the question more specific.

**Cheap experiments first:** before building the classifier, run a few test queries on the sample request texts (including Spanish, French, Portuguese, Korean and Japanese templates) and compare Jev's answers with what we expect (all 32 samples are deletion requests).

**Caution about third-party skills:** a skill is a set of instructions your coding agent will follow. Read its `SKILL.md` before installing, install it project-local, and do not let it change anything outside the project.

**Not covered by that page (look in the Quick Start, primitives and cookbook docs):** API request/response schemas, endpoints, rate limits, pricing, and whether token counts are reported. These answer the open questions in Section 3A.

---

## 3C. When classification is still uncertain

- `needs_review` is an **internal state only.** The output still has just the three allowed statuses: `COMPLETE`, `INCOMPLETE`, `NOT_APPLICABLE`. Never write `needs_review` to `output.csv`.
- If a request is still unresolved after Jev (and the one optional fallback model, if used), write the unresolved `case_id`s with the request text to a review list.
- **The final generation step stops** (non-zero exit, with the list printed) while any case is unresolved. It must not silently guess and write a possibly wrong row.
- A human resolves each case by reading the request text and recording a decision for the **classification only**. Keep these decisions in a small, visible file and describe them in the README. Do not use organizer-only data, and do not copy sample answers into the decision file.
- In tests, a mock classifier labels the sample texts as deletion requests. The production code has no `case_id` branches and classifies every request normally.

---

## 3D. Evidence-completeness gate (unknown is not the same as absent)

The same protection as Section 3C applies to evidence. A parser that finds nothing must never be read as "the record is gone".

- **Three states for every fact:** `PRESENT`, `ABSENT`, `UNKNOWN`. Extractors return `UNKNOWN` when they fail, time out, hit an unparseable file, or when the needed text cannot be read.
- **When "nothing found" may count as `ABSENT`:** only if the eligible source that *should* contain the record was parsed successfully (for example, a snapshot table was read and has no row for that resource). Evidence that a record is absent must come from such a source; a file that could not be read proves nothing.
- **Track failures separately** from confirmed violations. Keep a list of extraction failures per file (file id, reason) and a list of facts that remain `UNKNOWN`.
- **Block affected cases.** If a required fact for a case stays `UNKNOWN` (an eligible file failed to parse, or no eligible evidence establishes a resource's state), add the case to an internal audit-review list with the reason.
- **Final generation stops** while that list is not empty, with the case ids and reasons printed. It must not produce a row based on a guess.
- **Resolving a blocked case** means fixing the extractor or the matching logic (or documenting a verified reason the file is irrelevant), then re-running. Never edit output rows by hand.
- A `COMPLETE` answer needs eligible evidence that proves each required state. If none exists, the case is blocked, not completed.
- Like `needs_review`, this is an internal state only. Output statuses stay `COMPLETE`, `INCOMPLETE` and `NOT_APPLICABLE`.

---

## 3E. Findings from a second review, and how the plan handles them

Checked against the data where noted; the rest are design decisions.

**Checked in the data**
- **Samples cite only `evidence_` IDs** (75 citations across the 32 samples; no `activity_` or `audit_` IDs). None cites a file captured after its `audit_at`. This supports the strict timestamp rule, but it does not prove how inner snapshots in late-captured files should be treated. The hidden answers may use `activity_`/`audit_` IDs, so find out in Milestone 0 whether a rule is visible.
- **Old-email identity resolution is safe in this data.** All 100 old-email cases resolve, and none has an email-change event dated after its `audit_at`. Keep the "at or before `audit_at`" rule anyway, and make sure a request email that matches an old value still resolves.
- **All 24 SQL files load in plain SQLite**, but the same table names (for example `customer_profiles`) appear in 11 different files. So load **each file into its own in-memory database** and tag every extracted row with `(file_id, database role, captured_at)`. Never merge files into one database.
- **Case IDs are not zero-padded** (`case_33` to `case_550`), so alphabetical order (`case_100` before `case_33`) differs from the order in `deletion_requests.csv`. The spec says only "sorted by `case_id`", and the blank template has no rows to copy. Decision: write rows in numeric case order (the same order as the input file), and note this in the README. If the official submission page states a sort rule, follow that instead.
- **JSON format:** the samples use compact JSON (no spaces) with keys in alphabetical order. The grader ignores key order and whitespace; use `json.dumps(steps, separators=(',', ':'), sort_keys=True)` for consistency, written with the standard `csv` writer so quotes are escaped.

**Design decisions**
- **Evidence selection depends on the fact being established, not on one universal rule.** Do not simply pick the newest file or always prefer the primary database: a primary may show a record deleted while a replica still holds it, and the replica's row is a **finding**, not something to discard. Keep every eligible observation for a resource (source, role, time, state), including conflicting ones, and let the fact decide what is cited: a leftover copy cites the source that shows it; an absence cites a successfully parsed eligible source that should contain the record and does not (Section 3D); a retained record cites the register or snapshot that shows it. Use the 32 samples to learn the output conventions, but do not assume they cover every pattern in the hidden cases.
- **Manifest vs. inner timestamp:** the strict rule in Section 2B can starve a case if a late-captured file is a periodic archive of older snapshots. Test it on the samples in Milestone 1. If a case ends up blocked by the Section 3D gate, revisit the rule in the one function, with evidence.
- **PDFs and screenshots (only 15 files):** run `pdftotext -layout` and `tesseract --psm 6`, **read all 15 outputs yourself**, then write structure-aware parsers for those exact layouts. Screenshots may show tables of several users and resources, and OCR can scramble which status belongs to which row, so do not rely on a blind regex. Check alignment against the images. Do the PDFs and PNGs in Milestone 4, not last: some samples may depend on screenshot evidence.
- **One explicit predicate per conditional rule**, in `code/rules.py`, with the evidence fields it needs written next to it:
  - `SUPPORT_ATTACHMENT` (belongs only to the subject) vs `SUPPORT_MESSAGE` (shared customer/agent/order context): decide from ticket participants, shared-context flags and attachment ownership in the support logs, JSON exports and the support console screenshot.
  - `ANALYTICS_PROFILE` and `PRODUCT_TELEMETRY` ("still attributable"): define exactly which fields make a record attributable (user id, email, hash, phone, other direct identifiers) and which mean it is properly anonymized.
  - `SECURITY_AUDIT_LOG` (within retention) and `LEGAL_HOLD_RECORD` (hold active): parse the retention end dates from the two retention PDFs and compare with `audit_at`.
- **Offline reproducibility, with care.** Graders may run `python3 code/main.py` without network access or your API keys, so a populated model cache in `code/cache/` helps. But the rules forbid hardcoded answers and case-specific shortcuts, so:
  - **First confirm that shipping precomputed model responses is permitted** under the event rules (ask the organizers or check the submission page). If it is not, ship an empty cache and document the live-call setup.
  - If allowed, the cache holds **only model-derived request classifications** (keyed by a hash of the request text, with the label, confidence and usage metadata). It must **not** contain final audit verdicts, steps, raw customer identifiers or copied sample answers. Never store keys.
  - **Do the final full run with the cache cleared**, so the token and cost numbers in `usage_report.md` come from real API calls. Record **live calls and cache hits separately** (calls, input and output tokens), and report only live calls as usage. A later run served from the cache must not be reported as if it used tokens.
- **Run order after Milestone 0:** build the deterministic core and all 15 PDF/PNG extractions first, then run Jev on the 375 distinct texts, check them against the 10 `CLASSIFY_REQUEST` rows and the tricky English phrasings ("do not close", "without removing"), commit the cache, then produce `output.csv` and the reports.

---

## 4. Build order (milestones)

0. **Reverse-engineer the 32 samples (about 30 minutes, before any pipeline code).** Write a quick inspection script over `sample_deletion_requests.csv` and `sample_output.csv` to pin down, from the answers themselves: (a) the exact category to `system_id` table and the `resource_id` prefix to `system_id` table; (b) which "already compliant" records appear in VERIFICATION for COMPLETE vs. INCOMPLETE cases (diff the verified resources against everything linked to that user in `system_activity.csv` and the evidence); (c) which source the sample answers cite for each kind of fact (a leftover replica row, a deleted primary row, a retained audit record, an active flow, and so on); (d) whether any sample cites an `activity_id` or `audit_id` (see Section 3E, none do so far). Write the findings down; they drive the rest of the build.
1. **Setup.** Python entry point `code/main.py`; read all CSVs; a helper for time filtering by `audit_at`. **Keep sample labels out of production code.** Build the classifier behind an interface, and in the **test harness** plug in a mock classifier that says "deletion request" for the 32 sample texts. That lets the whole pipeline be built and tested with no model, while the production pipeline contains **no branches on `case_id` or any other case-specific shortcut** (the submission rules forbid them). The sample evidence is in the same manifest, so the samples run end to end.
2. **Identity resolver.** Test it on the 32 samples.
3. **Write the step builder and sorter first.** Feed it hand-made findings and confirm it reproduces `sample_output.csv` ordering. This isolates the output format from the detection logic.
4. **All local extraction, simplest first:** SQL and JSON, then text and logs, then **PDFs with `pdftotext -layout`** (do these early: the retention and legal-hold registers affect policy decisions), then **screenshot OCR with `tesseract --psm 6`**, and finally **read all 15 extracted PDF/image outputs yourself** and fix the parsers against what you see. Only the vision-model fallback is left for later (6b).
5. **Detection logic**, one case type at a time, using samples as tests: leftover account (case_05), search index (case_06), support attachment (case_07), export link (case_08), historical email (case_10), tombstone, data flow, restore risk.
6. **After the samples pass with no model:** quick Jev test call, then the model wrapper, cache and usage counters, then the **request classifier** (Jev, one fallback model only if needed) and NOT_APPLICABLE handling. Test on the 32 samples, the 5 non-English templates, and the tricky English non-deletion texts.
6b. **Vision-model fallback only**, for any image where the OCR in milestone 4 still misses IDs. Skip it entirely if OCR is enough.
7. **Full run** on all 518 requests; run the validator.
8. **Evaluation scripts and reports**; packaging.

---

## 5. Evaluation (required deliverable)

Build `code/evaluation/main.py` to compare predictions against `sample_output.csv` and report:
- Status accuracy (per case).
- Step-level accuracy (does each predicted step exist in the answer?).
- Field-level accuracy (`system_id`, `resource_id`, `operation`, `state`, `evidence_id`).
- Sequence accuracy (is the order correct?).

Also required:
- At least 3 extra test cases written by you (for example: a user with a changed email and an old copy remaining; a NOT_APPLICABLE marketing opt-out; a tombstone that still has a phone number).
- A "failures found and improvements made" section, filled in as you iterate.

Reports go in `code/evaluation/evaluation_report.md` and `code/evaluation/usage_report.md`.

---

## 6. Validation checklist for `output.csv`

- Header is exactly `case_id,deletion_status,steps_json`.
- 518 rows, one per request, in **numeric case order**: sort key `int(case_id.split('_')[1])`, which is the same order as `deletion_requests.csv`. One function applies this key, a test covers it (for example `case_33` before `case_100`), and the README states it. If the official submission requirements say otherwise, change that one key.
- `deletion_status` is one of the three allowed values.
- `steps_json` is valid JSON; `step_no` starts at 1 with no gaps.
- Every operation/state pair is from the allowed table.
- NOT_APPLICABLE rows have `[]`.
- Remediation steps have empty `evidence_id`; findings and COMPLETE verifications cite an ID that exists and is not later than `audit_at`.
- Output is deterministic: running twice gives identical files.
- No case is left in `needs_review`, and no case is blocked by the evidence-completeness gate (no `UNKNOWN` required facts, no unresolved extraction failures).
- No row has a status outside the three allowed values, and the production code contains no `case_id` branches.

---

## 7. Deliverables checklist

- [ ] `code/` with runnable solution, prompts and config
- [ ] `README.md` with setup and run instructions (`python3 code/main.py`)
- [ ] `code/evaluation/evaluation_report.md`
- [ ] `code/evaluation/usage_report.md` (for the final full run: providers and model names (Jev, NVIDIA models), calls, input/output tokens, total and average per request, estimated cost; per-model and overall totals; note how Jev tokens were measured if it does not report them)
- [ ] `output.csv` in the repo root
- [ ] `log.txt` as the chat transcript
- [ ] `code.zip` without `dataset/`, virtual environments, caches, nested archives or secrets

---

## 8. Rules to follow

- Use only files under `dataset/`. No organizer-only files, no hardcoded answers, no case-ID shortcuts.
- Read API keys (Jev, NVIDIA) from environment variables only; never commit them or paste them in chat.
- Log every conversation turn in `log.txt` (the repo's `AGENTS.md` explains the format).
- Treat all activity results and reported statuses as claims, not proof.

---

## 9. Risks and open questions

| Risk | Idea |
|---|---|
| Evidence in images/PDFs is hard to parse | `pdftotext` for PDFs (required: retention and legal-hold registers), OCR for images, vision model only as a fallback; cache results |
| Conditional rules need judgment (shared context, attributable, retention, legal hold) | Read the relevant evidence per condition; write down each decision rule; test on every sample that touches it |
| Decoy records about other people | Match strictly on user identifiers and resource IDs, not partial name matches |
| Deciding what "already compliant" records to include in verification | Learn the pattern from samples; test on all 32 |
| Time cutoffs | Filter every source by `audit_at`; unit-test with a case where later evidence exists |
| Sync/restore logic is subtle (flow disabled, then re-enabled?) | Build a per-resource timeline and check state at `audit_at` |
| NOT_APPLICABLE has no samples | Write your own test cases; use `CLASSIFY_REQUEST` rows as a cross-check |
| Jev is weaker outside English; Spanish/French/Portuguese not on its stated language list | Test every distinct template; fall back to a general model on low confidence |
| Jev token usage | Resolved per the Jev API page: record `usage.input_tokens` and `usage.output_tokens` from each response; confirm with one real call |
| NVIDIA model may not support images | Confirm image input before choosing it; otherwise pick a different vision model |
| Model answers change between runs | Temperature 0, cache every answer, commit to one final run for `output.csv` |
| API keys leaking into submission | Env vars or `.env` only; `.env` in `.gitignore`; scan the zip before submitting |

---

## 10. Suggested file layout

```
code/
  main.py                # entry point: runs the pipeline, writes ../output.csv
  data_loader.py         # reads CSVs, time filtering
  identity.py            # identity resolution
  classify.py            # deletion vs. non-deletion
  models.py              # wrapper for Jev + NVIDIA models: routing, cache, usage counters
  cache/                 # saved model classifications only (see Section 3E for what may be committed)
  questions.py           # all Jev questions, options and confidence thresholds in one reviewable file
  extractors/            # sql.py, json_records.py, logs.py, text.py, image_pdf.py
  rules.py               # deletion_rules mapping
  audit.py               # state per resource, flows, restore risks, status
  steps.py               # step builder, sorting, numbering
  validate.py            # output checks
  evaluation/
    main.py              # compare to sample_output.csv
    evaluation_report.md
    usage_report.md
README.md
```
