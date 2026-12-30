# Prompt Ledger

## Meta-Prompt

```text
Task: <one concrete slice and its completion condition>
Preserve: <interfaces, approval boundaries, read-only surfaces, and scope limits>
Implement: <smallest files and behaviors required>
Verify: <named tests, report consistency, and diff checks>
Return: <changed files, verification counts, risks, and exact next commands>
```

## Prompt Compression Ruleset

1. Convert each requirement into a binary pass/fail gate before editing.
2. Drop repeated preambles and retain only constraints that change implementation or verification.
3. Cap critique loops at two silent passes; keep only mutations that improve safety or clarity.
4. Prune resolved workarounds and superseded decisions from active instructions.
5. Stop on the first test or diff-check failure and report the exact blocker.

## Deduplicated Prompt History

No entries below are marked `[verbatim]`; they are checkpoint-mapped summaries rather than copied prompt text.

- **Initial framing and contracts** — Questions, research, lifecycle specification, typed contract stubs, and V1 defaults for local data, approval, and non-production boundaries. Checkpoints: `Questions`, `Research`, `Specification`, `Contract stubs`, `V1 defaults applied`.
- **Local execution and safety** — Deterministic plan hashes, ApprovalGate, local churn workflow, a second local connector, quarantine checks, read-only inspection, demo seeding, and synthetic evals. Checkpoints: `Contract and approval gate layer`, `Local churn workflow`, `Connector extensibility and quarantine`, `Local inspection and dry evaluations`, `Approved demo seed and verification`.
- **V2 provider and portability slices** — Keep proposer output unapproved, add offline-testable read-only Postgres, and package the inspection UI plus CLI for one local host. Checkpoints: `V2 provider-neutral NL plan proposer`, `V2 read-only PostgreSQL connector`, `Slice A PostgreSQL audit and direct test fix`, `V2 Docker Compose portability bundle`.
- **V3 drift and approval loop** — Aggregate feature/label shifts into an advisory retraining `PlanSpec`; preserve exact-hash approval and redacted inspection summaries. Checkpoint: `V3 drift summary and approval loop`.
- **Current caps, CI, and hardening slice** — Enforce numeric token/spend ceilings, automate unit/connector/eval/diff checks, and quarantine credential-bearing DSN edge cases. Checkpoint: this branch's `V3 caps, CI, and secret hardening` entry.

## Deferred / Non-Goals

- Live Weights & Biases and MLflow provider integrations are deferred.
- UI-managed connector setup and credential entry flows are out of scope.
- VM hosting and cloud deployment automation are out of scope.
- Production data access, external uploads, and mutating connector actions remain outside this local pilot.
- Future slices must preserve exact-plan approval, numeric caps, and quarantine redaction.
