"""Local control-plane API/UI tests for proposals, approval, and safe summaries."""

import json
import tempfile
import unittest
from pathlib import Path

from fastapi import HTTPException

from scripts.seed_demo_run import seed_ui_scenarios, synthetic_churn_frame
from src.inspection.app import ApprovalRequest, DriftRequest, ProposalRequest, create_app


def endpoint(app, path: str, method: str):
    return next(route.endpoint for route in app.routes if route.path == path and method in route.methods)


class ControlPlaneUITests(unittest.TestCase):
    def test_dag_comparison_drift_and_polled_events_are_allowlisted(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            run_dir = Path(temp_dir) / "demo-observe"
            run_dir.mkdir()
            (run_dir / "metrics.json").write_text(
                json.dumps(
                    {
                        "run_id": "demo-observe",
                        "status": "completed",
                        "status_timeline": [
                            {"stage": "connect", "status": "completed", "duration_ms": 12.5},
                            {"stage": "validate", "status": "completed", "duration_ms": 20},
                            {"stage": "train", "status": "completed", "duration_ms": 150},
                            {"stage": "log", "status": "completed", "duration_ms": 8},
                        ],
                        "validation": {"row_count": 48, "column_count": 4},
                        "metrics": {
                            "baseline_accuracy": 0.66,
                            "challenger_accuracy": 0.71,
                            "baseline_f1_weighted": 0.61,
                            "challenger_f1_weighted": 0.69,
                            "test_rows": 10,
                        },
                        "drift_summary": {"threshold": 0.25, "feature_shift_scores": [0.1, 0.8], "feature_names": ["SECRET_COLUMN_SENTINEL"]},
                        "raw_rows": [{"customer": "RAW_ROW_SENTINEL"}],
                    }
                ),
                encoding="utf-8",
            )
            blocked_dir = Path(temp_dir) / "demo-blocked"
            blocked_dir.mkdir()
            (blocked_dir / "metrics.json").write_text(
                json.dumps(
                    {
                        "run_id": "demo-blocked",
                        "status": "quarantined",
                        "status_timeline": [{"stage": "train", "status": "completed"}],
                        "metrics": {"baseline_accuracy": 0.8},
                    }
                ),
                encoding="utf-8",
            )
            app = create_app(temp_dir)
            runs = {item["run_id"]: item for item in endpoint(app, "/api/runs", "GET")()}
            run = runs["demo-observe"]
            events = endpoint(app, "/api/events", "GET")()
            self.assertEqual([node["stage"] for node in run["stage_dag"]], ["connect", "validate", "train", "evaluate", "log"])
            self.assertEqual(run["stage_dag"][0]["duration_ms"], 12.5)
            self.assertEqual(run["stage_dag"][1]["counts"], {"row_count": 48, "column_count": 4})
            self.assertEqual(run["stage_dag"][3]["status"], "completed")
            self.assertEqual(runs["demo-blocked"]["stage_dag"][3]["status"], "blocked")
            self.assertEqual(run["drift_summary"]["feature_shift_scores"], [0.1, 0.8])
            payload = json.dumps({"run": run, "events": events})
            for forbidden in ("RAW_ROW_SENTINEL", "SECRET_COLUMN_SENTINEL", "raw_rows", "feature_names"):
                self.assertNotIn(forbidden, payload)
            self.assertEqual(set(events["events"][0]), {"event_id", "run_id", "stage", "status", "duration_ms", "counts"})

    def test_page_has_svg_comparison_and_polling_but_no_auto_run_control(self) -> None:
        page = endpoint(create_app(), "/", "GET")()
        self.assertIn('id="metric-chart"', page)
        self.assertIn("setInterval(loadEvents,5000)", page)
        self.assertIn("duration not recorded", page)
        self.assertIn("/api/events", page)
        self.assertNotIn("Run now", page)

    def test_ui_exposes_four_tabs_and_switches_between_multiple_runs(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            seed_ui_scenarios(temp_dir)
            reused = seed_ui_scenarios(temp_dir)
            self.assertTrue(all(was_reused for _, was_reused in reused))
            app = create_app(temp_dir)
            page = endpoint(app, "/", "GET")()
            runs = endpoint(app, "/api/runs", "GET")()

            self.assertIn('data-tab="runs"', page)
            self.assertIn('data-tab="proposal"', page)
            self.assertIn('data-tab="connectors"', page)
            self.assertIn('data-tab="drift"', page)
            self.assertIn("button.onclick=()=>showRun(run)", page)
            self.assertEqual(len(runs), 3)
            by_id = {run["run_id"]: run for run in runs}
            self.assertEqual(by_id["demo-approved-local-churn"]["status"], "completed")
            self.assertEqual(by_id["demo-drift-flagged"]["status"], "blocked")
            self.assertFalse(by_id["demo-drift-flagged"]["plan_preview"]["approval_status"] == "approved")
            self.assertEqual(by_id["demo-quarantined-connector"]["status"], "quarantined")
            self.assertEqual(
                [node["stage"] for node in by_id["demo-approved-local-churn"]["stage_dag"]],
                ["connect", "validate", "train", "evaluate", "log"],
            )
            for run_dir in Path(temp_dir).iterdir():
                self.assertEqual({path.name for path in run_dir.iterdir()}, {"metrics.json"})

    def test_proposal_stays_unapproved_until_exact_hash_is_approved_then_runs(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            dataset = root / "churn.csv"
            synthetic_churn_frame().to_csv(dataset, index=False)
            runs_dir = root / "runs"
            app = create_app(runs_dir)
            propose = endpoint(app, "/api/proposals", "POST")
            approve = endpoint(app, "/api/proposals/{digest}/approve", "POST")
            run = endpoint(app, "/api/proposals/{digest}/run", "POST")
            proposal = propose(
                ProposalRequest(
                    prompt="Create a churn prediction plan",
                    dataset_path=str(dataset),
                    target_column="churn",
                )
            )
            self.assertEqual(proposal["status"], "unapproved")
            self.assertTrue(proposal["plan_hash"])
            self.assertEqual(proposal["permissions"], ["local_read", "local_train", "local_artifact_write"])
            self.assertEqual(proposal["llm_cap"], 0)
            self.assertEqual(proposal["cost_cap"], 0.0)
            self.assertNotIn(str(root), json.dumps(proposal))

            with self.assertRaises(HTTPException) as blocked:
                run(proposal["plan_hash"], ApprovalRequest(plan_hash=proposal["plan_hash"]))
            self.assertEqual(blocked.exception.status_code, 403)
            with self.assertRaises(HTTPException) as mismatch:
                approve(proposal["plan_hash"], ApprovalRequest(plan_hash="0" * 64))
            self.assertEqual(mismatch.exception.status_code, 400)

            approved = approve(
                proposal["plan_hash"], ApprovalRequest(plan_hash=proposal["plan_hash"])
            )
            self.assertEqual(approved["status"], "approved")
            result = run(
                proposal["plan_hash"], ApprovalRequest(plan_hash=proposal["plan_hash"])
            )
            self.assertEqual(result["status"], "completed")
            self.assertTrue(result["run_id"])
            self.assertNotIn(str(dataset), json.dumps(result))
            self.assertNotIn("model_files", json.dumps(result))
            self.assertNotIn("PRIVATE", json.dumps(result))

    def test_drift_check_returns_aggregate_unapproved_proposal_only(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            reference = root / "reference.csv"
            current = root / "current.csv"
            synthetic_churn_frame().to_csv(reference, index=False)
            changed = synthetic_churn_frame()
            changed["tenure_months"] = changed["tenure_months"] + 90
            changed["churn"] = [1] * 36 + [0] * 12
            changed.to_csv(current, index=False)
            app = create_app(root / "runs")
            drift = endpoint(app, "/api/drift/propose", "POST")
            result = drift(
                DriftRequest(
                    reference_path=str(reference),
                    current_path=str(current),
                    target_column="churn",
                    threshold=0.25,
                )
            )
            self.assertTrue(result["drift_summary"]["retraining_recommended"])
            self.assertEqual(result["proposal"]["status"], "unapproved")
            serialized = json.dumps(result)
            self.assertNotIn(str(root), serialized)
            self.assertNotIn("monthly", serialized)

    def test_run_inspection_drops_rows_binaries_and_credential_values(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            run_dir = Path(temp_dir) / "demo-hostile-summary"
            run_dir.mkdir()
            (run_dir / "metrics.json").write_text(
                json.dumps(
                    {
                        "run_id": "demo-hostile-summary",
                        "status": "completed",
                        "status_timeline": [{"stage": "train", "status": "completed", "raw": "ROW_SENTINEL"}],
                        "plan_preview": {"steps": ["ROW_SENTINEL"], "plan_hash": "fake-customer-row"},
                        "validation": {"row_count": "ROW_SENTINEL", "valid": True},
                        "selected_model": "ROW_SENTINEL",
                        "metrics": {"customer_ssn": 123456789, "baseline_accuracy": 0.8},
                        "drift_summary": {"feature_shift_score": 0.3, "customer_value": "ROW_SENTINEL"},
                        "api_key": "SECRET_SENTINEL",
                        "raw_rows": [{"customer": "ROW_SENTINEL"}],
                        "model_files": {"baseline": "MODEL_BINARY_SENTINEL.joblib"},
                        "quarantine_status": "passed",
                    }
                ),
                encoding="utf-8",
            )
            app = create_app(temp_dir)
            dsn_dir = Path(temp_dir) / "demo-dsn-summary"
            dsn_dir.mkdir()
            (dsn_dir / "metrics.json").write_text(
                json.dumps(
                    {
                        "run_id": "demo-dsn-summary",
                        "status": "completed",
                        "database": "postgres://alice:DB_SECRET_SENTINEL@db.local/app",
                    }
                ),
                encoding="utf-8",
            )
            results = endpoint(app, "/api/runs", "GET")()
            result = {item["run_id"]: item for item in results}
            encoded = json.dumps({"runs": result, "events": endpoint(app, "/api/events", "GET")()})
            for forbidden in (
                "ROW_SENTINEL",
                "SECRET_SENTINEL",
                "DB_SECRET_SENTINEL",
                "MODEL_BINARY_SENTINEL",
                "customer_ssn",
                "raw_rows",
                "model_files",
            ):
                self.assertNotIn(forbidden, encoded)
            self.assertEqual(result["demo-hostile-summary"]["metrics"], {"baseline_accuracy": 0.8})
            self.assertIsNone(result["demo-hostile-summary"]["selected_model"])
            self.assertEqual(result["demo-dsn-summary"]["status"], "quarantined")

    def test_connector_status_is_allowlisted_and_does_not_expose_dsn(self) -> None:
        app = create_app()
        result = endpoint(app, "/api/connectors", "GET")()
        encoded = json.dumps(result)
        self.assertEqual({item["name"] for item in result}, {"Local CSV / Parquet", "SQLite", "PostgreSQL"})
        self.assertNotIn("dsn", encoded.lower())
        self.assertNotIn("postgres://", encoded.lower())


if __name__ == "__main__":
    unittest.main()
