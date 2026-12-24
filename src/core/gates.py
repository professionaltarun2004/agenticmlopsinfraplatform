"""Pure dry-run planning, approval checks, and safe plan summaries."""

from dataclasses import asdict
from typing import Any, Mapping

from src.contracts.planning import plan_hash
from src.contracts.types import GateResult, PlanApproval, PlanSpec


class ApprovalRequiredError(PermissionError):
    """Raised when execution is attempted without a matching explicit approval."""


class DryRunPlanner:
    """Create immutable plans for inspection without executing their steps."""

    def create_plan(
        self,
        *,
        plan_id: str,
        version: str,
        steps: tuple[str, ...],
        inputs: Mapping[str, Any],
        permissions: tuple[str, ...],
        estimated_cost: float | None = None,
        estimated_llm_tokens: int | None = None,
        currency: str | None = None,
    ) -> PlanSpec:
        """Return a dry-run description; this method performs no plan steps."""

        return PlanSpec(
            plan_id=plan_id,
            version=version,
            steps=steps,
            inputs=dict(inputs),
            permissions=permissions,
            estimated_cost=estimated_cost,
            estimated_llm_tokens=estimated_llm_tokens,
            currency=currency,
        )


class ApprovalGate:
    """Require an explicit approval whose hash and declared scope match a plan."""

    def check(self, plan: PlanSpec, approval: PlanApproval | None) -> GateResult:
        """Return a blocked/allowed decision without executing the plan."""

        digest = plan_hash(plan)
        if approval is None:
            return GateResult(False, digest, "explicit approval is required")
        if approval.plan_hash != digest:
            return GateResult(False, digest, "approval plan hash does not match")
        if approval.plan_version != plan.version:
            return GateResult(False, digest, "approval plan version does not match")
        if tuple(sorted(approval.permissions)) != tuple(sorted(plan.permissions)):
            return GateResult(False, digest, "approval permissions do not match")
        if approval.max_external_cost is not None:
            if plan.estimated_cost is None or plan.estimated_cost > approval.max_external_cost:
                return GateResult(False, digest, "plan cost exceeds approved cap or is unknown")
        elif plan.estimated_cost not in (None, 0):
            return GateResult(False, digest, "cost-bearing plan has no approved cap")
        return GateResult(True, digest, "approval matches plan")

    def require_approved(self, plan: PlanSpec, approval: PlanApproval | None) -> str:
        """Return the approved hash or raise before a caller can execute work."""

        result = self.check(plan, approval)
        if not result.allowed:
            raise ApprovalRequiredError(result.reason)
        return result.plan_hash


_SENSITIVE_KEY_PARTS = (
    "token",
    "secret",
    "password",
    "passwd",
    "api_key",
    "apikey",
    "access_key",
    "private_key",
    "credential",
    "authorization",
)


def redact_sensitive(value: Any) -> Any:
    """Return a recursively copied value with sensitive mapping values redacted."""

    if isinstance(value, Mapping):
        redacted: dict[str, Any] = {}
        for key, nested in value.items():
            normalized = str(key).lower().replace("-", "_")
            if any(part in normalized for part in _SENSITIVE_KEY_PARTS):
                redacted[str(key)] = "[REDACTED]"
            else:
                redacted[str(key)] = redact_sensitive(nested)
        return redacted
    if isinstance(value, (list, tuple)):
        return [redact_sensitive(item) for item in value]
    return value


def summarize_plan(plan: PlanSpec) -> dict[str, Any]:
    """Return a safe plan summary with nested sensitive keys redacted."""

    summary = asdict(plan)
    summary["plan_hash"] = plan_hash(plan)
    return redact_sensitive(summary)
