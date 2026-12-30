"""Loopback-local MLOps console with sanitized inspection and explicit approval."""

import json
import math
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.contracts.planning import plan_hash
from src.contracts.proposals import PlanRequest
from src.contracts.types import CostLimits, PlanApproval, PlanSpec, RunContext
from src.connectors.local_files import LocalFileDataSource
from src.core.drift import evaluate_drift, proposal_from_drift
from src.core.gates import ApprovalGate
from src.core.nl_planner import LocalChurnPlanProposer, PlanProposalError
from src.core.paths import DEFAULT_RUNS_DIR
from src.core.quarantine import ConnectorQuarantine, QuarantineViolation
from src.core.runner import LocalChurnRunner
from src.trackers.local_tracker import LocalTracker
from src.trainers.sklearn_trainer import SklearnTrainer

_SECRET_PATTERN = re.compile(
    r"(?i)\b(?:postgres(?:ql)?|mysql|mongodb(?:\+srv)?)://[^@\s:/]+:[^@\s/]+@[^?\s]+|"
    r"\b(?:api[_-]?key|access[_-]?token|auth(?:orization)?|password|"
    r"passwd|secret|client[_-]?secret)\b\s*[:=]\s*"
    r"(?:bearer\s+)?[^\s,;]+|\bbearer\s+[A-Za-z0-9._~+/-]{8,}"
)
_SAFE_RUN_ID = re.compile(r"^(?:[0-9a-f]{32}|demo-[a-z0-9-]{1,64})$")
_SAFE_PLAN_VERSION = re.compile(r"^[A-Za-z0-9._-]{1,32}$")
_SAFE_PERMISSION = {"local_read", "local_train", "local_artifact_write"}
_SAFE_METRIC = {
    "baseline_accuracy",
    "baseline_f1_weighted",
    "challenger_accuracy",
    "challenger_f1_weighted",
    "test_rows",
}


_PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Local MLOps control plane</title><style>
:root{font:15px system-ui,sans-serif;color:#17212b;background:#f3f6f8}body{margin:0}header{background:#132a3a;color:#fff;padding:20px 28px}
h1{margin:0 0 4px}nav{display:flex;gap:8px;flex-wrap:wrap;padding:14px 22px;background:#fff;border-bottom:1px solid #dce3e8}
button{border:1px solid #cbd6dd;border-radius:7px;background:#fff;color:inherit;padding:9px 12px;cursor:pointer}
button:hover,button.active{background:#eaf4f6}button.primary{background:#176b72;color:#fff;border-color:#176b72}button:disabled{opacity:.55;cursor:not-allowed}
main{max-width:1280px;margin:auto;padding:20px}.panel{display:none}.panel.active{display:block}.card{background:#fff;border:1px solid #dce3e8;border-radius:10px;padding:18px;margin-bottom:14px}
.layout{display:grid;grid-template-columns:280px 1fr;gap:16px}.columns{display:grid;grid-template-columns:1fr 1fr;gap:14px}.run-button{display:block;width:100%;text-align:left;margin:7px 0}
input,textarea{box-sizing:border-box;width:100%;margin:5px 0 12px;padding:10px;border:1px solid #cbd6dd;border-radius:6px;font:inherit}textarea{min-height:76px}
pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#f3f6f8;padding:12px;border-radius:6px}.badge{display:inline-block;padding:5px 9px;border-radius:15px;background:#e5f5ec;margin:2px}.muted{color:#60717d}
@media(max-width:760px){.layout,.columns{grid-template-columns:1fr}}
</style></head><body><header><h1>Local MLOps control plane</h1><div>Loopback workflow · local data · exact-hash approval required</div></header>
<nav><button data-tab="runs" class="active">Runs &amp; Experiments</button><button data-tab="proposal">NL Proposer &amp; Approval Queue</button><button data-tab="connectors">Connectors Status</button><button data-tab="drift">Drift Monitor</button></nav>
<main>
<section id="tab-runs" class="panel active"><div class="layout"><div class="card"><h2>Runs</h2><div id="run-list">Loading…</div></div><div>
<div class="card"><h2 id="run-title">Select a run</h2><div id="run-badges"></div><h3>Status timeline</h3><div id="timeline"></div></div>
<div class="columns"><div class="card"><h3>Plan preview</h3><pre id="run-plan">No run selected.</pre></div><div class="card"><h3>Run summary, metrics &amp; drift</h3><pre id="run-summary">No run selected.</pre></div></div></div></div></section>
<section id="tab-proposal" class="panel"><div class="columns"><div class="card"><h2>Propose a local churn workflow</h2>
<label for="prompt">Request</label><textarea id="prompt">Create a churn prediction plan for my local dataset</textarea>
<label for="dataset">Local CSV or Parquet path</label><input id="dataset" placeholder="data/churn.csv">
<label for="target">Target column</label><input id="target" value="churn"><button id="propose-button" class="primary">Create unapproved proposal</button></div>
<div class="card"><h2>Approval queue</h2><p id="proposal-status" class="badge">No proposal</p><pre id="proposal-json">Proposals remain unapproved until you click Approve &amp; Run.</pre>
<button id="approve-run" class="primary" disabled>Approve &amp; Run exact plan hash</button><p id="proposal-result" class="muted"></p></div></div></section>
<section id="tab-connectors" class="panel"><div class="card"><h2>Connector safety status</h2><p class="muted">Status only. No credentials or connection strings are returned.</p><div id="connector-list"></div></div></section>
<section id="tab-drift" class="panel"><div class="columns"><div class="card"><h2>Compare local datasets</h2>
<label for="reference">Reference CSV/Parquet path</label><input id="reference" placeholder="data/reference.csv">
<label for="current">Current CSV/Parquet path</label><input id="current" placeholder="data/current.csv">
<label for="drift-target">Target column</label><input id="drift-target" value="churn">
<label for="threshold">Shift threshold (0–1)</label><input id="threshold" type="number" min="0" max="1" step="0.01" value="0.25">
<button id="drift-button" class="primary">Run read-only drift check</button></div><div class="card"><h2>Drift result</h2><pre id="drift-result">No check run.</pre><p class="muted">A retraining proposal is advisory and remains unapproved in the approval queue.</p></div></div></section>
</main><script>
const byId=id=>document.getElementById(id);let activeProposal=null;
async function post(path,body){const response=await fetch(path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});const data=await response.json();if(!response.ok)throw new Error(data.detail||'Request failed');return data;}
document.querySelectorAll('nav button').forEach(button=>button.onclick=()=>{document.querySelectorAll('nav button').forEach(x=>x.classList.remove('active'));document.querySelectorAll('.panel').forEach(x=>x.classList.remove('active'));button.classList.add('active');byId('tab-'+button.dataset.tab).classList.add('active');});
function showRun(run){byId('run-title').textContent=`${run.run_id} · ${run.status}`;byId('run-plan').textContent=JSON.stringify(run.plan_preview,null,2);byId('run-summary').textContent=JSON.stringify({status:run.status,validation:run.validation,selected_model:run.selected_model,metrics:run.metrics,drift_summary:run.drift_summary},null,2);byId('run-badges').textContent=`Quarantine: ${run.quarantine_status} · Redaction: ${run.redaction_status}`;byId('timeline').replaceChildren(...run.status_timeline.map(item=>{const tag=document.createElement('span');tag.className='badge';tag.textContent=`${item.stage}: ${item.status}`;return tag;}));}
async function loadRuns(){const response=await fetch('/api/runs');const runs=await response.json();const list=byId('run-list');list.replaceChildren();if(!runs.length){list.textContent='No saved runs found. Use the CLI seeder or run an approved proposal.';return;}runs.forEach((run,index)=>{const button=document.createElement('button');button.className='run-button';button.textContent=`${run.run_id} · ${run.status}`;button.onclick=()=>showRun(run);list.appendChild(button);if(index===0)showRun(run);});}
function showProposal(proposal){activeProposal=proposal;byId('proposal-status').textContent=proposal.status;byId('proposal-json').textContent=JSON.stringify(proposal,null,2);byId('approve-run').disabled=proposal.status==='no_drift';byId('proposal-result').textContent=proposal.plan_hash?`Exact plan hash · LLM-token cap ${proposal.llm_cap} · External-cost cap ${proposal.cost_cap} ${proposal.currency||''}`:'';document.querySelector('[data-tab="proposal"]').click();}
byId('propose-button').onclick=async()=>{try{const proposal=await post('/api/proposals',{prompt:byId('prompt').value,dataset_path:byId('dataset').value,target_column:byId('target').value});showProposal(proposal);}catch(error){byId('proposal-result').textContent=error.message;}};
byId('approve-run').onclick=async()=>{if(!activeProposal||!activeProposal.plan_hash)return;const hash=activeProposal.plan_hash;try{const approved=await post(`/api/proposals/${encodeURIComponent(hash)}/approve`,{plan_hash:hash});byId('proposal-status').textContent=approved.status;byId('proposal-json').textContent=JSON.stringify(approved,null,2);const result=await post(`/api/proposals/${encodeURIComponent(hash)}/run`,{plan_hash:hash});byId('proposal-result').textContent=`Completed run ${result.run_id}`;await loadRuns();document.querySelector('[data-tab="runs"]').click();}catch(error){byId('proposal-result').textContent=error.message;}};
async function loadConnectors(){const response=await fetch('/api/connectors');const data=await response.json();byId('connector-list').replaceChildren(...data.map(item=>{const card=document.createElement('div');card.className='card';const title=document.createElement('strong');title.textContent=item.name;const detail=document.createElement('p');detail.textContent=`${item.status} · read-only: ${item.read_only} · quarantine: ${item.quarantine_status}`;card.append(title,detail);return card;}));}
byId('drift-button').onclick=async()=>{try{const result=await post('/api/drift/propose',{reference_path:byId('reference').value,current_path:byId('current').value,target_column:byId('drift-target').value,threshold:Number(byId('threshold').value)});byId('drift-result').textContent=JSON.stringify(result.drift_summary,null,2);if(result.proposal)showProposal(result.proposal);else if(result.status==='no_drift'){byId('proposal-status').textContent='no_drift';byId('proposal-json').textContent='No retraining proposal is needed.';byId('approve-run').disabled=true;}}catch(error){byId('drift-result').textContent=error.message;}};
loadRuns().catch(()=>{byId('run-list').textContent='Run summaries could not be read.';});loadConnectors().catch(()=>{byId('connector-list').textContent='Connector status unavailable.';});
</script></body></html>"""


class ProposalRequest(BaseModel):
    """Local NL planning input. No credentials or data rows are accepted."""

    prompt: str
    dataset_path: str
    target_column: str


class ApprovalRequest(BaseModel):
    """Exact plan hash shown by the proposal endpoint and UI."""

    plan_hash: str


class DriftRequest(BaseModel):
    """Two local paths and a bounded numeric drift threshold."""

    reference_path: str
    current_path: str
    target_column: str
    threshold: float = 0.25


@dataclass
class _ProposalRecord:
    plan: PlanSpec
    dataset_path: str
    cost_cap: float
    llm_cap: int
    approval: PlanApproval | None = None


def _safe_drift(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        return {}
    output: dict[str, Any] = {}
    for key in (
        "feature_shift_score",
        "label_shift_score",
        "shifted_feature_count",
        "feature_count",
        "threshold",
    ):
        item = value.get(key)
        if isinstance(item, (int, float)) and not isinstance(item, bool) and math.isfinite(float(item)):
            output[key] = item
    recommendation = value.get("retraining_recommended")
    if isinstance(recommendation, bool):
        output["retraining_recommended"] = recommendation
    return output


def _safe_run(directory: Path, quarantine: ConnectorQuarantine) -> dict[str, Any]:
    """Return an allowlisted run record, or a secret-free quarantine marker."""

    run_id = (
        directory.name
        if _SAFE_RUN_ID.fullmatch(directory.name) and not _SECRET_PATTERN.search(directory.name)
        else "redacted-run"
    )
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
            "drift_summary": {},
            "quarantine_status": "blocked",
            "redaction_status": "blocked",
        }

    allowed_steps = {"connect", "validate", "train", "log"}
    timeline = [
        {"stage": item["stage"], "status": item["status"]}
        for item in safe.get("status_timeline", [])
        if isinstance(item, dict)
        and item.get("stage") in allowed_steps
        and item.get("status") in {"completed", "failed", "blocked"}
    ]
    source_preview = safe.get("plan_preview", {})
    plan_preview: dict[str, Any] = {}
    if isinstance(source_preview, dict):
        digest = source_preview.get("plan_hash")
        if isinstance(digest, str) and re.fullmatch(r"[0-9a-f]{64}", digest):
            plan_preview["plan_hash"] = digest
        version = source_preview.get("plan_version")
        if isinstance(version, str) and _SAFE_PLAN_VERSION.fullmatch(version):
            plan_preview["plan_version"] = version
        steps = source_preview.get("steps")
        if isinstance(steps, (list, tuple)) and all(
            isinstance(step, str) and step in {"connect", "validate", "train", "log"}
            for step in steps
        ):
            plan_preview["steps"] = list(steps)
        permissions = source_preview.get("permissions")
        if isinstance(permissions, (list, tuple)) and all(
            isinstance(item, str) and item in _SAFE_PERMISSION for item in permissions
        ):
            plan_preview["permissions"] = list(permissions)
        for key in ("input_fields_count", "estimated_cost", "cost_cap", "llm_cap"):
            value = source_preview.get(key)
            if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value)) and value >= 0:
                plan_preview[key] = value
        currency = source_preview.get("currency")
        if isinstance(currency, str) and re.fullmatch(r"[A-Z]{3}", currency):
            plan_preview["currency"] = currency
        approval_status = source_preview.get("approval_status")
        if isinstance(approval_status, str) and approval_status in {"unapproved", "approved"}:
            plan_preview["approval_status"] = approval_status
    source_metrics = safe.get("metrics", {})
    metrics = {
        str(key): float(value)
        for key, value in source_metrics.items()
        if isinstance(source_metrics, dict)
        and isinstance(key, str)
        and key in _SAFE_METRIC
        and isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(float(value))
    } if isinstance(source_metrics, dict) else {}
    source_validation = safe.get("validation", {})
    validation: dict[str, Any] = {}
    if isinstance(source_validation, dict):
        for key in ("valid", "target_present"):
            if isinstance(source_validation.get(key), bool):
                validation[key] = source_validation[key]
        for key in (
            "row_count",
            "column_count",
            "missing_value_cells",
            "columns_with_missing_values",
            "duplicate_rows",
            "target_missing",
            "target_class_count",
        ):
            value = source_validation.get(key)
            if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
                validation[key] = value
    status = safe.get("status")
    quarantine_status = safe.get("quarantine_status")
    return {
        "run_id": run_id,
        "status": (
            status
            if isinstance(status, str)
            and status in {"completed", "failed", "blocked", "quarantined"}
            else "unknown"
        ),
        "status_timeline": timeline,
        "plan_preview": plan_preview,
        "validation": validation,
        "selected_model": (
            safe.get("selected_model")
            if isinstance(safe.get("selected_model"), str)
            and safe.get("selected_model") in {"baseline", "challenger"}
            else None
        ),
        "metrics": metrics,
        "drift_summary": _safe_drift(safe.get("drift_summary")),
        "quarantine_status": (
            quarantine_status
            if isinstance(quarantine_status, str) and quarantine_status in {"passed", "blocked"}
            else "unknown"
        ),
        "redaction_status": "passed",
    }


def create_app(
    runs_dir: str | Path | None = None,
    *,
    runner_factory: Callable[[Path], LocalChurnRunner] | None = None,
) -> FastAPI:
    """Create a local control plane backed by one run directory and exact approvals."""

    root = Path(runs_dir).expanduser().resolve() if runs_dir is not None else DEFAULT_RUNS_DIR
    quarantine = ConnectorQuarantine()
    gate = ApprovalGate()
    proposer = LocalChurnPlanProposer()
    proposals: dict[str, _ProposalRecord] = {}
    app = FastAPI(title="Local MLOps control plane", docs_url=None, redoc_url=None, openapi_url=None)

    def proposal_payload(plan: PlanSpec, dataset_path: str, status: str) -> dict[str, Any]:
        cost_cap = float(plan.estimated_cost or 0.0)
        llm_cap = int(plan.estimated_llm_tokens or 0)
        digest = plan_hash(plan, max_external_cost=cost_cap, max_llm_tokens=llm_cap)
        proposals[digest] = _ProposalRecord(plan, dataset_path, cost_cap, llm_cap)
        input_values = plan.inputs
        payload = {
            "status": status,
            "plan_hash": digest,
            "plan_id": plan.plan_id,
            "plan_version": plan.version,
            "steps": plan.steps,
            "permissions": plan.permissions,
            "estimated_cost": plan.estimated_cost,
            "estimated_llm": plan.estimated_llm_tokens,
            "currency": plan.currency,
            "cost_cap": cost_cap,
            "llm_cap": llm_cap,
            "dataset_name": Path(dataset_path).name,
            "target_column": input_values.get("target_column"),
            "drift_summary": _safe_drift(input_values.get("drift_summary")),
        }
        try:
            return quarantine.sanitize_summary(payload)
        except QuarantineViolation:
            proposals.pop(digest, None)
            raise HTTPException(status_code=400, detail="proposal contains unsafe metadata") from None

    def load_frame(path: str):
        from src.contracts.types import RunContext

        context = RunContext(
            run_id="local-drift-inspection",
            plan_id="local-drift-inspection",
            plan_hash="read-only-dry-run",
            plan_version="v1",
            is_dry_run=True,
            allowed_capabilities=("local_read",),
            cost_limits=CostLimits(max_llm_tokens=0, max_external_cost=0.0, currency=None),
            approval=None,
        )
        return LocalFileDataSource().connect(path, context)

    def make_runner() -> LocalChurnRunner:
        if runner_factory is not None:
            return runner_factory(root)
        return LocalChurnRunner(
            data_source=LocalFileDataSource(),
            trainer=SklearnTrainer(),
            tracker=LocalTracker(root),
            approval_gate=gate,
            quarantine=quarantine,
        )

    @app.get("/", response_class=HTMLResponse)
    def index() -> str:
        return _PAGE

    @app.get("/api/runs")
    def list_runs() -> list[dict[str, Any]]:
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

    @app.get("/api/connectors")
    def connector_status() -> list[dict[str, Any]]:
        return [
            {"name": "Local CSV / Parquet", "status": "available", "read_only": True, "quarantine_status": "enforced"},
            {"name": "SQLite", "status": "available", "read_only": True, "quarantine_status": "enforced"},
            {"name": "PostgreSQL", "status": "requires explicit local configuration and table allowlist", "read_only": True, "quarantine_status": "enforced"},
        ]

    @app.post("/api/proposals")
    def propose(request: ProposalRequest) -> dict[str, Any]:
        try:
            plan = proposer.propose(
                PlanRequest(request.prompt, request.dataset_path, request.target_column)
            )
        except PlanProposalError:
            raise HTTPException(status_code=400, detail="request is outside the local churn proposal scope") from None
        return proposal_payload(plan, request.dataset_path, "unapproved")

    @app.post("/api/drift/propose")
    def drift_propose(request: DriftRequest) -> dict[str, Any]:
        try:
            summary = evaluate_drift(
                load_frame(request.reference_path),
                load_frame(request.current_path),
                target_column=request.target_column,
                threshold=request.threshold,
            )
            plan = proposal_from_drift(
                summary, dataset_path=request.current_path, target_column=request.target_column
            )
        except (OSError, ValueError):
            raise HTTPException(status_code=400, detail="local datasets could not be compared") from None
        if plan is None:
            return {"status": "no_drift", "drift_summary": summary.as_safe_dict(), "proposal": None}
        payload = proposal_payload(plan, request.current_path, "unapproved")
        return {"status": "proposal_created", "drift_summary": summary.as_safe_dict(), "proposal": payload}

    @app.post("/api/proposals/{digest}/approve")
    def approve(digest: str, request: ApprovalRequest) -> dict[str, Any]:
        if request.plan_hash != digest:
            raise HTTPException(status_code=400, detail="approval hash does not match displayed proposal")
        record = proposals.get(digest)
        if record is None:
            raise HTTPException(status_code=404, detail="proposal not found; create a new proposal")
        approval = PlanApproval(
            plan_hash=plan_hash(
                record.plan,
                max_external_cost=record.cost_cap,
                max_llm_tokens=record.llm_cap,
            ),
            plan_version=record.plan.version,
            permissions=record.plan.permissions,
            max_external_cost=record.cost_cap,
            max_llm_tokens=record.llm_cap,
        )
        try:
            gate.require_approved(record.plan, approval)
        except PermissionError:
            raise HTTPException(status_code=400, detail="proposal no longer passes the approval gate") from None
        record.approval = approval
        return {"status": "approved", "plan_hash": digest, "permissions": record.plan.permissions, "cost_cap": record.cost_cap, "llm_cap": record.llm_cap}

    @app.post("/api/proposals/{digest}/run")
    def run_approved(digest: str, request: ApprovalRequest) -> dict[str, Any]:
        if request.plan_hash != digest:
            raise HTTPException(status_code=400, detail="run hash does not match displayed proposal")
        record = proposals.get(digest)
        if record is None or record.approval is None:
            raise HTTPException(status_code=403, detail="explicit exact-hash approval is required")
        try:
            gate.require_approved(record.plan, record.approval)
            result = make_runner().run(record.plan, record.approval)
        except Exception:
            raise HTTPException(status_code=400, detail="run failed or was blocked; no data or credentials were returned") from None
        safe = _safe_run(Path(result.tracked_artifacts.uri), quarantine)
        return {
            "run_id": safe["run_id"],
            "status": safe["status"],
            "plan_hash": result.plan_hash,
            "metrics": safe["metrics"],
            "drift_summary": safe["drift_summary"],
            "quarantine_status": safe["quarantine_status"],
            "redaction_status": safe["redaction_status"],
        }

    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8000)
