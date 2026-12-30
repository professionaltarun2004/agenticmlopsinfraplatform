"""Typed, provider-neutral value models for the MLOps platform."""

from dataclasses import dataclass
from typing import Any, Mapping, Protocol, Sequence


@dataclass(frozen=True)
class ArtifactRef:
    """Stable reference to an artifact, including its provenance metadata."""

    uri: str
    version: str | None
    metadata: Mapping[str, Any]


@dataclass(frozen=True)
class CostLimits:
    """Configured hard ceilings for LLM tokens and external spend."""

    max_llm_tokens: int | None
    max_external_cost: float | None
    currency: str | None


@dataclass(frozen=True)
class PlanSpec:
    """Immutable description of intended work used for dry-run and approval."""

    plan_id: str
    version: str
    steps: tuple[str, ...]
    inputs: Mapping[str, Any]
    permissions: tuple[str, ...]
    estimated_cost: float | None = None
    estimated_llm_tokens: int | None = None
    currency: str | None = None


@dataclass(frozen=True)
class PlanApproval:
    """Approval bound to one exact plan hash, version, and permission set."""

    plan_hash: str
    plan_version: str
    permissions: tuple[str, ...]
    max_external_cost: float | None
    max_llm_tokens: int | None = None


@dataclass(frozen=True)
class RunContext:
    """Plan identity, approval, and capability boundaries for a run."""

    run_id: str
    plan_id: str
    plan_hash: str
    plan_version: str
    is_dry_run: bool
    allowed_capabilities: Sequence[str]
    cost_limits: CostLimits
    approval: PlanApproval | None


@dataclass(frozen=True)
class IngestionReceipt:
    """Result reference and deduplication status for an ingestion request."""

    artifact: ArtifactRef
    idempotency_key: str
    deduplicated: bool


@dataclass(frozen=True)
class GateResult:
    """Approval decision and a concise reason suitable for operator display."""

    allowed: bool
    plan_hash: str
    reason: str


@dataclass(frozen=True)
class ValidationReport:
    """Basic dataset quality results produced before model training."""

    row_count: int
    column_count: int
    missing_values: Mapping[str, int]
    duplicate_rows: int
    target_column: str
    target_present: bool
    target_missing: int
    target_classes: tuple[Any, ...]
    errors: tuple[str, ...]

    @property
    def valid(self) -> bool:
        """Whether the target is usable for supervised training."""

        return not self.errors


@dataclass(frozen=True)
class TrainingResult:
    """Comparable candidate metrics and fitted models from one local run."""

    metrics: Mapping[str, float]
    models: Mapping[str, Any]
    selected_model: str


@dataclass(frozen=True)
class ConnectorManifest:
    """Declared safety properties required before connector admission."""

    name: str
    supports_dry_run: bool
    read_only: bool
    mutates_input_frames: bool
    mock_only: bool
    compliant: bool


class DataSource(Protocol):
    """Read approved source metadata and data through a provider-neutral seam."""

    manifest: ConnectorManifest

    def connect(self, source_ref: str, context: RunContext) -> Any:
        """Load a dataset from the approved source boundary."""
        ...

    def validate(
        self, dataset: Any, target_column: str, context: RunContext
    ) -> ValidationReport:
        """Report missing values, duplicates, and target usability."""
        ...


class IngestionSource(Protocol):
    """Optional provider-neutral boundary for idempotent source ingestion."""

    def inspect(self, source_ref: str, context: RunContext) -> Mapping[str, Any]:
        """Return permitted metadata for a source without changing it."""
        ...

    def read(self, source_ref: str, context: RunContext) -> ArtifactRef:
        """Return a reference to data read within the declared run boundary."""
        ...

    def ingest(
        self,
        source_ref: str,
        target_ref: str,
        idempotency_key: str,
        context: RunContext,
    ) -> IngestionReceipt:
        """Ingest within the approved scope and identify duplicate requests."""
        ...


class Trainer(Protocol):
    """Describe the training boundary without prescribing a training runtime."""

    def train(
        self,
        dataset: Any,
        target_column: str,
        parameters: Mapping[str, Any],
        context: RunContext,
    ) -> TrainingResult:
        """Compare local model candidates under the approved run context."""
        ...


class Tracker(Protocol):
    """Record experiment metadata behind a replaceable tracking provider."""

    def record(
        self,
        context: RunContext,
        result: TrainingResult,
        validation: ValidationReport,
        plan_preview: Mapping[str, Any],
    ) -> ArtifactRef:
        """Persist safe run status, metrics, plan preview, and model artifacts."""
        ...


class Registry(Protocol):
    """Expose model registration and lookup without binding a registry provider."""

    def register(self, model: ArtifactRef, name: str, context: RunContext) -> str:
        """Register a model only within capabilities granted by the run context."""
        ...

    def resolve(self, name: str, version: str | None, context: RunContext) -> ArtifactRef:
        """Resolve a model reference without granting deployment permission."""
        ...
