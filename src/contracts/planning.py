"""Canonical plan serialization and deterministic identity helpers."""

import hashlib
import json
from dataclasses import asdict

from .types import PlanSpec


def plan_hash(plan: PlanSpec) -> str:
    """Return a stable SHA-256 hash covering all plan inputs and permissions.

    The plan must contain JSON-serializable values. Mapping keys are sorted and
    compact separators make the digest independent of whitespace and insertion
    order. Dataset/target inputs, permissions, and cost estimates are included.
    """

    canonical = json.dumps(
        asdict(plan), sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
