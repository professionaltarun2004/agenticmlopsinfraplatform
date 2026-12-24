# Checkpoints

## Questions
- **Done:** Created `QUESTIONS.md` with eight unresolved product, infrastructure, permission, and safety questions.
- **Verified:** Checked the question set against the transcript themes and local skill rules; no runtime checks apply.
- **Open/Assumptions:** Answers are needed before selecting implementation behavior.
- **Next:** Compare pilot scope and later extensibility.

## Research
- **Done:** Created `RESEARCH.md` comparing a local/Docker Compose pilot with later extensibility and documenting anti-overengineering boundaries.
- **Verified:** Kept provider examples at the contract seam and identified transcript gaps.
- **Open/Assumptions:** Operator workflow and direct-local versus Compose baseline remain undecided.
- **Next:** Specify lifecycle, handoffs, approvals, and data boundaries.

## Specification
- **Done:** Created `SPEC.md` with a 12-stage lifecycle, inferred markers, handoff contract, approval state machine, and dummy-data/non-production limits.
- **Verified:** Marked inferred lifecycle labels; reviewed the specification against `skills.md` and the transcript summary.
- **Open/Assumptions:** Agent isolation enforcement and approval invalidation semantics need owner decisions.
- **Next:** Add declaration-only provider contracts.

## Contract stubs
- **Done:** Added `src/contracts/` type declarations for `DataSource`, `Trainer`, `Tracker`, and `Registry`.
- **Verified:** Inspected signatures and docstrings; no runtime, training, connector, or API implementation was added. No tests were requested or run.
- **Open/Assumptions:** Serialization, error typing, compatibility, and provenance requirements need approval.
- **Next:** Review the framing and resolve the three approval assumptions listed in the final summary.

## Final summary
- **Done:** The initial framing and contract layer is present in `QUESTIONS.md`, `RESEARCH.md`, `SPEC.md`, and `src/contracts/`.
- **Verified:** Files conform to the requested scope.
- **Open/Assumptions:** Product boundary, approval authority/semantics, and agent isolation model remain the main implementation blockers.
- **Next:** Obtain approval on these assumptions before implementation begins.

## V1 defaults applied
- **Done:** Replaced the eight open questions with user-approved V1 decisions; updated `SPEC.md` for the local churn workflow, read scope, persistence, approvals, idempotent ingestion, LLM guardrails, and acceptance; extended contract declarations with plan hashes, approvals, cost limits, and ingestion deduplication.
- **Verified:** Reviewed the changed scope and declarations; `git diff --check` completed without whitespace errors. No tests or runtime behavior were added or run.
- **Open/Assumptions:** Numeric external-spend and LLM token/cost caps still need values; executable sub-agent isolation needs an enforcement decision.
- **Next:** Approve the remaining blocking decisions before enabling external or sub-agent execution.

## Contract and approval gate layer
- **Done:** Added typed plan/approval models and deterministic SHA-256 plan hashing; implemented dry-run planning, exact-hash approval checks, and recursive sensitive-key redaction; added a no-I/O dry-run mock source and approval-gate tests.
- **Verified:** `python -m unittest discover -s tests -p 'test_approval_gate.py' -v` passed all 6 tests. `git diff --check` reported no whitespace errors.
- **Open/Assumptions:** Cost and token caps still require concrete values before real cost-bearing or LLM calls; mock source is for dry-run verification only.
- **Next:** Review and approve limits before implementing any live provider path.
