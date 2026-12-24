# V1 Decisions

The initial framing questions are resolved with the following defaults. These defaults define the pilot boundary; they do not authorize production use.

1. **Pilot user and outcome — resolved:** One operator (the user). Demonstrate one local churn-prediction workflow from connect through validation, training, logging, and local inspection.
2. **Data boundary — resolved:** Local CSV and Parquet files plus one read-scoped database/table. Data stays local by default; external upload is disabled unless explicitly configured and approved.
3. **Execution environment — resolved:** Local workstation Python is primary. Docker Compose is the supported fallback. No cloud VM dependency.
4. **Persistence — resolved:** Persist run plans, checkpoints, metrics, and artifacts under a local workspace directory. Never persist raw secrets in the repository or run logs.
5. **Permission model — resolved:** Schema and preview reads are automatic within the declared read scope. Mutations, including writes, database changes, and installs, require explicit approval. Spend and external calls require explicit approval and a hard cap.
6. **Approval semantics — resolved:** Approval binds to the exact plan hash/version. Any change to dataset or target, permissions, or estimated cost invalidates approval.
7. **Safety and data handling — resolved:** Use synthetic/dummy fixtures for tests, redact tokens and keys from logs, and support clean local artifact deletion.
8. **Extensibility and acceptance — resolved:** Keep `DataSource`, `Trainer`, `Tracker`, and `Registry` provider-neutral. Pilot acceptance requires one real end-to-end local run, a working dry-run approval gate, and local artifact/metric inspection, with no production deployment. Ingestion must be idempotent and deduplicated. LLM token and cost guardrails are required.

## Remaining blocking decisions

- Define the actual numeric external-spend cap and LLM token/cost limits. Until configured, cost-bearing or LLM calls fail closed.
- Decide how isolated sub-agent boundaries are enforced (process/container, identity, and secret access) before executable sub-agents are enabled.
