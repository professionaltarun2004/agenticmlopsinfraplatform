"""Create one approved, synthetic run summary for the local inspection view."""

import argparse
import json
import sys
import tempfile
from pathlib import Path

import pandas as pd

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.contracts.planning import plan_hash
from src.contracts.types import PlanApproval, PlanSpec
from src.connectors.local_files import LocalFileDataSource
from src.core.gates import ApprovalGate
from src.core.paths import DEFAULT_RUNS_DIR
from src.core.runner import LocalChurnRunner
from src.core.drift import DriftSummary, proposal_from_drift
from src.trackers.local_tracker import LocalTracker
from src.trainers.sklearn_trainer import SklearnTrainer


DEMO_PLAN_ID = "demo-approved-local-churn"
DEMO_RUN_ID = "demo-approved-local-churn"
DRIFT_DEMO_RUN_ID = "demo-drift-flagged"
QUARANTINE_DEMO_RUN_ID = "demo-quarantined-connector"


def synthetic_churn_frame() -> pd.DataFrame:
    """Return a compact deterministic synthetic churn dataset."""

    rows = 48
    return pd.DataFrame(
        {
            "tenure_months": list(range(rows)),
            "monthly_charge": [float(32 + (index % 8) * 6) for index in range(rows)],
            "contract": ["annual" if index % 3 else "monthly" for index in range(rows)],
            "churn": [int(index % 4 == 0 or index % 7 == 0) for index in range(rows)],
        }
    )


def _existing_demo(destination: Path) -> bool:
    """Return true only for a complete existing seed; never replace user files."""

    if not destination.exists():
        return False
    summary_path = destination / "metrics.json"
    existing_files = {path.name for path in destination.iterdir()}
    if existing_files != {"metrics.json"} or not summary_path.is_file():
        raise FileExistsError("demo destination exists with unexpected contents; refusing to change it")
    try:
        summary = json.loads(summary_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise FileExistsError("existing demo summary is unreadable; refusing to change it") from error
    if (
        summary.get("demo_seeded") is not True
        or summary.get("plan_id") != DEMO_PLAN_ID
        or summary.get("model_files") != {}
    ):
        raise FileExistsError("existing demo path is not a safe seed; refusing to change it")
    return True


def seed_demo_run(runs_dir: str | Path = DEFAULT_RUNS_DIR) -> tuple[Path, bool]:
    """Run an approved synthetic workflow and persist only its safe summary.

    Returns the final run directory and whether an existing seed was reused.
    Dataset and fitted model artifacts are confined to an automatically cleaned
    temporary directory. The final ``runs/<demo-id>`` contains metrics.json only.
    """

    root = Path(runs_dir).expanduser().resolve()
    destination = root / DEMO_RUN_ID
    if _existing_demo(destination):
        return destination, True

    with tempfile.TemporaryDirectory(prefix="mlops-demo-seed-") as temp_dir:
        temporary_root = Path(temp_dir)
        dataset_path = temporary_root / "synthetic-churn.csv"
        synthetic_churn_frame().to_csv(dataset_path, index=False)
        plan = PlanSpec(
            plan_id=DEMO_PLAN_ID,
            version="v1",
            steps=("connect", "validate", "train", "log"),
            inputs={
                "dataset_path": str(dataset_path),
                "target_column": "churn",
                "trainer_parameters": {"random_state": 29},
            },
            permissions=("local_read", "local_train", "local_artifact_write"),
            estimated_cost=0.0,
            estimated_llm_tokens=0,
            currency="USD",
        )
        approval = PlanApproval(
            plan_hash=plan_hash(
                plan,
                max_external_cost=0.0,
                max_llm_tokens=0,
            ),
            plan_version=plan.version,
            permissions=plan.permissions,
            max_external_cost=0.0,
            max_llm_tokens=0,
        )
        ApprovalGate().require_approved(plan, approval)
        result = LocalChurnRunner(
            data_source=LocalFileDataSource(),
            trainer=SklearnTrainer(),
            tracker=LocalTracker(temporary_root / "temporary-runs"),
        ).run(plan, approval)

        temporary_summary_path = Path(result.tracked_artifacts.uri) / "metrics.json"
        summary = json.loads(temporary_summary_path.read_text(encoding="utf-8"))
        summary["run_id"] = DEMO_RUN_ID
        summary["demo_seeded"] = True
        summary["model_files"] = {}

    root.mkdir(parents=True, exist_ok=True)
    destination.mkdir(exist_ok=False)
    summary_path = destination / "metrics.json"
    with summary_path.open("x", encoding="utf-8") as stream:
        json.dump(summary, stream, sort_keys=True, indent=2, allow_nan=False)
        stream.write("\n")
    return destination, False


def _write_demo_summary(root: Path, run_id: str, marker: str, summary: dict[str, object]) -> tuple[Path, bool]:
    """Create or reuse one summary-only scenario without overwriting user data."""

    destination = root / run_id
    if destination.exists():
        summary_path = destination / "metrics.json"
        if {path.name for path in destination.iterdir()} != {"metrics.json"} or not summary_path.is_file():
            raise FileExistsError("demo scenario path has unexpected contents; refusing to change it")
        try:
            existing = json.loads(summary_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            raise FileExistsError("existing demo scenario summary is unreadable") from error
        if existing.get("ui_scenario") != marker or existing.get("model_files") != {}:
            raise FileExistsError("existing path is not a safe demo scenario")
        return destination, True

    destination.mkdir(parents=True, exist_ok=False)
    summary_path = destination / "metrics.json"
    with summary_path.open("x", encoding="utf-8") as stream:
        json.dump(summary, stream, sort_keys=True, indent=2, allow_nan=False)
        stream.write("\n")
    return destination, False


def seed_ui_scenarios(runs_dir: str | Path = DEFAULT_RUNS_DIR) -> list[tuple[Path, bool]]:
    """Seed three safe run states for immediate multi-run UI inspection.

    The completed baseline/challenger workflow uses the existing approved seed.
    The drift and quarantine cases are summary-only fixtures and never contain
    raw rows, credentials, or serialized model artifacts.
    """

    root = Path(runs_dir).expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
    results = [seed_demo_run(root)]

    drift = DriftSummary(
        feature_shift_score=0.72,
        label_shift_score=0.31,
        shifted_feature_count=2,
        feature_count=3,
        threshold=0.25,
        retraining_recommended=True,
    )
    drift_plan = proposal_from_drift(
        drift, dataset_path="synthetic/current-churn.csv", target_column="churn"
    )
    assert drift_plan is not None
    digest = plan_hash(drift_plan, max_external_cost=0.0, max_llm_tokens=0)
    drift_summary: dict[str, object] = {
        "run_id": DRIFT_DEMO_RUN_ID,
        "ui_scenario": "drift-flagged-unapproved",
        "plan_id": drift_plan.plan_id,
        "plan_hash": digest,
        "plan_version": drift_plan.version,
        "selected_model": None,
        "metrics": {"baseline_accuracy": 0.66, "challenger_accuracy": 0.70},
        "model_files": {},
        "status": "blocked",
        "status_timeline": [
            {"stage": "connect", "status": "completed"},
            {"stage": "validate", "status": "completed"},
            {"stage": "train", "status": "blocked"},
            {"stage": "log", "status": "blocked"},
        ],
        "validation": {"valid": True, "row_count": 48, "column_count": 4},
        "plan_preview": {
            "plan_hash": digest,
            "plan_version": drift_plan.version,
            "steps": drift_plan.steps,
            "permissions": drift_plan.permissions,
            "input_fields_count": len(drift_plan.inputs),
            "estimated_cost": 0.0,
            "currency": None,
            "approval_status": "unapproved",
            "cost_cap": 0.0,
            "llm_cap": 0,
        },
        "drift_summary": drift.as_safe_dict(),
        "quarantine_status": "passed",
        "redaction_status": "passed",
    }
    results.append(
        _write_demo_summary(root, DRIFT_DEMO_RUN_ID, "drift-flagged-unapproved", drift_summary)
    )

    quarantine_summary: dict[str, object] = {
        "run_id": QUARANTINE_DEMO_RUN_ID,
        "ui_scenario": "quarantined-connector",
        "plan_id": "demo-rogue-connector",
        "selected_model": None,
        "metrics": {},
        "model_files": {},
        "status": "quarantined",
        "status_timeline": [
            {"stage": "connect", "status": "failed"},
            {"stage": "validate", "status": "blocked"},
            {"stage": "train", "status": "blocked"},
            {"stage": "log", "status": "blocked"},
        ],
        "validation": {},
        "plan_preview": {},
        "drift_summary": {},
        "quarantine_status": "blocked",
        "redaction_status": "passed",
    }
    results.append(
        _write_demo_summary(
            root,
            QUARANTINE_DEMO_RUN_ID,
            "quarantined-connector",
            quarantine_summary,
        )
    )
    return results


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--runs-dir",
        type=Path,
        default=DEFAULT_RUNS_DIR,
        help="Run directory shared with the inspection app",
    )
    parser.add_argument(
        "--ui-scenarios",
        action="store_true",
        help="Add summary-only drift and quarantine examples alongside the approved demo run",
    )
    args = parser.parse_args()
    if args.ui_scenarios:
        for destination, reused in seed_ui_scenarios(args.runs_dir):
            action = "Already seeded" if reused else "Seeded"
            print(f"{action}: {destination}")
        print("Saved: summary JSON only; no raw rows, credentials, or model binaries")
        return 0
    destination, reused = seed_demo_run(args.runs_dir)
    action = "Already seeded" if reused else "Seeded"
    print(f"{action}: {destination}")
    print("Saved: metrics.json only; synthetic rows and model binaries were temporary")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
