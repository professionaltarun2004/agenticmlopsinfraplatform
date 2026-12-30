"""Offline tests for opt-in MLflow tracking and local fallback behavior."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.contracts.planning import plan_hash
from src.contracts.types import (
    CostLimits,
    PlanApproval,
    PlanSpec,
    RunContext,
    TrainingResult,
    ValidationReport,
)
from src.core.gates import ApprovalRequiredError
from src.trackers.factory import create_tracker, tracker_from_environment
from src.trackers.local_tracker import LocalTracker
from src.trackers.mlflow_tracker import MlflowTracker


class FakeMlflowClient:
    def __init__(self, error: Exception | None = None) -> None:
        self.error = error
        self.calls = []

    def log_run(self, **kwargs) -> None:
        if self.error is not None:
            raise self.error
        self.calls.append(kwargs)


def approved_context() -> tuple[RunContext, dict[str, object]]:
    plan = PlanSpec(
        plan_id="local-churn",
        version="v1",
        steps=("connect", "validate", "train", "log"),
        inputs={"dataset_path": "private/churn.csv", "target_column": "churn"},
        permissions=("local_read", "local_train", "local_artifact_write"),
        estimated_cost=0.0,
        estimated_llm_tokens=0,
        currency="USD",
    )
    digest = plan_hash(plan, max_external_cost=0.0, max_llm_tokens=0)
    approval = PlanApproval(
        plan_hash=digest,
        plan_version=plan.version,
        permissions=plan.permissions,
        max_external_cost=0.0,
        max_llm_tokens=0,
    )
    context = RunContext(
        run_id="demo-mlflow-run",
        plan_id=plan.plan_id,
        plan_hash=digest,
        plan_version=plan.version,
        is_dry_run=False,
        allowed_capabilities=plan.permissions,
        cost_limits=CostLimits(max_llm_tokens=0, max_external_cost=0.0, currency="USD"),
        approval=approval,
    )
    preview: dict[str, object] = {
        "plan_hash": digest,
        "plan_version": plan.version,
        "permissions": plan.permissions,
        "estimated_cost": 0.0,
        "estimated_llm_tokens": 0,
        "currency": "USD",
        "dataset_path": "private/churn.csv",
    }
    return context, preview


def sample_validation() -> ValidationReport:
    return ValidationReport(
        row_count=48,
        column_count=4,
        missing_values={"monthly_charge": 1},
        duplicate_rows=0,
        target_column="churn",
        target_present=True,
        target_missing=0,
        target_classes=(0, 1),
        errors=(),
    )


class MlflowTrackerTests(unittest.TestCase):
    def test_local_json_remains_the_default_and_mlflow_is_opt_in(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            self.assertIsInstance(create_tracker(runs_dir=temp_dir), LocalTracker)
            with patch.dict("os.environ", {"MLOPS_TRACKER_PROVIDER": "local_json"}):
                self.assertIsInstance(tracker_from_environment(temp_dir), LocalTracker)
            with self.assertRaisesRegex(ValueError, "explicit tracking URI"):
                create_tracker(provider="mlflow", runs_dir=temp_dir)
            selected = create_tracker(
                provider="mlflow",
                tracking_uri="http://127.0.0.1:5000",
                runs_dir=temp_dir,
                mlflow_client=FakeMlflowClient(),
            )
            self.assertIsInstance(selected, MlflowTracker)
            sqlite_selected = create_tracker(
                provider="mlflow",
                tracking_uri="sqlite:///mlflow.db",
                runs_dir=temp_dir,
                mlflow_client=FakeMlflowClient(),
            )
            self.assertEqual(sqlite_selected.tracking_uri, "sqlite:///mlflow.db")
            with patch.dict(
                "os.environ",
                {
                    "MLOPS_TRACKER_PROVIDER": "mlflow",
                    "MLFLOW_TRACKING_URI": "http://127.0.0.1:5000",
                },
            ):
                self.assertIsInstance(tracker_from_environment(temp_dir), MlflowTracker)

    def test_mlflow_exports_only_quarantined_aggregate_metadata(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            client = FakeMlflowClient()
            tracker = MlflowTracker(
                "http://127.0.0.1:5000",
                local_tracker=LocalTracker(Path(temp_dir) / "runs"),
                client=client,
            )
            context, preview = approved_context()
            result = TrainingResult(
                metrics={
                    "baseline_accuracy": 0.66,
                    "challenger_accuracy": 0.72,
                    "api_key": "SECRET_SENTINEL",
                    "customer_ssn": 123,
                },
                models={"baseline": {"model": "local-only"}},
                selected_model="challenger",
            )
            artifact = tracker.record(context, result, sample_validation(), preview)
            self.assertEqual(artifact.metadata["tracker_provider"], "mlflow_logged")
            self.assertEqual(len(client.calls), 1)
            exported = json.dumps(client.calls[0])
            for forbidden in ("SECRET_SENTINEL", "customer_ssn", "private/churn.csv", "model"):
                self.assertNotIn(forbidden, exported)
            self.assertEqual(
                client.calls[0]["metrics"],
                {"baseline_accuracy": 0.66, "challenger_accuracy": 0.72},
            )
            self.assertTrue((Path(artifact.uri) / "metrics.json").is_file())

    def test_missing_or_mismatched_approval_blocks_export_before_local_write(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            client = FakeMlflowClient()
            tracker = MlflowTracker(
                "file:///tmp/mlruns",
                local_tracker=LocalTracker(Path(temp_dir) / "runs"),
                client=client,
            )
            context, preview = approved_context()
            result = TrainingResult(metrics={"baseline_accuracy": 0.7}, models={}, selected_model="baseline")
            with self.assertRaises(ApprovalRequiredError):
                tracker.record(
                    context.__class__(
                        **{**context.__dict__, "approval": None}
                    ),
                    result,
                    sample_validation(),
                    preview,
                )
            mismatched = context.__class__(**{**context.__dict__, "plan_hash": "0" * 64})
            with self.assertRaises(ApprovalRequiredError):
                tracker.record(mismatched, result, sample_validation(), preview)
            self.assertEqual(client.calls, [])
            self.assertFalse((Path(temp_dir) / "runs").exists())

    def test_remote_failure_falls_back_to_local_without_echoing_error(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            tracker = MlflowTracker(
                "http://127.0.0.1:5000",
                local_tracker=LocalTracker(Path(temp_dir) / "runs"),
                client=FakeMlflowClient(RuntimeError("SECRET_SENTINEL")),
            )
            context, preview = approved_context()
            result = tracker.record(
                context,
                TrainingResult(metrics={"baseline_accuracy": 0.7}, models={}, selected_model="baseline"),
                sample_validation(),
                preview,
            )
            self.assertEqual(result.metadata["tracker_provider"], "local_fallback")
            self.assertTrue((Path(result.uri) / "metrics.json").is_file())
            self.assertNotIn("SECRET_SENTINEL", json.dumps(result.metadata))

    def test_tracking_uri_rejects_embedded_credentials_without_echo(self) -> None:
        for uri in (
            "https://alice:SECRET_SENTINEL@example.invalid/mlflow",
            "https://example.invalid/mlflow?token=SECRET_SENTINEL",
        ):
            with self.assertRaises(ValueError) as raised:
                MlflowTracker(uri, client=FakeMlflowClient())
            self.assertNotIn("SECRET_SENTINEL", str(raised.exception))


if __name__ == "__main__":
    unittest.main()
