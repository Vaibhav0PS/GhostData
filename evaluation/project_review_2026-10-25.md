# Independent project review — 25 October 2026

The project has a useful modular foundation, but it is not ready to claim a fully evidence-backed deletion audit. The biggest improvements concern correctness and provenance, rather than runtime or adding more model calls.

## What was checked

Reviewed the supplied Antigravity summary, application source, tests, participant-facing data, reports, saved output, and archive contents. Organizer-only truth was not used. No live model requests were made. Tests and reruns disabled API access through the application's configuration and suppressed classification-cache writes. Submission output and implementation files were not changed.

| Check | Independently observed result |
|---|---|
| Existing unit tests | 46/46 pass |
| Public sample deletion status | 32/32 correct |
| Exact public sample step sequence | 25/32 correct, 78.125% |
| Existing evaluator's field metric | 738/1,158, 63.73%; see metric limitation below |
| Existing custom evaluations | 3/3 pass |
| Full evaluation rerun | 518 cases; predictions match saved output |
| Saved output status distribution | 157 COMPLETE, 351 INCOMPLETE, 10 NOT_APPLICABLE |
| Saved output | 518 unique expected case IDs; 2,890 steps; individual step schema and numbering checks pass |
| Citation cutoff scan | One late evidence-file citation: case_45 |
| Classification cache | 398 TypeSafe-Fallback entries and 3 TypeSafe entries |
| code.zip | 48 entries; corresponding workspace files match archive contents |

Full-dataset accuracy cannot be established from valid formatting or agreement with the saved predictions. Only the 32 public samples provide reference answers for this review.

## Priority findings

### P1 — Future evidence appears in the submitted output

`code/audit_engine.py:372–383` adds analytics records after determining a case is COMPLETE, without applying the earlier time filters. The verification code then falls back to unfiltered observations if its filtered list is empty.

Reproduced in existing output: case_45 verifies analytics_9246 using evidence_06, captured on 2026-09-18T11:55:24Z, although its cutoff is 2026-09-06T09:00:00Z. This directly violates the supplied time contract.

Other time-sensitive paths also need attention: account precomputation only checks capture time against requested_at, catalog links and worker-event mappings are built globally, and identity resolution includes current snapshot fields without checking updated_at.

**Improve:** enforce one eligibility predicate for identity links, activity, observations, and final citations. Reject any emitted proof that is unavailable at the case cutoff. Add a regression test where future evidence cannot change an earlier answer.

### P1 — Unknown identity or missing evidence can become COMPLETE

`code/audit_engine.py:315–316` assigns ABSENT when a resource has no observations. At lines 363–364, an empty evaluation set becomes COMPLETE. Complete verification can then use an unrelated selected file or the hardcoded evidence_54 fallback at lines 428–446.

Reproduced with a synthetic deletion request for an unresolved identity: the engine returns `COMPLETE` and `[]`.

**Improve:** track unresolved identity, unknown state, and proven absence separately. Require an identified subject and scoped, eligible proof for every COMPLETE verification. Surface unresolved audits internally or fail validation instead of inventing a compliant result; do not add an unsupported submission status.

### P1 — Screenshot facts are hardcoded rather than extracted

`code/extractors/screenshot_extractor.py:16` defines fixed subject identifiers, resource IDs, and states per evidence ID. At line 389, the extractor chooses those records by file_id after checking only that the image can be opened.

Reproduced: a blank 20×20 white PNG supplied as evidence_04 returns account_5762 as PRESENT. Unknown screenshot IDs return UNKNOWN. This is a dataset-specific shortcut and does not substantiate the report's claim of zero hardcoded shortcuts.

**Improve:** extract actual pixels with OCR or a vision model, preserve row and column associations, and validate the extracted fields. If extraction is cached, bind the cache to image content and extractor version rather than evidence ID alone.

### P1 — Account and analytics associations can select the wrong person

`code/audit_engine.py:108–110` assigns anonymous analytics to the first unmatched user in a date batch. Lines 190–206 assign accounts using numeric case order and activity order, reuse the last candidate, or derive an account ID from a user-number suffix. These associations are not explicit identity evidence.

The public benchmark already exposes a wrong resource: case_23 verifies account_7015 instead of the reference account_410. Removing literal case_id branches does not eliminate this dependency on dataset ordering.

**Improve:** require explicit identifiers, historical identity links, or documented relationships. Track provenance for every association. Add tests that shuffle request and activity rows and rename case IDs while preserving the underlying facts.

### P1 — Latest observation can hide a surviving replica

The drift detector records conflicting states, but `code/audit_engine.py:309–313` ultimately chooses a single latest observation across copies. Appending the PRESENT observation again does not prevent a newer primary observation from winning.

Reproduced with a synthetic replica PRESENT on September 5 and primary ABSENT on September 6: the engine returns COMPLETE and cites only the primary.

**Improve:** maintain state per system, resource, and replica, then require every relevant copy to comply. Distinguish historical changes on one copy from conflicting current states across different copies.

### P1 — Policy logic does not fully implement the supplied rules

The CSV is loaded, but the policy evaluator uses resource-prefix branches rather than consuming those rules. Reproduced policy calls:

- An email delivery log with exposed PII produces DELETE_RECORD, although rule_11 requires REDACT.
- An ABSENT security audit record is marked compliant and receives VERIFY_RECORD_PRESENT.
- An ABSENT account tombstone is marked compliant and receives VERIFY_RECORD_REDACTED.

Retention deadlines are extracted but are not evaluated by this policy function. The engine's PII check at line 313 omits names and other direct identifying fields. Legal and object resources are also globally excluded at lines 262–265, rather than being assessed by applicable policy.

**Improve:** represent category, retention/hold conditions, required fields, and observed state explicitly. Test retained-record absence, expired retention, name-only tombstones, and email-log redaction. Preserve the distinction between keeping a record and proving that it exists.

### P1 — Offline classification can misread authorization

`code/models.py:146–185` prioritizes broad non-deletion phrases, then uses broad deletion keywords. Reproduced:

- “Delete my account and stop promotional emails.” → MARKETING_OPT_OUT.
- “Remove the incorrect phone number and replace it with my new number.” → DELETION.
- “How do I delete my account?” → DELETION, treating an informational question as authorization.

The classifier sets needs_review, but the audit engine does not act on it. The 32 public samples are all deletion requests, so 100% sample status accuracy cannot demonstrate negative-intent accuracy.

**Improve:** test explicit authorization, negation, mixed requests, informational questions, and multilingual non-deletion requests. Make live, offline, and failed-classification modes explicit. Route uncertainty to an internal review/error path instead of presenting it as a confident answer.

### P2 — Usage counters mix local computation with model telemetry

`code/models.py:190–208` fabricates token counts for local keyword classification and records them as model calls and estimated costs. Reproduced with API access disabled: three local classifications report three TypeSafe calls and 446 tokens. API errors are silently swallowed; fallback results enter the same text-only cache, so restoring an API key need not cause those requests to be reclassified by Jev.

The Antigravity cost explanation also contains a mathematical error: $0.013 ordinarily rounds to $0.01 at two decimal places. Currency rounding cannot explain zero request and token counters. Under the report's own assumption of $1 per million input tokens and free output tokens, 11,460 input tokens would cost $0.01146, not $0.013. This arithmetic does not verify the provider's current pricing.

The reported 19-call benchmark totals exactly multiply the one-call smoke-test usage; raw per-call records are needed to substantiate those totals. The review did not authenticate the dashboard, verify the earlier live calls, or establish a provider ingestion delay.

**Improve:** record actual response usage, request IDs, resolved model, cache source, fallback count, and errors separately. Include model/prompt/version and execution mode in cache keys. Persist a run manifest tying usage to the generated output hash. Label estimates clearly.

### P2 — Evaluation and packaging claims need reconciliation

- README lines 153–154 claim 100% sequence, step, and field accuracy, contradicted by the rerun.
- The duplicate report under code/evaluation/ also retains the contradicted 100% sequence, step, and field claims.
- The root evaluation report lists 160 COMPLETE and 348 INCOMPLETE, while the saved output has 157 and 351.
- All seven public sequence mismatches omit a required retained security-record verification: cases 09, 18, 20, 23, 24, 29, and 30. Case_23 also contains the incorrect account association above. Repair the underlying resource discovery and provenance; do not insert reference answers.
- `code/evaluation/evaluate_samples.py:61–77` scores every field as wrong when a case has a step-count mismatch, even when most steps match. Its step_matches variable is unused, so it does not actually compute the advertised step-level metric.
- The three custom checks are two non-deletion requests and one existing-subject audit, rather than the four broader synthetic scenarios described in the README.
- The archive includes `code/cache/classification_cache.json`, contrary to the pasted summary's “excluding caches” claim. `.env.example` is also present, which is a template rather than the credential-bearing `.env`; these should not be conflated.

**Improve:** retain strict sequence accuracy, add explicit step precision/recall and a documented aligned-field metric, and generate documentation from the same run results. Build the archive with an explicit allowlist and reproduce output from a fresh extraction with a clearly selected execution mode.

## Further improvements

Remediation ordering in `code/steps.py:204–210` uses operation and alphabetical order. It stops flows before record actions but does not model downstream-before-source dependencies. Build a dependency graph and use a stable topological order where relationships require it.

Resolve default dataset/output/cache paths from the repository root, pin tested dependency versions, and expose offline/live mode through CLI options. Add a final output validator that checks citation eligibility and proof coverage as well as formatting.

## Recommended order of work

1. Fix future-evidence leakage, false COMPLETE results, and replica aggregation.
2. Replace ungrounded identity associations and screenshot lookup tables.
3. Complete policy and authorization handling.
4. Repair the seven public sample mismatches through general logic and add independent adversarial regression cases.
5. Correct telemetry and evaluation metrics; regenerate reports and the archive from one reproducible run.

The current modular structure, typed evidence records, step validation, deterministic serialization, and passing tests provide a useful base for these changes. A higher model budget alone will not resolve the identified correctness defects.
