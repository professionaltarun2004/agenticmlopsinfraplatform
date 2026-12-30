"""Safety and approval tests for deterministic drift proposals."""

import json
import tempfile
import unittest
from pathlib import Path

import pandas as pd

from src.contracts.planning import plan_hash
from src.contracts.types import PlanApproval
from src.core.drift import evaluate_drift, proposal_from_drift
from src.core.gates import ApprovalGate
from src.inspection.app import create_app


class DriftObservabilityTests(unittest.TestCase):
    def setUp(self) -> None:
        self.reference = pd.DataFrame(
            {
                "tenure": [1, 2, 3, 4],
                "contract": ["monthly", "annual", "monthly", "annual"],
                "churn": [0, 0, 1, 0],
            }
        )
        self.current = pd.DataFrame(
            {
                "tenure": [40, 42, 44, 46],
                "contract": ["monthly", "monthly", "monthly", "monthly"],
                "churn": [1, 1, 1, 0],
            }
        )

    def test_detects_feature_and_label_shift_and_recommends_retraining(self) -> None:
        summary = evaluate_drift(
            self.reference, self.current, target_column="churn", threshold=0.25
        )
        self.assertGreater(summary.feature_shift_score, 0.25)
        self.assertGreater(summary.label_shift_score, 0.25)
        self.assertTrue(summary.retraining_recommended)
        self.assertEqual(summary.shifted_feature_count, 2)
        self.assertEqual(len(summary.feature_shift_scores), 2)
        self.assertTrue(all(0.0 <= score <= 1.0 for score in summary.feature_shift_scores))

    def test_recommendation_builds_an_unapproved_plan_only(self) -> None:
        summary = evaluate_drift(self.reference, self.current, target_column="churn")
        plan = proposal_from_drift(
            summary, dataset_path="data/churn.csv", target_column="churn"
        )
        self.assertIsNotNone(plan)
        self.assertFalse(ApprovalGate().check(plan, None).allowed)
        self.assertEqual(plan.inputs["drift_summary"]["retraining_recommended"], True)

    def test_approval_is_invalidated_when_threshold_or_input_changes(self) -> None:
        gate = ApprovalGate()
        summary = evaluate_drift(self.reference, self.current, target_column="churn", threshold=0.25)
        approved_plan = proposal_from_drift(
            summary, dataset_path="data/churn.csv", target_column="churn"
        )
        approval = PlanApproval(
            plan_hash=plan_hash(approved_plan, max_external_cost=0.0, max_llm_tokens=0),
            plan_version=approved_plan.version,
            permissions=approved_plan.permissions,
            max_external_cost=0.0,
            max_llm_tokens=0,
        )
        self.assertTrue(gate.check(approved_plan, approval).allowed)

        changed_threshold = evaluate_drift(
            self.reference, self.current, target_column="churn", threshold=0.5
        )
        threshold_plan = proposal_from_drift(
            changed_threshold, dataset_path="data/churn.csv", target_column="churn"
        )
        self.assertIsNotNone(threshold_plan)
        self.assertFalse(gate.check(threshold_plan, approval).allowed)

        changed_input_plan = proposal_from_drift(
            summary, dataset_path="data/other.csv", target_column="churn"
        )
        self.assertFalse(gate.check(changed_input_plan, approval).allowed)

    def test_no_drift_does_not_create_a_retraining_proposal(self) -> None:
        summary = evaluate_drift(self.reference, self.reference.copy(), target_column="churn")
        self.assertFalse(summary.retraining_recommended)
        self.assertIsNone(
            proposal_from_drift(summary, dataset_path="data/churn.csv", target_column="churn")
        )

    def test_drift_summary_and_inspection_payload_exclude_rows_and_secrets(self) -> None:
        summary = evaluate_drift(self.reference, self.current, target_column="churn")
        proposal = proposal_from_drift(
            summary, dataset_path="data/churn.csv", target_column="churn"
        )
        serialized_summary = json.dumps(summary.as_safe_dict())
        serialized_plan = json.dumps(proposal.inputs)
        for forbidden in ("monthly", "annual", "PRIVATE_ROW", "api_key", "secret", "password"):
            self.assertNotIn(forbidden, serialized_summary)
            self.assertNotIn(forbidden, serialized_plan)

        with tempfile.TemporaryDirectory() as temp_dir:
            run_dir = Path(temp_dir) / "demo-drift-run"
            run_dir.mkdir()
            (run_dir / "metrics.json").write_text(
                json.dumps(
                    {
                        "run_id": "demo-drift-run",
                        "status": "completed",
                        "status_timeline": [],
                        "plan_preview": {
                            "steps": list(proposal.steps),
                            "permissions": list(proposal.permissions),
                        },
                        "metrics": {
                            "baseline_accuracy": 0.8,
                            "customer_note": "PRIVATE_ROW_SENTINEL",
                            "api_key": "PRIVATE_SECRET_SENTINEL",
                        },
                        "drift_summary": summary.as_safe_dict()
                        | {"customer_value": "PRIVATE_ROW_SENTINEL"},
                        "raw_rows": [{"customer": "PRIVATE_ROW_SENTINEL"}],
                        "model_files": {"model": "PRIVATE_MODEL_SENTINEL.joblib"},
                    }
                ),
                encoding="utf-8",
            )
            app = create_app(temp_dir)
            response = next(route.endpoint() for route in app.routes if route.path == "/api/runs")
            encoded = json.dumps(response)
            for forbidden in (
                "PRIVATE_ROW_SENTINEL",
                "PRIVATE_SECRET_SENTINEL",
                "PRIVATE_MODEL_SENTINEL",
                "raw_rows",
                "model_files",
                "customer_note",
                "api_key",
            ):
                self.assertNotIn(forbidden, encoded)
            self.assertIn("feature_shift_score", encoded)
            self.assertIn("label_shift_score", encoded)


if __name__ == "__main__":
    unittest.main()
