# Local run inspection

Start the read-only local inspection view from the repository root with either command:

```powershell
python src/inspection/app.py
# or
python -m uvicorn src.inspection.app:app --host 127.0.0.1 --port 8000
```

Open `http://127.0.0.1:8000`. The view reads sanitized summaries from `runs/` and does not expose model files or dataset contents. It shows an empty state until an approved local run has been saved.

Seed one approved synthetic run for inspection:

```powershell
python scripts/seed_demo_run.py
```

The command uses the same repository-root `runs/` directory as the app, writes only `runs/demo-approved-local-churn/metrics.json`, and refuses to overwrite an existing path. Synthetic CSV data and model binaries are temporary and removed when the command exits.

## Docker Compose

Docker Compose provides a single-host portability fallback for the same local workflow. It does not configure a cloud VM, production data, or credentials. The inspection service binds only to `127.0.0.1`, mounts `runs/` read-only, and serves sanitized summaries. The CLI runner is opt-in, has no network access, and mounts `runs/` for its approved synthetic summary output. When seeding, the host `runs/` directory must be writable by Docker; inspection keeps its separate mount read-only.

Build and start inspection:

```powershell
docker compose up --build -d inspection
```

Open `http://127.0.0.1:8000`. To create the approved synthetic demo summary from the CLI service:

```powershell
docker compose --profile cli run --rm runner
```

Stop the inspection service with:

```powershell
docker compose down
```

The image copies only `src/`, `scripts/`, and the pinned Python dependencies. `.dockerignore` excludes local `runs/`, environment files, key material, and repository-only content. Compose defines no secrets, environment credentials, or external service dependency.

## Local-first boundary

Local workstation Python remains the primary execution path. Docker Compose is the supported fallback for packaging the runner and read-only inspection view together on one local host or VM. This boundary does not add remote deployment, cloud billing, or production credential handling.

## Approval caps

`ApprovalGate` defaults to hard ceilings of 100,000 estimated LLM tokens and 100 external-cost units per plan, interpreted in the plan's declared currency. Operators can set tighter limits when constructing the gate. Plans require numeric estimates; non-finite or negative estimates are rejected. Approval hashes include the plan estimates and the exact approved token/cost caps, so edits to either invalidate the approval.

## Deferred / Non-Goals

- Live Weights & Biases and MLflow provider integrations are deferred.
- UI-managed connector setup and credential entry flows are out of scope.
- VM hosting and cloud deployment automation are out of scope.
- Production data access, external uploads, and mutating connector actions remain outside this local pilot.
- Future slices must preserve exact-plan approval, numeric caps, and quarantine redaction.

Run the synthetic local safety evaluations with:

```powershell
python evals/run_dry_evals.py
```

The script writes compact reports to `evals/reports/latest.json` and `evals/reports/latest.md`.
