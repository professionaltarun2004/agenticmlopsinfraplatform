"""Safety and approval tests for the provider-neutral local plan proposer."""

import tempfile
import unittest
from pathlib import Path

from src.contracts.planning import plan_hash
from src.contracts.proposals import PlanRequest
from src.contracts.types import PlanApproval
from src.core.gates import ApprovalGate
from src.core.nl_planner import LocalChurnPlanProposer, PlanProposalError


class NaturalLanguagePlanProposerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.proposer = LocalChurnPlanProposer()

    def test_proposes_local_churn_plan_without_executing(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            dataset_path = Path(temp_dir) / "not-created.csv"
            request = PlanRequest(
                text="Please create a churn prediction plan for my local dataset",
                dataset_path=str(dataset_path),
                target_column="churn",
            )
            plan = self.proposer.propose(request)

            self.assertEqual(plan.steps, ("connect", "validate", "train", "log"))
            self.assertEqual(plan.inputs["dataset_path"], str(dataset_path))
            self.assertEqual(
                plan.permissions,
                ("local_read", "local_train", "local_artifact_write"),
            )
            self.assertNotIn("text", plan.inputs)
            self.assertFalse(dataset_path.exists())

    def test_unsupported_intent_is_rejected(self) -> None:
        with self.assertRaises(PlanProposalError):
            self.proposer.propose(
                PlanRequest("summarize monthly revenue", "local.csv", "churn")
            )

    def test_external_or_mutating_intent_is_rejected(self) -> None:
        for text in (
            "predict churn and upload the data",
            "deploy a churn prediction model",
            "predict churn and write to database",
        ):
            with self.subTest(text=text), self.assertRaises(PlanProposalError):
                self.proposer.propose(PlanRequest(text, "local.csv", "churn"))

    def test_negated_intent_is_rejected(self) -> None:
        with self.assertRaises(PlanProposalError):
            self.proposer.propose(
                PlanRequest("do not predict churn", "local.csv", "churn")
            )

    def test_provider_or_remote_dataset_uri_is_rejected(self) -> None:
        with self.assertRaises(PlanProposalError):
            self.proposer.propose(
                PlanRequest("predict churn", "https://example.invalid/data.csv", "churn")
            )

    def test_proposal_stops_at_approval_gate(self) -> None:
        plan = self.proposer.propose(
            PlanRequest("train a churn model", "local.csv", "churn")
        )
        gate = ApprovalGate()

        self.assertFalse(gate.check(plan, None).allowed)
        approval = PlanApproval(
            plan_hash=plan_hash(plan, max_external_cost=0.0, max_llm_tokens=0),
            plan_version=plan.version,
            permissions=plan.permissions,
            max_external_cost=0.0,
            max_llm_tokens=0,
        )
        self.assertTrue(gate.check(plan, approval).allowed)


if __name__ == "__main__":
    unittest.main()
