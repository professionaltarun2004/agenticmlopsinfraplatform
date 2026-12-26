"""Provider-neutral interfaces for proposing plans from operator language."""

from dataclasses import dataclass
from typing import Protocol

from .types import PlanSpec


@dataclass(frozen=True)
class PlanRequest:
    """Natural-language intent plus explicit local data and target context."""

    text: str
    dataset_path: str
    target_column: str


class PlanProposer(Protocol):
    """Provider-neutral seam for converting an intent into an unapproved plan."""

    def propose(self, request: PlanRequest) -> PlanSpec:
        """Return a plan proposal only; implementations must not execute it."""
        ...
