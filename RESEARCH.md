# Research: Pilot Scope and Extensibility

## Decision frame

The transcript calls for a local-first agentic platform that discovers data, reasons about pipelines, and builds or manages workflows dynamically. It names ingestion, validation, feature processing, dataset versioning, experimentation, registry, serving, monitoring, drift, and retraining concepts. It also calls out dry-run verification, human approval for permissions and spend, Docker Compose as a single-VM fallback, and diff/PR review. The exact product audience, deployment target, and integration choices remain open.

## V1: local / Docker Compose pilot

Keep the first boundary to one operator-controlled machine or VM and dummy data. Favor a single local execution boundary and explicit plans that can be inspected before any action. Docker Compose can package the pilot dependencies and make the single-VM fallback repeatable; direct local execution remains an unresolved product choice.

The pilot should prove the control contract: ask questions, inspect available inputs within approved read-only scope, propose a workflow, show a dry-run plan and permission/spend implications, and require explicit approval before a mutation or spend. Contract interfaces should isolate data sources, trainers, experiment trackers, and registries. A stub contract is enough to establish those seams; selecting implementations is not required for framing.

### V1 tradeoffs

- **Advantages:** small operational surface, visible approval points, easier use of synthetic data, and a practical way to validate the dynamic workflow concept.
- **Costs:** limited concurrency and availability; local storage, credentials, and service lifecycle need clear operator ownership.
- **Risks:** containerization can create a false sense of isolation; Docker Compose is packaging, not a complete security boundary.
- **Control:** keep production credentials and production targets out of scope; treat all external mutations and cost-bearing actions as blocked absent an explicit approval mechanism.

## V2/V3: extensibility without premature infrastructure

Preserve provider-neutral contracts and versioned plan/approval concepts so later adapters can be added behind stable interfaces. Potential later directions include remote execution, multiple operators, stronger identity and policy integration, additional data/tracker/registry providers, scalable serving, and monitoring integrations. These are options, not commitments; the transcript does not define them as requirements.

Do not introduce distributed orchestration, multi-tenant authorization, plugin loading, generalized connector frameworks, a production deployment platform, or a large persistence layer solely to anticipate those directions. For now, document the seams, ownership, and approval semantics and keep implementations replaceable. Validate extensibility when a concrete second environment or provider is selected.

## Comparison

| Concern | V1 local / Compose pilot | V2/V3 extension path |
| --- | --- | --- |
| Runtime | Operator-controlled workstation or single VM | Remote or scalable execution only when justified |
| Data | Dummy/local inputs; explicit read boundaries | Approved sources through `DataSource` contracts |
| Agent work | Supervisor delegates bounded, isolated tasks | Potentially broader worker pools with defined isolation and identity |
| State | Minimal, inspectable run/plan records | Add shared persistence only for concrete collaboration needs |
| Permissions | Dry-run and explicit human approval before mutation/spend | Central policy/identity integration after roles and threat model are agreed |
| Integrations | Interface declarations; no provider commitment | Add adapters behind contracts as validated needs arise |
| Operations | Compose or local operator workflow | Availability, scaling, and production operations require separate decisions |

## Research gaps

The transcript is a context summary, not a detailed requirements source. It does not settle user roles, supported formats, exact approval ownership, plan invalidation rules, retention, security controls, or acceptance criteria. The open decisions are listed in [QUESTIONS.md](QUESTIONS.md).
