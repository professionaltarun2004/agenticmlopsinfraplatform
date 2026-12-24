"""Tests for deterministic plan approval and safe summaries."""

import sys
from pathlib import Path
import unittest

# Direct script execution puts tests/ on sys.path, not the repository root.
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.contracts.planning import plan_hash
from src.contracts.types import PlanApproval, PlanSpec
from src.core.gates import ApprovalGate, ApprovalRequiredError, summarize_plan


def make_plan(
    *,
    inputs: dict[str, object] | None = None,
    permissions: tuple[str, ...] = ("read", "train"),
    estimated_cost: float | None = 0.0,
) -> PlanSpec:
    """Build a compact deterministic plan for gate tests."""

    return PlanSpec(
        plan_id="churn-local",
        version="v1",
        steps=("connect", "validate", "train", "log"),
        inputs=inputs or {"dataset": "dummy.csv", "target": "churn"},
        permissions=permissions,
        estimated_cost=estimated_cost,
        estimated_llm_tokens=0,
        currency="USD",
    )


def approval_for(plan: PlanSpec) -> PlanApproval:
    """Create an approval bound to the supplied plan's current exact hash."""

    return PlanApproval(
        plan_hash=plan_hash(plan),
        plan_version=plan.version,
        permissions=plan.permissions,
        max_external_cost=plan.estimated_cost,
    )


class ApprovalGateTests(unittest.TestCase):
    def setUp(self) -> None:
        self.gate = ApprovalGate()
        self.plan = make_plan()

    def test_execution_is_blocked_without_explicit_approval(self) -> None:
        with self.assertRaises(ApprovalRequiredError):
            self.gate.require_approved(self.plan, None)
        self.assertFalse(self.gate.check(self.plan, None).allowed)

    def test_approval_is_invalidated_when_inputs_change(self) -> None:
        approval = approval_for(self.plan)
        changed = make_plan(inputs={"dataset": "other.csv", "target": "churn"})
        self.assertFalse(self.gate.check(changed, approval).allowed)

    def test_approval_is_invalidated_when_permissions_change(self) -> None:
        approval = approval_for(self.plan)
        changed = make_plan(permissions=("read", "train", "write"))
        self.assertFalse(self.gate.check(changed, approval).allowed)

    def test_approval_is_invalidated_when_cost_changes(self) -> None:
        approval = approval_for(self.plan)
        changed = make_plan(estimated_cost=0.25)
        self.assertFalse(self.gate.check(changed, approval).allowed)

    def test_summary_redacts_sensitive_keys_recursively(self) -> None:
        plan = make_plan(
            inputs={
                "dataset": "dummy.csv",
                "api_key": "must-not-appear",
                "nested": {"access-token": "also-secret"},
            }
        )
        summary = summarize_plan(plan)
        self.assertEqual(summary["inputs"]["api_key"], "[REDACTED]")
        self.assertEqual(summary["inputs"]["nested"]["access-token"], "[REDACTED]")
        self.assertNotIn("must-not-appear", repr(summary))
        self.assertNotIn("also-secret", repr(summary))

    def test_plan_hash_is_deterministic_for_mapping_order(self) -> None:
        first = make_plan(inputs={"dataset": "dummy.csv", "target": "churn"})
        second = make_plan(inputs={"target": "churn", "dataset": "dummy.csv"})
        self.assertEqual(plan_hash(first), plan_hash(second))


if __name__ == "__main__":
    unittest.main()
