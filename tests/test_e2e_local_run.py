"""End-to-end tests for the approved local churn workflow."""

import json
import sys
import tempfile
import unittest
from pathlib import Path

import pandas as pd

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.contracts.planning import plan_hash
from src.contracts.types import PlanApproval, PlanSpec
from src.connectors.local_files import LocalFileDataSource
from src.core.gates import ApprovalRequiredError
from src.core.runner import LocalChurnRunner
from src.trackers.local_tracker import LocalTracker
from src.trainers.sklearn_trainer import SklearnTrainer


def build_dataset(path: Path) -> None:
    """Write a small local churn fixture with one missing value and duplicate."""

    frame = pd.DataFrame(
        {
            "tenure_months": list(range(48)),
            "monthly_charge": [float(35 + (index % 7) * 8) for index in range(48)],
            "contract": ["annual" if index % 3 else "monthly" for index in range(48)],
            "churn": [int(index % 4 == 0 or index % 7 == 0) for index in range(48)],
        }
    )
    frame.loc[3, "monthly_charge"] = None
    frame = pd.concat([frame, frame.iloc[[0]]], ignore_index=True)
    frame.to_csv(path, index=False)


def approved_plan(dataset_path: Path) -> tuple[PlanSpec, PlanApproval]:
    """Build an exact-hash approval for the local read/train/write workflow."""

    plan = PlanSpec(
        plan_id="local-churn",
        version="v1",
        steps=("connect", "validate", "train", "log"),
        inputs={
            "dataset_path": str(dataset_path),
            "target_column": "churn",
            "trainer_parameters": {"random_state": 17},
        },
        permissions=("local_read", "local_train", "local_artifact_write"),
        estimated_cost=0.0,
        estimated_llm_tokens=0,
        currency="USD",
    )
    approval = PlanApproval(
        plan_hash=plan_hash(plan, max_external_cost=0.0, max_llm_tokens=0),
        plan_version=plan.version,
        permissions=plan.permissions,
        max_external_cost=0.0,
        max_llm_tokens=0,
    )
    return plan, approval


class LocalWorkflowTests(unittest.TestCase):
    def test_approved_local_csv_workflow_connects_trains_and_logs(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            csv_path = root / "churn.csv"
            build_dataset(csv_path)
            plan, approval = approved_plan(csv_path)
            runner = LocalChurnRunner(
                data_source=LocalFileDataSource(),
                trainer=SklearnTrainer(),
                tracker=LocalTracker(root / "runs"),
            )

            result = runner.run(plan, approval)

            self.assertEqual(result.plan_hash, approval.plan_hash)
            self.assertTrue(result.validation.valid)
            self.assertEqual(result.validation.missing_values["monthly_charge"], 1)
            self.assertEqual(result.validation.duplicate_rows, 1)
            self.assertIn("baseline_f1_weighted", result.training.metrics)
            self.assertIn("challenger_f1_weighted", result.training.metrics)
            metrics_path = Path(result.tracked_artifacts.uri) / "metrics.json"
            self.assertTrue(metrics_path.is_file())
            self.assertTrue((Path(result.tracked_artifacts.uri) / "baseline.joblib").is_file())
            self.assertTrue((Path(result.tracked_artifacts.uri) / "challenger.joblib").is_file())
            summary = json.loads(metrics_path.read_text(encoding="utf-8"))
            self.assertEqual(summary["plan_hash"], approval.plan_hash)
            self.assertEqual(summary["selected_model"], result.training.selected_model)

    def test_runner_blocks_before_connect_without_approval(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            csv_path = Path(temp_dir) / "missing.csv"
            plan, _ = approved_plan(csv_path)
            runner = LocalChurnRunner(
                data_source=LocalFileDataSource(),
                trainer=SklearnTrainer(),
                tracker=LocalTracker(Path(temp_dir) / "runs"),
            )

            with self.assertRaises(ApprovalRequiredError):
                runner.run(plan, None)
            self.assertFalse((Path(temp_dir) / "runs").exists())


if __name__ == "__main__":
    unittest.main()
