# Local MLOps control plane

Start the loopback-local control plane from the repository root with either command:

```powershell
python src/inspection/app.py
# or
python -m uvicorn src.inspection.app:app --host 127.0.0.1 --port 8000
```

Open `http://127.0.0.1:8000`. Tabs provide run inspection, a local churn proposer and approval queue, connector status, and a read-only drift check. Proposals remain unapproved until the displayed exact plan hash is approved; the run endpoint requires that in-memory approval. Responses expose allowlisted summaries only, never raw rows, credentials, DSNs, or model binaries.

Run inspection includes a five-stage DAG, baseline/challenger metric comparison, and aggregate feature-shift bars when scores were saved. The step feed polls sanitized summaries from `runs/`; duration values are displayed only when a run summary recorded them. The feed adds no execution controls.

Seed one approved synthetic run for inspection:

```powershell
python scripts/seed_demo_run.py
```

The command uses the same repository-root `runs/` directory as the app, writes only `runs/demo-approved-local-churn/metrics.json`, and refuses to overwrite an existing path. Synthetic CSV data and model binaries are temporary and removed when the command exits.

Populate the multi-run view with three summary-only scenarios:

```powershell
python scripts/seed_demo_run.py --ui-scenarios
```

This reuses or creates a completed baseline/challenger summary, a drift-flagged unapproved proposal summary, and a quarantined connector summary. It refuses to overwrite unexpected files. The two additional scenarios contain only `metrics.json`; they do not simulate model fitting or connector execution.

For the same seed in Compose, append the option to the CLI runner:

```powershell
docker compose --profile cli run --rm runner --ui-scenarios
```

## Docker Compose

Docker Compose provides a single-host portability fallback for the same local workflow. It does not configure a cloud VM, production data, or credentials. The control-plane service binds only to `127.0.0.1` and mounts `runs/` for approved artifact writes; inspection routes still return sanitized summaries only. The container root remains read-only. The CLI runner is opt-in and has no network access. When seeding or running an approved plan, the host `runs/` directory must be writable by Docker.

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

## Optional MLflow tracker

Local JSON tracking remains the default. To opt in for a local MLflow store or an HTTP MLflow tracking server, install the optional `mlflow` Python package and set `MLOPS_TRACKER_PROVIDER=mlflow` plus `MLFLOW_TRACKING_URI` before starting the app. Example PowerShell settings are `$env:MLOPS_TRACKER_PROVIDER = "mlflow"` and `$env:MLFLOW_TRACKING_URI = "sqlite:///mlflow.db"`. Start a local server with `mlflow server --backend-store-uri sqlite:///mlflow.db --host 127.0.0.1 --port 5000`, or point the adapter at an existing HTTP(S) tracking server. SQLite is the recommended local backend; file-store URIs may require an explicit MLflow compatibility setting. The adapter rejects URIs containing user information or query data.

Every export still follows the runner's exact-hash `ApprovalGate` check and verifies the approval identity in its run context. MLflow receives allowlisted numeric metrics and safe run/plan identifiers only; source paths, raw rows, credentials, DSNs, and model binaries are excluded. A tracking-server failure keeps the local JSON run and reports a generic local-fallback status without echoing the client error.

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
