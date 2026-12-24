---
name: agentic-mlops-builder
description: Build-focused framing, MLOps lifecycle context, strict boundaries, and frequent checkpoint summaries for an Agentic MLOps platform clone.
---

# Agentic MLOps Builder Skill

## Execution Rules
- **No day/sprint tracking:** Never reference sprint days, deadlines, or calendar pacing in code, docs, or status notes.
- **Respect the current phase:** When asked to frame/spec only, do NOT write API routes, UI components, database migrations, model training code, or connector implementations.
- **Interface-first core:** Keep `DataSource`, `Trainer`, `Tracker`, and `Registry` behind contracts; do not hardcode a single cloud bucket, tracker, or DB into the agent core.
- **Explicit boundaries:** Separate V1 local/Docker Compose pilot scope from V2/V3 backlog, and keep dummy-data and non-production boundaries explicit.
- **Approval gates:** Dry-run plans and permission checks (schema inspection vs. mutation or spend) must pause for explicit approval.

## Lifecycle & Context
- Read `references/transcript-mlops-context.md` before drafting specs or architecture decisions.
- Map all 12 MLOps lifecycle stages; mark any stage label not explicitly named in the transcript as `[INFERRED - VERIFY]`.

## Checkpoints & Summaries
- After every major step or file batch, append a concise checkpoint to `CHECKPOINTS.md` (and echo a short summary in chat):
  - **Done:** files created/changed
  - **Verified:** checks or dry-runs executed
  - **Open/Assumptions:** blockers or decisions needed
  - **Next:** immediate next build unit