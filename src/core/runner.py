"""Approval-gated runner for one local churn prediction workflow."""

from dataclasses import dataclass
from typing import Any
from uuid import uuid4

from src.contracts.types import (
    ArtifactRef,
    ConnectorManifest,
    CostLimits,
    DataSource,
    PlanApproval,
    PlanSpec,
    RunContext,
    Tracker,
    Trainer,
    ValidationReport,
    TrainingResult,
)
from src.core.gates import ApprovalGate
from src.core.quarantine import ConnectorQuarantine, QuarantineViolation


REQUIRED_PERMISSIONS = frozenset(
    {"local_read", "local_train", "local_artifact_write"}
)


@dataclass(frozen=True)
class LocalRunResult:
    """Inspectable results from one approved local workflow execution."""

    run_id: str
    plan_hash: str
    validation: ValidationReport
    training: TrainingResult
    tracked_artifacts: ArtifactRef


class LocalChurnRunner:
    """Run connect, validate, train, and log after exact-plan approval."""

    def __init__(
        self,
        data_source: DataSource,
        trainer: Trainer,
        tracker: Tracker,
        approval_gate: ApprovalGate | None = None,
        quarantine: ConnectorQuarantine | None = None,
    ) -> None:
        self.data_source = data_source
        self.trainer = trainer
        self.tracker = tracker
        self.approval_gate = approval_gate or ApprovalGate()
        self.quarantine = quarantine or ConnectorQuarantine()

    def run(self, plan: PlanSpec, approval: PlanApproval | None) -> LocalRunResult:
        """Execute locally only after the gate accepts the exact plan approval."""

        approved_hash = self.approval_gate.require_approved(plan, approval)
        missing_permissions = REQUIRED_PERMISSIONS.difference(plan.permissions)
        if missing_permissions:
            missing = ", ".join(sorted(missing_permissions))
            raise PermissionError(f"plan approval lacks required permissions: {missing}")

        manifest = getattr(self.data_source, "manifest", None)
        if not isinstance(manifest, ConnectorManifest):
            raise QuarantineViolation("data source is missing a connector manifest")
        self.quarantine.admit_manifest(manifest)

        source_ref = plan.inputs.get("dataset_path")
        target_column = plan.inputs.get("target_column")
        if not isinstance(source_ref, str) or not isinstance(target_column, str):
            raise ValueError("plan inputs require dataset_path and target_column strings")
        parameters: dict[str, Any] = plan.inputs.get("trainer_parameters", {})
        if not isinstance(parameters, dict):
            raise ValueError("trainer_parameters must be a mapping")

        run_id = uuid4().hex
        context = RunContext(
            run_id=run_id,
            plan_id=plan.plan_id,
            plan_hash=approved_hash,
            plan_version=plan.version,
            is_dry_run=False,
            allowed_capabilities=plan.permissions,
            cost_limits=CostLimits(
                max_llm_tokens=approval.max_llm_tokens if approval else None,
                max_external_cost=approval.max_external_cost if approval else None,
                currency=plan.currency,
            ),
            approval=approval,
        )

        dataset = self.data_source.connect(source_ref, context)
        validation = self.quarantine.validate(
            self.data_source, dataset, target_column, context
        )
        if not validation.valid:
            raise ValueError("dataset validation failed: " + "; ".join(validation.errors))
        training = self.trainer.train(dataset, target_column, parameters, context)
        plan_preview = {
            "plan_hash": approved_hash,
            "plan_version": plan.version,
            "steps": plan.steps,
            "permissions": plan.permissions,
            "input_fields_count": len(plan.inputs),
            "estimated_cost": plan.estimated_cost,
            "estimated_llm_tokens": plan.estimated_llm_tokens,
            "currency": plan.currency,
        }
        tracked_artifacts = self.tracker.record(
            context, training, validation, plan_preview
        )
        return LocalRunResult(
            run_id=run_id,
            plan_hash=approved_hash,
            validation=validation,
            training=training,
            tracked_artifacts=tracked_artifacts,
        )
