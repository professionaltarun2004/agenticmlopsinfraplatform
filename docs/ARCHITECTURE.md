# Harness and MLOps platform architecture

## Two separate layers

Genesis is an optional build and verification harness for task decomposition, checkpoints, handoffs, and evidence. The MLOps runtime owns data and model workflows. Harness records may guide coding work, but they do not grant runtime permissions or approve a pipeline.

The runtime stays interface-first: `DataSource`, `Trainer`, `Tracker`, and `Registry` are provider-neutral contracts. Local CSV/Parquet, SQLite, and read-only Postgres are adapters; local tracking remains the default. Optional MLflow or W&B tracking/registry adapters and Prometheus or Evidently monitoring adapters can be added behind those contracts when implemented and explicitly configured. Core planning must not depend on one vendor or billing service.

## Safety spine

Every executable plan remains subject to `ApprovalGate`. Approval binds to the deterministic `plan_hash`, including plan inputs and declared permissions/caps; changed inputs require new approval. Connector admission continues through quarantine checks. Credentials and raw rows stay out of logs and inspection payloads. The local inspection UI exposes allowlisted summaries only. Proposals, including drift recommendations, remain unapproved until an operator approves the exact plan hash.

## Lifecycle and control-plane direction

The platform lifecycle remains pluggable across ingestion, validation, feature preparation, experimentation, evaluation, tracking, registry, deployment, serving, and drift observation. Stages not named directly in the source lifecycle contract remain `[INFERRED - VERIFY]` until confirmed in `SPEC.md`.

Future control-plane work can render stage state as a DAG, compare run metrics with simple charts, and poll sanitized events. These are observability views over existing contracts and summaries; they do not execute work or weaken approval gates. The current local/Docker Compose path remains the baseline, with remote hosting and multi-tenant credentials outside the current boundary.
