"""Deterministic in-memory source adapter for dry-run verification only."""

from typing import Any, Mapping
from src.contracts.types import ArtifactRef, IngestionReceipt, RunContext


class MockSource:
    """Return deterministic fixture metadata and references without I/O."""

    def __init__(self, fixtures: Mapping[str, Mapping[str, Any]] | None = None) -> None:
        self._fixtures = dict(fixtures or {})

    @staticmethod
    def _require_dry_run(context: RunContext) -> None:
        if not context.is_dry_run:
            raise PermissionError("MockSource is restricted to dry-run verification")

    def inspect(self, source_ref: str, context: RunContext) -> Mapping[str, Any]:
        """Return a copy of fixture metadata for a dry-run inspection."""

        self._require_dry_run(context)
        return dict(self._fixtures.get(source_ref, {}))

    def read(self, source_ref: str, context: RunContext) -> ArtifactRef:
        """Return a deterministic mock artifact reference without reading data."""

        self._require_dry_run(context)
        return ArtifactRef(
            uri=f"mock://source/{source_ref}",
            version="fixture-v1",
            metadata={"source_ref": source_ref, "mock": True},
        )

    def ingest(
        self,
        source_ref: str,
        target_ref: str,
        idempotency_key: str,
        context: RunContext,
    ) -> IngestionReceipt:
        """Return a stable receipt without writing or contacting a source."""

        self._require_dry_run(context)
        artifact = ArtifactRef(
            uri=f"mock://ingest/{idempotency_key}",
            version="fixture-v1",
            metadata={
                "source_ref": source_ref,
                "target_ref": target_ref,
                "mock": True,
            },
        )
        return IngestionReceipt(
            artifact=artifact,
            idempotency_key=idempotency_key,
            deduplicated=True,
        )
