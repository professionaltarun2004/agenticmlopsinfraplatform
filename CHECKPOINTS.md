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

## Direct test invocation fix
- **Done:** Made `tests/test_approval_gate.py` add the repository root to imports when invoked as a standalone script.
- **Verified:** Direct script invocation and unittest discovery both pass all 6 tests; `git diff --check` reported no whitespace errors.
- **Open/Assumptions:** None for test invocation.
- **Next:** None.

## Local churn workflow
- **Done:** Added local CSV/Parquet loading and data checks, a deterministic sklearn baseline/challenger trainer, a secret-safe local tracker, an approval-gated workflow runner, and end-to-end tests.
- **Verified:** `test_e2e_local_run.py` passes in direct and unittest modes (2 tests); `test_approval_gate.py` passes (6 tests); `git diff --check` reported no whitespace errors.
- **Open/Assumptions:** Feature missing values are imputed by the challenger pipeline; duplicate rows are reported and retained. Runs persist locally beneath the configured `runs/` path.
- **Next:** Review the local workflow output and decide whether duplicate rows should block or be removed before training.

## Connector extensibility and quarantine
- **Done:** Added a read-only SQLite `DataSource`, connector safety manifests, frame/schema mutation checks, secret-safe summary/log checks, manifest admission gates, runner integration, and rogue connector tests.
- **Verified:** All 13 tests pass, including five rogue/SQLite connector tests; `git diff --check` reported no whitespace errors.
- **Open/Assumptions:** Connector log checks reject common credential assignment and bearer-token patterns; unknown secret formats require explicit pattern coverage.
- **Next:** Add coverage for any newly observed credential formats before admitting additional adapters.

## Local inspection and dry evaluations
- **Done:** Added a loopback read-only FastAPI view for sanitized run summaries, status timelines, plan previews, metrics, and quarantine/redaction status; persisted the required summary fields; added a 15-scenario synthetic dry-eval script and JSON/Markdown reports; documented local commands in `readme.md`.
- **Verified:** All 15 dry-eval scenarios passed; all 13 existing tests passed; inspection route smoke passed; focused review confirmed GET-only routes, allowlisted response fields, no artifact or dataset serving, symlink containment, secret scanning, and no auth/cloud changes. `git diff --check` reported no whitespace errors.
- **Open/Assumptions:** Only runs saved with the new summary fields show a complete timeline and plan preview; older summaries are displayed with unknown status.
- **Next:** Start the local view with the command in `readme.md` and inspect generated runs.

## Direct inspection app launch
- **Done:** Added repository-root import setup and a loopback Uvicorn entry point for direct `app.py` execution; clarified the empty-run state and documented both launch commands.
- **Verified:** Direct-file import smoke passed; the server bind check could not run in this sandbox because loopback socket access is restricted.
- **Open/Assumptions:** The view remains empty until a local approved workflow saves a run summary under `runs/`.
- **Next:** Stop any existing server on port 8000, then launch with either documented command.

## Approved demo seed and verification
- **Done:** Centralized the repository-root `runs/` path for the tracker and inspection app; added `scripts/seed_demo_run.py` and documented its CLI. It runs through `ApprovalGate`, keeps synthetic CSV and fitted models in temporary storage, and writes only a non-overwriting `metrics.json` summary.
- **Verified:** Seed CLI created the summary and a second invocation reused it without overwrite; app run-list handler returned the completed connect/validate/train/log timeline, safe plan preview, and metrics from the same path. The seed directory contains only `metrics.json`. All 13 unit/E2E/quarantine tests passed. Dry-eval JSON and Markdown reports agree at 15/15; `git diff --check` reported no whitespace errors.
- **Open/Assumptions:** None for the local demo seed. It is explicitly synthetic and does not represent a production run.
- **Next:** Open or refresh the local inspection view to inspect the seeded run.

## V2 provider-neutral NL plan proposer
- **Done:** Added `PlanRequest` and the provider-neutral `PlanProposer` contract plus a deterministic local churn proposer. It emits an unapproved `PlanSpec` only; unsupported, negated, remote, external, and mutating requests are rejected.
- **Verified:** All 19 unit/E2E/quarantine/proposer tests passed. Eval reports were regenerated and confirmed consistent at 15/15. Existing DataSource/Trainer/Tracker/Registry interfaces remain unchanged; no provider calls or execution path were added. `git diff --check` reported no whitespace errors.
- **Open/Assumptions:** The initial proposer intentionally supports only local churn-prediction intent; broader intent coverage needs its own contract and safety tests.
- **Next:** Review the proposer on `codex/v2-nl-plan-proposer` before selecting another V2 slice.

## V2 read-only PostgreSQL connector
- **Done:** Added a generic allowlisted PostgreSQL `DataSource` adapter with read-only transactions, dry-run table discovery/schema inspection, exact-plan hash/version read approval, sensitive-column/value blocking, and injectable DB-API factory tests. Existing provider contracts and UI summaries were left unchanged.
- **Verified:** All 30 unit/E2E/quarantine/NL/Postgres tests passed; eval JSON and Markdown reports agree at 15/15; `git diff --check` reported no whitespace errors. Tests used only an offline fake driver.
- **Open/Assumptions:** No live PostgreSQL/Neon DSN or installed driver was used; a deployment must provide its DSN and explicit table allowlist.
- **Next:** Review the connector and test coverage on `codex/v2-readonly-postgres` before any approved non-production connection is configured.

## Slice A PostgreSQL audit and direct test fix
- **Done:** Audited read-only transaction ordering, table/identifier allowlisting, secret-safe connection/query errors, and exact plan hash/version approval; added edge-case tests and the direct-test import bootstrap.
- **Verified:** All 32 tests pass; direct PostgreSQL test execution passes all 13 connector tests; eval JSON/Markdown match at 15/15; `git diff --check` passes.
- **Open/Assumptions:** No live PostgreSQL/Neon account was used; production use still requires an explicit DSN and table allowlist.
- **Next:** Commit Slice A, then switch to `codex/v2-docker-compose`.

## V2 Docker Compose portability bundle
- **Done:** Added a minimal runtime image, isolated Compose inspection and CLI services, a non-destructive allowlist/config smoke test, and local Python/Compose startup and local-first fallback notes.
- **Verified:** All 34 unit/E2E/quarantine/NL/Postgres/Compose tests pass; Compose config resolves with the CLI profile; eval JSON/Markdown match at 15/15; `git diff --check` passes.
- **Open/Assumptions:** Docker Compose configuration was validated, but no image build or container startup was run in this environment.
- **Next:** Build and launch the inspection service locally, then verify it reads the shared `runs/` mount.

## V3 drift summary and approval loop
- **Done:** Added deterministic aggregate feature/label drift scores and an advisory retraining proposal that returns an unapproved `PlanSpec`; no provider contract or execution path changed.
- **Verified:** Drift, hash invalidation, summary/UI redaction, and full workflow tests pass (39 total); Compose config is valid; eval JSON/Markdown match at 15/15; `git diff --check` passes.
- **Open/Assumptions:** Drift scores are simple bounded mean displacement and total variation heuristics; operators must review domain-specific thresholds before relying on recommendations.
- **Next:** Review the proposal fields and threshold behavior before connecting drift checks to persisted runs.

## V3 caps, CI, and secret hardening
- **Done:** Added finite hard token/spend caps and hash-bound approval caps, report consistency tooling and GitHub Actions checks, a credential-bearing DSN quarantine pattern, and the deduplicated prompt ledger.
- **Verified:** Full suite 47/47; direct Postgres connector tests 13/13; eval JSON/Markdown consistency 15/15; `git diff --check` passes.
- **Open:** GitHub Actions has not yet run on this branch; default ceilings are 100,000 estimated tokens and 100 units of declared plan currency.
- **Next:** Review and open a PR from `codex/v3-caps-and-ci`.

## V1.1.0 merged baseline closeout
- **Done:** PR #2 (drift proposals) and PR #3 (caps/CI) merged; local `main` synced to `origin/main`, V3 branches removed, and `v1.1.0` tagged. Added deferred/non-goal notes for live W&B/MLflow, UI credentials, and VM hosting.
- **Verified:** Full suite 47/47; eval JSON/Markdown consistency 15/15; GitHub Actions `test` job succeeded; `git diff --check` passes.
- **Open:** Live provider integrations, UI credential flows, and VM hosting remain deferred.
- **Next:** No additional implementation slice; keep future integrations behind explicit contracts and approval boundaries.

## V4 local control plane
- **Done:** Added Runs & Experiments, NL proposal/approval, connector status, and drift tabs; added exact-hash approve-then-run endpoints and three summary-only UI seed scenarios. Compose keeps the container root read-only and grants writes only through the `runs/` volume for approved artifacts.
- **Verified:** Full suite 52/52; direct Postgres tests 13/13; eval JSON/Markdown consistency 15/15; UI payload redaction and explicit approval tests pass; `git diff --check` passes.
- **Open:** Proposal and approval state is in-memory and resets when the local app restarts; Postgres status is informational and does not open a connection.
- **Next:** Review the local UI and the exact-hash approval flow before opening a PR.

## Genesis adoption review and platform architecture
- **Done:** Added an upstream Genesis adoption review and documented the harness/runtime boundary, provider-neutral extension seams, safety spine, and future sanitized DAG/metric views.
- **Verified:** Reviewed upstream README and `tools/genesis.mjs`; read-only `genesis adopt .` prints discovery data, while `--write`/`--apply` enter the write path. No Genesis artifacts were created.
- **Open:** The Genesis CLI is not installed, so its local discovery command could not be run; `.genesis/` adoption remains unapproved. Existing `SPEC.md`, checkpoints, prompt ledger, and safety tests must remain authoritative.
- **Next:** Review the adoption report after the CLI is installed in a controlled environment; decide separately whether Genesis harness state is wanted.

## V5 visual observability
- **Done:** Added a five-stage clickable DAG, inline SVG metric comparison, threshold-marked aggregate drift bars, and a polling event feed sourced from allowlisted `runs/` summaries.
- **Verified:** 54/54 unit tests; direct Postgres tests 13/13; eval JSON/Markdown consistent at 15/15; `git diff --check` passes. Added API/UI coverage for stage status and durations, summary counts, drift aggregates, polling payloads, and secret/raw-row exclusion.
- **Open:** Existing run summaries have no phase timing values, so their DAG nodes report `duration_ms: null` until timing is recorded by a future compatible change. The evaluate node is inferred from saved evaluation metrics when absent.
- **Next:** Review the V5 UI branch and decide whether phase duration instrumentation belongs in a separate runtime change.

## V6 opt-in MLflow tracker
- **Done:** Added an explicit local JSON/MLflow tracker factory and optional MLflow export behind the existing `Tracker` protocol; wired opt-in environment selection without changing default local tracking.
- **Verified:** 59/59 unit tests; direct Postgres tests 13/13; eval JSON/Markdown consistent at 15/15; `git diff --check` passes. Adapter tests cover selection, approved-context enforcement, URI quarantine, allowlisted aggregate export, SQLite/HTTP configuration, and local fallback. Loopback UI smoke on port 8001 returned all three summary-only demos and the five-stage DAG.
- **Open:** MLflow was not installed or contacted; the real adapter path remains opt-in and requires an operator-provided local SQLite or HTTP(S) tracking URI.
- **Next:** Stage the reviewed source, docs, and tests; keep the local MLflow database out of Git.
