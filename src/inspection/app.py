"""Loopback-friendly read-only view of sanitized local run summaries."""

import json
import math
import re
import sys
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.responses import HTMLResponse

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.core.quarantine import ConnectorQuarantine, QuarantineViolation
from src.core.paths import DEFAULT_RUNS_DIR

_SECRET_PATTERN = re.compile(
    r"(?i)\b(?:api[_-]?key|access[_-]?token|auth(?:orization)?|password|"
    r"passwd|secret|client[_-]?secret)\b\s*[:=]\s*"
    r"(?:bearer\s+)?[^\s,;]+|\bbearer\s+[A-Za-z0-9._~+/-]{8,}"
)


_PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Local MLOps runs</title>
<style>
body{margin:0;background:#f4f6f8;color:#17212b;font:15px system-ui,sans-serif}
header{padding:22px 28px;background:#132a3a;color:white}h1{margin:0;font-size:22px}
main{display:grid;grid-template-columns:280px 1fr;gap:18px;padding:18px;max-width:1200px;margin:auto}
section{background:white;border:1px solid #dce3e8;border-radius:10px;padding:16px;min-width:0}
button{display:block;width:100%;text-align:left;margin:8px 0;padding:11px;border:1px solid #dce3e8;
border-radius:8px;background:white;color:inherit;cursor:pointer}button:hover,button.active{background:#eaf4f6}
.muted{color:#61717c;font-size:13px}.grid{display:grid;grid-template-columns:1fr 1fr;gap:14px}
pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#f5f7f8;padding:12px;border-radius:7px}
.timeline{display:flex;gap:8px;flex-wrap:wrap}.step{border-radius:20px;background:#e5f5ec;color:#17633b;padding:6px 10px;font-size:13px}
.badge{display:inline-block;border-radius:20px;background:#e5f5ec;padding:4px 9px;font-size:12px}
@media(max-width:760px){main{grid-template-columns:1fr}.grid{grid-template-columns:1fr}}
</style></head>
<body><header><h1>Local MLOps runs</h1><div class="muted" style="color:#c9d6dc">Read-only inspection · local summaries only</div></header>
<main><section><h2>Runs</h2><div id="runs">Loading saved runs…</div></section>
<div><section><h2 id="title">Select a run</h2><div id="badges"></div><h3>Status timeline</h3><div id="timeline" class="timeline"></div></section>
<div class="grid" style="margin-top:14px"><section><h3>Dry-run plan preview</h3><pre id="plan">No run selected.</pre></section>
<section><h3>Completed run summary</h3><pre id="summary">No run selected.</pre></section></div></div></main>
<script>
const byId=(id)=>document.getElementById(id);let runs=[];
const show=(run)=>{byId('title').textContent=`Run ${run.run_id}`;
byId('plan').textContent=JSON.stringify(run.plan_preview,null,2);
byId('summary').textContent=JSON.stringify({status:run.status,validation:run.validation,
selected_model:run.selected_model,metrics:run.metrics},null,2);
byId('timeline').replaceChildren(...run.status_timeline.map(item=>{const el=document.createElement('span');
el.className='step';el.textContent=`${item.stage}: ${item.status}`;return el;}));
byId('badges').textContent=`Quarantine: ${run.quarantine_status} · Redaction: ${run.redaction_status}`;};
fetch('/api/runs').then(r=>r.json()).then(data=>{runs=data;const list=byId('runs');list.replaceChildren();
if(!runs.length){list.textContent='No saved runs found. Complete an approved local run to populate this view.';return;}
runs.forEach((run,index)=>{const btn=document.createElement('button');btn.textContent=`${run.run_id} · ${run.status}`;
btn.onclick=()=>{document.querySelectorAll('#runs button').forEach(x=>x.classList.remove('active'));
btn.classList.add('active');show(run);};list.appendChild(btn);if(index===0){btn.classList.add('active');show(run);}});
}).catch(()=>{byId('runs').textContent='Run summaries could not be read.';});
</script></body></html>"""


def _safe_run(directory: Path, quarantine: ConnectorQuarantine) -> dict[str, Any]:
    """Return an allowlisted run record, or a secret-free quarantine marker."""

    run_id = "redacted-run" if _SECRET_PATTERN.search(directory.name) else directory.name
    try:
        resolved_directory = directory.resolve(strict=True)
        summary_path = (resolved_directory / "metrics.json").resolve(strict=True)
        if summary_path.parent != resolved_directory:
            raise QuarantineViolation("run summary escapes its run directory")
        if summary_path.stat().st_size > 1_000_000:
            raise QuarantineViolation("run summary exceeds inspection size limit")
        raw = json.loads(summary_path.read_text(encoding="utf-8"))
        safe = quarantine.sanitize_summary(raw)
        if not isinstance(safe, dict):
            raise QuarantineViolation("run summary is not an object")
    except (OSError, ValueError, json.JSONDecodeError, QuarantineViolation):
        return {
            "run_id": run_id,
            "status": "quarantined",
            "status_timeline": [],
            "plan_preview": {},
            "validation": {},
            "selected_model": None,
            "metrics": {},
            "quarantine_status": "blocked",
            "redaction_status": "blocked",
        }

    allowed_steps = {"connect", "validate", "train", "log"}
    timeline: list[dict[str, str]] = []
    for item in safe.get("status_timeline", []):
        if isinstance(item, dict) and item.get("stage") in allowed_steps:
            stage_status = item.get("status")
            if stage_status in {"completed", "failed", "blocked"}:
                timeline.append({"stage": item["stage"], "status": stage_status})

    source_preview = safe.get("plan_preview", {})
    plan_preview: dict[str, Any] = {}
    if isinstance(source_preview, dict):
        for key in (
            "plan_hash",
            "plan_version",
            "steps",
            "permissions",
            "input_fields_count",
            "estimated_cost",
            "estimated_llm_tokens",
            "currency",
        ):
            if key in source_preview:
                plan_preview[key] = source_preview[key]

    source_metrics = safe.get("metrics", {})
    metrics = {
        str(key): float(value)
        for key, value in source_metrics.items()
        if isinstance(source_metrics, dict)
        and isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(float(value))
    } if isinstance(source_metrics, dict) else {}
    source_validation = safe.get("validation", {})
    validation = (
        {
            key: source_validation[key]
            for key in (
                "valid",
                "row_count",
                "column_count",
                "missing_value_cells",
                "columns_with_missing_values",
                "duplicate_rows",
                "target_present",
                "target_missing",
                "target_class_count",
            )
            if key in source_validation
        }
        if isinstance(source_validation, dict)
        else {}
    )
    status = safe.get("status")
    return {
        "run_id": run_id,
        "status": status if status in {"completed", "failed", "blocked"} else "unknown",
        "status_timeline": timeline,
        "plan_preview": plan_preview,
        "validation": validation,
        "selected_model": safe.get("selected_model"),
        "metrics": metrics,
        "quarantine_status": "passed" if safe.get("quarantine_status") == "passed" else "unknown",
        "redaction_status": "passed",
    }


def create_app(runs_dir: str | Path | None = None) -> FastAPI:
    """Create a local read-only inspection app for one runs directory."""

    root = Path(runs_dir).expanduser().resolve() if runs_dir is not None else DEFAULT_RUNS_DIR
    quarantine = ConnectorQuarantine()
    app = FastAPI(
        title="Local run inspection",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )

    @app.get("/", response_class=HTMLResponse)
    def index() -> str:
        """Return a static inspection page with no write controls."""

        return _PAGE

    @app.get("/api/runs")
    def list_runs() -> list[dict[str, Any]]:
        """List sanitized summaries from immediate child run directories only."""

        if not root.is_dir():
            return []
        records: list[tuple[float, dict[str, Any]]] = []
        for directory in root.iterdir():
            try:
                if not directory.is_dir() or directory.resolve().parent != root:
                    continue
                summary = directory / "metrics.json"
                if summary.is_file():
                    records.append((summary.stat().st_mtime, _safe_run(directory, quarantine)))
            except OSError:
                continue
        records.sort(key=lambda item: item[0], reverse=True)
        return [record for _, record in records]

    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8000)
