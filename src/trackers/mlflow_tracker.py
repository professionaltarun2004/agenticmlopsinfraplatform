"""Opt-in MLflow export with local JSON artifacts as the durable fallback."""

from __future__ import annotations

import math
import re
from pathlib import Path
from typing import Any, Mapping, Protocol
from urllib.parse import urlsplit

from src.contracts.types import ArtifactRef, RunContext, TrainingResult, ValidationReport
from src.core.gates import ApprovalRequiredError
from src.core.quarantine import ConnectorQuarantine, QuarantineViolation
from src.trackers.local_tracker import LocalTracker

_SAFE_METRICS = {
    "baseline_accuracy",
    "baseline_f1_weighted",
    "challenger_accuracy",
    "challenger_f1_weighted",
    "test_rows",
}
_SAFE_PLAN_FIELDS = {
    "plan_hash",
    "plan_version",
    "permissions",
    "input_fields_count",
    "estimated_cost",
    "estimated_llm_tokens",
    "currency",
}
_SAFE_COUNTS = {
    "row_count",
    "column_count",
    "missing_value_cells",
    "columns_with_missing_values",
    "duplicate_rows",
    "target_missing",
    "target_class_count",
}


class MlflowClient(Protocol):
    """Small injectable boundary used to keep tests offline."""

    def log_run(
        self,
        *,
        tracking_uri: str,
        run_name: str,
        parameters: Mapping[str, str],
        metrics: Mapping[str, float],
    ) -> None:
        """Log only sanitized parameters and numeric metrics."""
        ...


class _InstalledMlflowClient:
    """Lazy adapter for the optional `mlflow` Python package."""

    def log_run(
        self,
        *,
        tracking_uri: str,
        run_name: str,
        parameters: Mapping[str, str],
        metrics: Mapping[str, float],
    ) -> None:
        try:
            import mlflow
        except ImportError:
            raise RuntimeError("optional MLflow package is unavailable") from None
        mlflow.set_tracking_uri(tracking_uri)
        with mlflow.start_run(run_name=run_name):
            if parameters:
                mlflow.log_params(dict(parameters))
            if metrics:
                mlflow.log_metrics(dict(metrics))


def _validated_uri(value: str | Path) -> str:
    """Allow local paths and HTTP(S) endpoints without embedded credentials."""

    if isinstance(value, Path):
        normalized = value.expanduser().resolve().as_uri()
    elif isinstance(value, str) and value.strip():
        normalized = value.strip()
        # Treat Windows drive paths and ordinary paths as local MLflow stores.
        if re.match(r"^[A-Za-z]:[\\/]", normalized) or "://" not in normalized:
            normalized = Path(normalized).expanduser().resolve().as_uri()
    else:
        raise ValueError("MLflow tracking URI is required")

    try:
        parsed = urlsplit(normalized)
        _ = parsed.port
    except ValueError:
        raise ValueError("MLflow tracking URI is invalid") from None
    if parsed.scheme not in {"file", "sqlite", "http", "https"}:
        raise ValueError("MLflow tracking URI must use a local SQLite store or HTTP(S)")
    if parsed.username is not None or parsed.password is not None or parsed.query or parsed.fragment:
        raise ValueError("MLflow tracking URI cannot contain credentials or query data")
    if parsed.scheme == "file" and parsed.netloc not in {"", "localhost"}:
        raise ValueError("MLflow file URI must refer to a local path")
    if parsed.scheme == "sqlite" and parsed.netloc:
        raise ValueError("MLflow SQLite URI must refer to a local database")
    return normalized


class MlflowTracker:
    """Export safe run metadata to opt-in MLflow and always retain local artifacts.

    The runner's `ApprovalGate` validates the full plan hash before invoking
    `record`. This adapter additionally binds its export to the approved
    context and rechecks the sanitized payload with connector quarantine.
    Remote failures fall back to the already persisted local JSON run.
    """

    def __init__(
        self,
        tracking_uri: str | Path,
        *,
        local_tracker: LocalTracker | None = None,
        client: MlflowClient | None = None,
        quarantine: ConnectorQuarantine | None = None,
    ) -> None:
        self.tracking_uri = _validated_uri(tracking_uri)
        self.local_tracker = local_tracker or LocalTracker()
        self.client = client or _InstalledMlflowClient()
        self.quarantine = quarantine or ConnectorQuarantine()
        try:
            self.quarantine.sanitize_summary({"tracking_uri": self.tracking_uri})
        except QuarantineViolation:
            raise ValueError("MLflow tracking configuration failed quarantine") from None

    def _approved_export(
        self,
        context: RunContext,
        plan_preview: Mapping[str, Any],
        result: TrainingResult,
        validation: ValidationReport,
    ) -> tuple[dict[str, str], dict[str, float]]:
        approval = context.approval
        if (
            approval is None
            or approval.plan_hash != context.plan_hash
            or approval.plan_version != context.plan_version
            or tuple(sorted(approval.permissions)) != tuple(sorted(context.allowed_capabilities))
            or approval.max_external_cost != context.cost_limits.max_external_cost
            or approval.max_llm_tokens != context.cost_limits.max_llm_tokens
            or plan_preview.get("plan_hash") != context.plan_hash
            or plan_preview.get("plan_version") != context.plan_version
        ):
            raise ApprovalRequiredError("MLflow export requires the matching approved run context")

        metrics = {
            key: float(value)
            for key, value in result.metrics.items()
            if key in _SAFE_METRICS
            and isinstance(value, (int, float))
            and not isinstance(value, bool)
            and math.isfinite(float(value))
        }
        preview = {key: plan_preview[key] for key in _SAFE_PLAN_FIELDS if key in plan_preview}
        counts = {
            "row_count": validation.row_count,
            "column_count": validation.column_count,
            "missing_value_cells": sum(validation.missing_values.values()),
            "columns_with_missing_values": len(validation.missing_values),
            "duplicate_rows": validation.duplicate_rows,
            "target_missing": validation.target_missing,
            "target_class_count": len(validation.target_classes),
        }
        safe = self.quarantine.sanitize_summary(
            {
                "run_id": context.run_id,
                "plan_id": context.plan_id,
                "plan_hash": context.plan_hash,
                "plan_version": context.plan_version,
                "metrics": metrics,
                "validation_counts": counts,
                "plan_preview": preview,
            }
        )
        parameters = {
            key: str(safe[key])
            for key in ("run_id", "plan_id", "plan_hash", "plan_version")
        }
        parameters.update({f"validation_{key}": str(value) for key, value in safe["validation_counts"].items()})
        for key, value in safe["plan_preview"].items():
            if isinstance(value, (str, int, float)) and not isinstance(value, bool):
                parameters[f"plan_{key}"] = str(value)
        return parameters, safe["metrics"]

    def record(
        self,
        context: RunContext,
        result: TrainingResult,
        validation: ValidationReport,
        plan_preview: Mapping[str, object],
    ) -> ArtifactRef:
        """Require the exact approved context, save locally, then export aggregates."""

        parameters, metrics = self._approved_export(context, plan_preview, result, validation)
        local_ref = self.local_tracker.record(context, result, validation, plan_preview)
        try:
            self.client.log_run(
                tracking_uri=self.tracking_uri,
                run_name=context.run_id,
                parameters=parameters,
                metrics=metrics,
            )
            provider_status = "mlflow_logged"
        except Exception:
            # Keep the exception, URI, and any client-provided response out of logs.
            provider_status = "local_fallback"
        metadata = {**dict(local_ref.metadata), "tracker_provider": provider_status}
        return ArtifactRef(uri=local_ref.uri, version=local_ref.version, metadata=metadata)
