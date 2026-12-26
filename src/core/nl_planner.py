"""Provider-neutral local churn plan proposer with no execution capability."""

import re
from pathlib import Path

from src.contracts.proposals import PlanRequest
from src.contracts.types import PlanSpec


class PlanProposalError(ValueError):
    """Raised when an intent falls outside the supported safe local slice."""


_UNSAFE_ACTION = re.compile(
    r"\b(?:upload|deploy|publish|install|delete|drop|update|insert|mutate|"
    r"spend|cloud|external|send\s+(?:data|results)|write\s+to\s+(?:a\s+)?database)\b",
    re.IGNORECASE,
)
_LOCAL_SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*://")
_NEGATED_INTENT = re.compile(r"\b(?:do\s+not|don't|dont|never|avoid)\b", re.IGNORECASE)
_CHURN_INTENT = re.compile(
    r"\bchurn\b.*\b(?:predict(?:ion)?|classify|classification|model|train)\b|"
    r"\b(?:predict(?:ion)?|classify|classification|model|train)\b.*\bchurn\b",
    re.IGNORECASE,
)


class LocalChurnPlanProposer:
    """Propose the one supported local churn workflow from plain language.

    This deterministic implementation provides a local provider-neutral starter.
    It only builds a ``PlanSpec`` and never calls data sources, trainers, trackers,
    registries, model services, or external providers.
    """

    def propose(self, request: PlanRequest) -> PlanSpec:
        """Translate an accepted churn intent into an unapproved local plan."""

        text = " ".join(request.text.split())
        if not text:
            raise PlanProposalError("request text is required")
        if _NEGATED_INTENT.search(text):
            raise PlanProposalError("negated or ambiguous intent is not proposed")
        if _UNSAFE_ACTION.search(text):
            raise PlanProposalError("request asks for an action outside the local proposal scope")
        if not _CHURN_INTENT.search(text):
            raise PlanProposalError("only local churn-prediction intent is supported")
        if not request.dataset_path.strip() or not request.target_column.strip():
            raise PlanProposalError("a local dataset path and target column are required")
        if _LOCAL_SCHEME.match(request.dataset_path.strip()):
            raise PlanProposalError("dataset path must be local")

        local_path = str(Path(request.dataset_path).expanduser())
        return PlanSpec(
            plan_id="local-churn-proposal",
            version="v1",
            steps=("connect", "validate", "train", "log"),
            inputs={
                "dataset_path": local_path,
                "target_column": request.target_column.strip(),
                "trainer_parameters": {"random_state": 42},
            },
            permissions=("local_read", "local_train", "local_artifact_write"),
            estimated_cost=0.0,
            estimated_llm_tokens=0,
            currency=None,
        )
