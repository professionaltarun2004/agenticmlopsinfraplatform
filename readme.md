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

Run the synthetic local safety evaluations with:

```powershell
python evals/run_dry_evals.py
```

The script writes compact reports to `evals/reports/latest.json` and `evals/reports/latest.md`.
