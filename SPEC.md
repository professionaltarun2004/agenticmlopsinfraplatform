# Initial Specification and Contracts

## Purpose and boundaries

Frame an agentic MLOps platform that can discover candidate data and reason about workflows rather than relying only on a fixed DAG. This document specifies boundaries and interfaces; it does not authorize feature, UI, API, database, training, or connector implementation.

The pilot serves one operator and demonstrates a local churn-prediction workflow: connect, validate, train, log, and inspect locally. Local workstation Python is primary; Docker Compose is the supported fallback, with no cloud VM dependency. Inputs are local CSV/Parquet and one read-scoped database/table. Data remains local by default; external upload must be explicitly configured and approved. Persist plans, checkpoints, metrics, and artifacts under a local workspace directory. Raw secrets must never be persisted in the repository or run logs. No production credentials, production data, or production deployment may be used. Docker Compose does not itself establish a security boundary.

## Twelve-stage lifecycle

Stages named in the transcript are untagged. Stage labels that are inferred from the summary are explicitly marked for verification.

1. **Data discovery** — identify available candidate inputs and describe their metadata. The transcript says the platform discovers data, but not this exact lifecycle label: **[INFERRED - VERIFY]**.
2. **Data ingestion** — acquire or read approved data inputs.
3. **Data validation** — assess data quality, with Great Expectations-style checks as a reference concept.
4. **Feature engineering and processing** — prepare data for downstream experiments.
5. **Dataset versioning** — track dataset revisions, with DVC-style versioning as a reference concept.
6. **Experimentation** — execute and record experiments, with scikit-learn, MLflow, or W&B as named examples.
7. **Model evaluation and selection** — compare candidate results and select a candidate. This exact lifecycle stage is **[INFERRED - VERIFY]**; the transcript mentions experimentation but gives no evaluation criteria.
8. **Model registry** — register or manage model versions.
9. **Model serving / deployment** — make an approved model available, with MLflow serving, Seldon Core, and BentoML as reference concepts.
10. **Monitoring and observability** — observe running workflows or services.
11. **Drift detection** — detect changes relevant to data or model behavior.
12. **Retraining** — plan or run an updated training cycle after an approved trigger.

The names above are a working map, not a claim that the transcript specifies stage entry/exit criteria. Stages 1 and 7 are marked inferred; validate lifecycle boundaries and ordering before implementation.

## Supervisor and isolated sub-agent handoffs

The supervisor owns the user-facing task boundary, current plan, approval state, and final summary. It decomposes work into bounded tasks and assigns each task the minimum required context and capabilities. Sub-agents return a structured proposal/result, evidence, declared inputs/outputs, and any permission or safety concerns. They do not expand scope or directly authorize mutation or spend.

Each handoff should identify: task ID; objective; allowed data and tools; read/write and spend capability; input references; expected output contract; timeout/resource limits; and completion/error status. The supervisor validates returned results against the task and contract, reconciles conflicts, and presents a unified plan. Isolation details (process/container boundary, identity, and secret access) are **[INFERRED - VERIFY]** and must be decided before executable agents are built.

## Contract interfaces

Contracts are provider-neutral declarations. The initial seams are `DataSource`, `Trainer`, `Tracker`, and `Registry`. A workflow plan refers to these capabilities without binding the supervisor to one cloud bucket, tracking product, or database. See `src/contracts/` for type signatures and docstrings only.

At minimum, all boundary inputs and outputs should be typed, carry stable identifiers and provenance where applicable, and report errors without leaking secrets. `DataSource` ingestion must accept an idempotency key and return a deduplicated result/reference. Run context must carry plan hash/version and declared permission and cost/token guardrails. Provider contracts remain neutral. The precise serialization format, versioning policy, and compatibility rules remain **[INFERRED - VERIFY]**.

## Dry-run and approval state machine

Dry-run is the default for any proposed workflow. A dry-run describes intended steps, input/output references, permissions, expected side effects, estimated spend, and expected LLM token use when available. It must not mutate external state, make unapproved external calls, or incur planned spend. Schema and preview reads are automatic within the declared source scope. Mutations, including writes, database changes, and installs, require explicit approval. Spend and external calls require explicit approval and a configured hard cap. If a numeric cap is unset or estimated cost cannot be bounded, the operation is BLOCKED.

```text
DRAFT -> VALIDATING -> DRY_RUN_READY -> AWAITING_APPROVAL
  |          |               |                   |
  |          v               v                   +-> REJECTED
  |       BLOCKED         BLOCKED                +-> EXPIRED
  |                                              +-> APPROVED
  +-> CANCELLED                                      |
                                                     v
                                                  EXECUTING
                                                     |
                               +---------------------+------------------+
                               v                     v                  v
                           SUCCEEDED              FAILED            BLOCKED
```

Approval is bound to the exact plan hash/version and declared permissions/spend scope. Any change to dataset or target, permissions, or estimated cost invalidates approval and returns the plan to dry-run and approval. A human approval is required before execution can perform a mutation, make an external call, or incur spend. Rejection and cancellation cannot be silently retried as approved work. LLM calls must obey configured token and cost guardrails; if the applicable limit is unset or would be exceeded, the call is BLOCKED. Numeric caps and token limits remain to be configured; no cost-bearing or LLM call may proceed without them.

## Dummy-data and non-production boundary

- Use synthetic/dummy fixtures for tests and local or explicitly designated non-production targets only.
- Keep data local by default. An external upload requires explicit configuration and approval.
- Persist run plans, checkpoints, metrics, and artifacts only under a local workspace directory for the pilot.
- Do not pass production credentials or production datasets into the pilot.
- Schema and preview reads are automatic within the configured read scope. Mutation, deployment, destructive operations, external calls, and cost-bearing actions require dry-run plus explicit approval; spend and LLM usage must be bounded by configured hard caps.
- Keep raw secrets out of the repository and run logs; redact tokens and keys from logs. Provide clean local artifact deletion.
- Label artifacts and plans as non-production and prevent accidental promotion as an implementation requirement to define before any executable path exists.

## V1 acceptance

The pilot passes when one real end-to-end churn-prediction run works locally, the dry-run approval gate enforces the stated permission and cost boundaries, and the operator can inspect artifacts and metrics locally. No production deployment is part of acceptance. The lifecycle framing is reviewable with all twelve stages present and inferred labels marked; no production operation is authorized by this document.
