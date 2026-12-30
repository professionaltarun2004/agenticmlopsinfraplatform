"""Canonical plan serialization and deterministic identity helpers."""

import hashlib
import json
import math
from dataclasses import asdict

from .types import PlanSpec


def plan_hash(
    plan: PlanSpec,
    *,
    max_external_cost: float | None = None,
    max_llm_tokens: int | None = None,
) -> str:
    """Return a stable SHA-256 hash covering all plan inputs and permissions.

    The plan must contain JSON-serializable values. Mapping keys are sorted and
    compact separators make the digest independent of whitespace and insertion
    order. Dataset/target inputs, permissions, cost/token estimates, and the
    approval's numeric caps are included.
    """

    if plan.estimated_cost is not None and (
        isinstance(plan.estimated_cost, bool)
        or not isinstance(plan.estimated_cost, (int, float))
        or not math.isfinite(float(plan.estimated_cost))
        or plan.estimated_cost < 0
    ):
        raise ValueError("estimated external cost must be a finite non-negative number")
    if plan.estimated_llm_tokens is not None and (
        isinstance(plan.estimated_llm_tokens, bool)
        or not isinstance(plan.estimated_llm_tokens, int)
        or plan.estimated_llm_tokens < 0
    ):
        raise ValueError("estimated LLM tokens must be a non-negative integer")
    if max_external_cost is not None and (
        isinstance(max_external_cost, bool)
        or not isinstance(max_external_cost, (int, float))
        or not math.isfinite(float(max_external_cost))
        or max_external_cost < 0
    ):
        raise ValueError("approved external cost cap must be finite and non-negative")
    if max_llm_tokens is not None and (
        isinstance(max_llm_tokens, bool)
        or not isinstance(max_llm_tokens, int)
        or max_llm_tokens < 0
    ):
        raise ValueError("approved LLM token cap must be a non-negative integer")

    canonical = json.dumps(
        {
            "plan": asdict(plan),
            "approval_caps": {
                "max_external_cost": max_external_cost,
                "max_llm_tokens": max_llm_tokens,
            },
        },
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
