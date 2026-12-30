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
from src.trackers.local_tracker import LocalTracker
from src.trainers.sklearn_trainer import SklearnTrainer


DEMO_PLAN_ID = "demo-approved-local-churn"
DEMO_RUN_ID = "demo-approved-local-churn"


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


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--runs-dir",
        type=Path,
        default=DEFAULT_RUNS_DIR,
        help="Run directory shared with the inspection app",
    )
    args = parser.parse_args()
    destination, reused = seed_demo_run(args.runs_dir)
    action = "Already seeded" if reused else "Seeded"
    print(f"{action}: {destination}")
    print("Saved: metrics.json only; synthetic rows and model binaries were temporary")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
