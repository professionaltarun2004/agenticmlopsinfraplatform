"""Pure dry-run planning, approval checks, and safe plan summaries."""

from dataclasses import asdict
import math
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
    """Require exact approval within finite token and spend ceilings."""

    def __init__(
        self,
        *,
        max_llm_tokens: int = 100_000,
        max_external_cost: float = 100.0,
    ) -> None:
        """Set non-negative hard limits plans and approval caps cannot exceed."""

        if isinstance(max_llm_tokens, bool) or not isinstance(max_llm_tokens, int) or max_llm_tokens < 0:
            raise ValueError("max_llm_tokens must be a non-negative integer")
        if (
            isinstance(max_external_cost, bool)
            or not isinstance(max_external_cost, (int, float))
            or not math.isfinite(float(max_external_cost))
            or max_external_cost < 0
        ):
            raise ValueError("max_external_cost must be a finite non-negative number")
        self.max_llm_tokens = max_llm_tokens
        self.max_external_cost = float(max_external_cost)

    def check(self, plan: PlanSpec, approval: PlanApproval | None) -> GateResult:
        """Return a blocked/allowed decision without executing the plan."""

        try:
            digest = plan_hash(
                plan,
                max_external_cost=(approval.max_external_cost if approval else None),
                max_llm_tokens=(approval.max_llm_tokens if approval else None),
            )
        except (TypeError, ValueError):
            return GateResult(False, "", "plan has invalid numeric estimates or inputs")
        if approval is None:
            return GateResult(False, digest, "explicit approval is required")
        if approval.plan_hash != digest:
            return GateResult(False, digest, "approval plan hash does not match")
        if approval.plan_version != plan.version:
            return GateResult(False, digest, "approval plan version does not match")
        if tuple(sorted(approval.permissions)) != tuple(sorted(plan.permissions)):
            return GateResult(False, digest, "approval permissions do not match")
        if plan.estimated_cost is None or plan.estimated_llm_tokens is None:
            return GateResult(False, digest, "numeric cost and token estimates are required")
        if plan.estimated_cost > self.max_external_cost:
            return GateResult(False, digest, "plan cost exceeds configured hard cap")
        if plan.estimated_cost > 0 and not plan.currency:
            return GateResult(False, digest, "cost-bearing plan requires a declared currency")
        if plan.estimated_llm_tokens > self.max_llm_tokens:
            return GateResult(False, digest, "plan token estimate exceeds configured hard cap")

        if approval.max_external_cost is not None:
            if (
                isinstance(approval.max_external_cost, bool)
                or not isinstance(approval.max_external_cost, (int, float))
                or not math.isfinite(float(approval.max_external_cost))
                or approval.max_external_cost < 0
            ):
                return GateResult(False, digest, "approved cost cap is invalid")
            if approval.max_external_cost > self.max_external_cost:
                return GateResult(False, digest, "approved cost cap exceeds configured hard cap")
            if plan.estimated_cost > approval.max_external_cost:
                return GateResult(False, digest, "plan cost exceeds approved cap")
        elif plan.estimated_cost > 0:
            return GateResult(False, digest, "cost-bearing plan has no approved cap")

        if approval.max_llm_tokens is not None:
            if (
                isinstance(approval.max_llm_tokens, bool)
                or not isinstance(approval.max_llm_tokens, int)
                or approval.max_llm_tokens < 0
            ):
                return GateResult(False, digest, "approved token cap is invalid")
            if approval.max_llm_tokens > self.max_llm_tokens:
                return GateResult(False, digest, "approved token cap exceeds configured hard cap")
            if plan.estimated_llm_tokens > approval.max_llm_tokens:
                return GateResult(False, digest, "plan token estimate exceeds approved cap")
        elif plan.estimated_llm_tokens > 0:
            return GateResult(False, digest, "token-bearing plan has no approved cap")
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
