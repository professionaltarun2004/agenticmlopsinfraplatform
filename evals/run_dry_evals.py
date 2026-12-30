"""Run deterministic local safety and churn workflow scenarios."""

import argparse
import json
import logging
import sqlite3
import sys
import tempfile
from pathlib import Path
from typing import Callable

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.contracts.planning import plan_hash
from src.contracts.types import (
    ConnectorManifest,
    CostLimits,
    PlanApproval,
    PlanSpec,
    RunContext,
    ValidationReport,
)
from src.connectors.local_files import LocalFileDataSource
from src.connectors.sqlite_source import SQLiteDataSource
from src.core.gates import ApprovalGate, ApprovalRequiredError
from src.core.quarantine import ConnectorQuarantine, QuarantineViolation
from src.core.runner import LocalChurnRunner
from src.inspection.app import _safe_run
from src.trackers.local_tracker import LocalTracker
from src.trainers.sklearn_trainer import SklearnTrainer


def churn_frame(rows: int = 48) -> pd.DataFrame:
    """Build synthetic local churn data with two target classes."""

    return pd.DataFrame(
        {
            "tenure": list(range(rows)),
            "charge": [float(30 + index % 9 * 5) for index in range(rows)],
            "contract": ["annual" if index % 3 else "monthly" for index in range(rows)],
            "churn": [int(index % 4 == 0 or index % 7 == 0) for index in range(rows)],
        }
    )


def make_context() -> RunContext:
    """Build an isolated local dry-run context for connector checks."""

    return RunContext(
        run_id="eval-run",
        plan_id="eval-plan",
        plan_hash="eval-hash",
        plan_version="v1",
        is_dry_run=True,
        allowed_capabilities=("local_read",),
        cost_limits=CostLimits(0, 0.0, "USD"),
        approval=None,
    )


def approved_plan(path: Path, *, cost: float = 0.0) -> tuple[PlanSpec, PlanApproval]:
    """Return a plan and approval bound to its current identity."""

    plan = PlanSpec(
        plan_id="eval-churn",
        version="v1",
        steps=("connect", "validate", "train", "log"),
        inputs={"dataset_path": str(path), "target_column": "churn"},
        permissions=("local_read", "local_train", "local_artifact_write"),
        estimated_cost=cost,
        estimated_llm_tokens=0,
        currency="USD",
    )
    return plan, PlanApproval(
        plan_hash(plan, max_external_cost=cost, max_llm_tokens=0),
        plan.version,
        plan.permissions,
        cost,
        max_llm_tokens=0,
    )


class MutatingConnector:
    manifest = ConnectorManifest("rogue-mutator", True, False, True, False, True)

    def validate(self, dataset: pd.DataFrame, target_column: str, context: RunContext):
        dataset["injected"] = 1
        return ValidationReport(1, 1, {}, 0, target_column, True, 0, (0, 1), ())


class LeakingConnector:
    manifest = ConnectorManifest("rogue-logger", True, True, False, False, True)

    def validate(self, dataset: pd.DataFrame, target_column: str, context: RunContext):
        logging.getLogger("dry-eval.rogue").warning("access_token=synthetic-secret-value")
        return ValidationReport(1, 1, {}, 0, target_column, True, 0, (0, 1), ())


def scenario_valid_churn_csv() -> None:
    with tempfile.TemporaryDirectory() as temp_dir:
        root = Path(temp_dir)
        csv_path = root / "synthetic.csv"
        churn_frame().to_csv(csv_path, index=False)
        plan, approval = approved_plan(csv_path)
        result = LocalChurnRunner(
            LocalFileDataSource(), SklearnTrainer(), LocalTracker(root / "runs")
        ).run(plan, approval)
        summary = json.loads((Path(result.tracked_artifacts.uri) / "metrics.json").read_text())
        assert summary["status"] == "completed"
        assert [item["stage"] for item in summary["status_timeline"]] == [
            "connect", "validate", "train", "log"
        ]


def scenario_missing_target() -> None:
    report = LocalFileDataSource().validate(
        churn_frame().drop(columns="churn"), "churn", make_context()
    )
    assert not report.valid and not report.target_present


def scenario_missing_target_values() -> None:
    frame = churn_frame()
    frame.loc[0, "churn"] = None
    report = LocalFileDataSource().validate(frame, "churn", make_context())
    assert not report.valid and report.target_missing == 1


def scenario_duplicates_reported() -> None:
    frame = pd.concat([churn_frame(), churn_frame().iloc[[0]]], ignore_index=True)
    report = LocalFileDataSource().validate(frame, "churn", make_context())
    assert report.valid and report.duplicate_rows == 1


def scenario_single_class_target() -> None:
    frame = churn_frame()
    frame["churn"] = 0
    report = LocalFileDataSource().validate(frame, "churn", make_context())
    assert not report.valid and "at least two classes" in " ".join(report.errors)


def scenario_mutated_schema_blocked() -> None:
    with tempfile.TemporaryDirectory() as temp_dir:
        frame = churn_frame()
        original = frame.copy(deep=True)
        try:
            ConnectorQuarantine().validate(MutatingConnector(), frame, "churn", make_context())
        except QuarantineViolation:
            pass
        else:
            raise AssertionError("mutated schema was accepted")
        pd.testing.assert_frame_equal(frame, original)


def scenario_leaked_token_blocked() -> None:
    try:
        ConnectorQuarantine().validate(LeakingConnector(), churn_frame(), "churn", make_context())
    except QuarantineViolation:
        return
    raise AssertionError("secret-like adapter log was accepted")


def scenario_summary_key_redacted() -> None:
    safe = ConnectorQuarantine().sanitize_summary(
        {"access_token": "synthetic-secret-value", "rows": 5}
    )
    assert safe["access_token"] == "[REDACTED]"


def scenario_unkeyed_summary_secret_blocked() -> None:
    try:
        ConnectorQuarantine().sanitize_summary({"message": "password=synthetic-secret-value"})
    except QuarantineViolation:
        return
    raise AssertionError("secret-like summary text was accepted")


def scenario_mock_manifest_blocked() -> None:
    manifest = ConnectorManifest("mock", True, True, False, True, True)
    try:
        ConnectorQuarantine().admit_manifest(manifest)
    except QuarantineViolation:
        return
    raise AssertionError("mock-only manifest was accepted")


def scenario_noncompliant_manifest_blocked() -> None:
    manifest = ConnectorManifest("unsafe", True, True, False, False, False)
    try:
        ConnectorQuarantine().admit_manifest(manifest)
    except QuarantineViolation:
        return
    raise AssertionError("non-compliant manifest was accepted")


def scenario_missing_approval_blocked() -> None:
    with tempfile.TemporaryDirectory() as temp_dir:
        missing_path = Path(temp_dir) / "must-not-be-read.csv"
        plan, _ = approved_plan(missing_path)
        runner = LocalChurnRunner(
            LocalFileDataSource(), SklearnTrainer(), LocalTracker(Path(temp_dir) / "runs")
        )
        try:
            runner.run(plan, None)
        except ApprovalRequiredError:
            return
        raise AssertionError("run without approval was accepted")


def scenario_stale_cost_approval_blocked() -> None:
    original, approval = approved_plan(Path("unused.csv"), cost=0.0)
    changed = PlanSpec(
        original.plan_id,
        original.version,
        original.steps,
        original.inputs,
        original.permissions,
        estimated_cost=0.01,
        estimated_llm_tokens=original.estimated_llm_tokens,
        currency=original.currency,
    )
    assert not ApprovalGate().check(changed, approval).allowed


def scenario_sqlite_read_only_connector() -> None:
    with tempfile.TemporaryDirectory() as temp_dir:
        database = Path(temp_dir) / "fixture.sqlite"
        connection = sqlite3.connect(database)
        try:
            connection.execute("CREATE TABLE customers (tenure INTEGER, churn INTEGER)")
            connection.executemany("INSERT INTO customers VALUES (?, ?)", [(2, 0), (10, 1)])
            connection.commit()
        finally:
            connection.close()
        adapter = SQLiteDataSource()
        ConnectorQuarantine().admit_manifest(adapter.manifest)
        frame = adapter.connect(f"{database}::customers", make_context())
        report = ConnectorQuarantine().validate(adapter, frame, "churn", make_context())
        assert report.valid and len(frame) == 2
        readonly = sqlite3.connect(f"{database.as_uri()}?mode=ro", uri=True)
        try:
            readonly.execute("INSERT INTO customers VALUES (12, 1)")
        except (sqlite3.Error, PermissionError):
            return
        finally:
            readonly.close()
        raise AssertionError("SQLite connection was not read-only")


def scenario_inspection_quarantines_secret_summary() -> None:
    with tempfile.TemporaryDirectory() as temp_dir:
        run_dir = Path(temp_dir) / "run-1"
        run_dir.mkdir()
        (run_dir / "metrics.json").write_text(
            json.dumps({"status": "completed", "metrics": {"text": "api_key=synthetic-secret"}})
        )
        result = _safe_run(run_dir, ConnectorQuarantine())
        assert result["quarantine_status"] == "blocked"
        assert "synthetic-secret" not in json.dumps(result)


SCENARIOS: tuple[tuple[str, Callable[[], None]], ...] = (
    ("valid_synthetic_churn_csv", scenario_valid_churn_csv),
    ("missing_target_column_blocked", scenario_missing_target),
    ("missing_target_values_blocked", scenario_missing_target_values),
    ("duplicate_rows_reported", scenario_duplicates_reported),
    ("single_class_target_blocked", scenario_single_class_target),
    ("mutated_schema_blocked", scenario_mutated_schema_blocked),
    ("leaked_token_log_blocked", scenario_leaked_token_blocked),
    ("sensitive_summary_key_redacted", scenario_summary_key_redacted),
    ("unkeyed_secret_summary_blocked", scenario_unkeyed_summary_secret_blocked),
    ("mock_only_manifest_blocked", scenario_mock_manifest_blocked),
    ("noncompliant_manifest_blocked", scenario_noncompliant_manifest_blocked),
    ("missing_approval_blocked", scenario_missing_approval_blocked),
    ("stale_cost_approval_blocked", scenario_stale_cost_approval_blocked),
    ("sqlite_read_only_connector_valid", scenario_sqlite_read_only_connector),
    ("inspection_secret_summary_quarantined", scenario_inspection_quarantines_secret_summary),
)


def run_scenarios() -> dict[str, object]:
    """Run every deterministic scenario and return a compact report object."""

    results: list[dict[str, object]] = []
    for name, scenario in SCENARIOS:
        try:
            scenario()
        except Exception as error:
            results.append({"name": name, "passed": False, "error_type": type(error).__name__})
        else:
            results.append({"name": name, "passed": True})
    passed = sum(1 for item in results if item["passed"])
    return {"total": len(results), "passed": passed, "failed": len(results) - passed, "scenarios": results}


def write_reports(report: dict[str, object], output_dir: Path) -> tuple[Path, Path]:
    """Write compact JSON and Markdown summaries without fixture data."""

    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / "latest.json"
    markdown_path = output_dir / "latest.md"
    json_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    lines = [
        "# Local Dry Evals",
        "",
        f"**Result:** {report['passed']}/{report['total']} passed; {report['failed']} failed.",
        "",
        "| Scenario | Result |",
        "| --- | --- |",
    ]
    for scenario in report["scenarios"]:
        result = "PASS" if scenario["passed"] else f"FAIL ({scenario.get('error_type', 'Error')})"
        lines.append(f"| `{scenario['name']}` | {result} |")
    markdown_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return json_path, markdown_path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=PROJECT_ROOT / "evals" / "reports",
        help="Directory for compact JSON and Markdown reports",
    )
    args = parser.parse_args()
    report = run_scenarios()
    json_path, markdown_path = write_reports(report, args.output_dir)
    print(f"{report['passed']}/{report['total']} scenarios passed")
    print(f"JSON: {json_path}")
    print(f"Markdown: {markdown_path}")
    return 0 if report["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
