"""Persist local run metrics and fitted model artifacts without source data."""

import json
from pathlib import Path
from typing import Mapping

import joblib

from src.contracts.types import ArtifactRef, RunContext, TrainingResult, ValidationReport
from src.core.gates import redact_sensitive
from src.core.paths import DEFAULT_RUNS_DIR


class LocalTracker:
    """Write metrics and model artifacts to a local ``runs/`` directory."""

    def __init__(self, runs_dir: str | Path | None = None) -> None:
        self.runs_dir = (
            Path(runs_dir).expanduser().resolve()
            if runs_dir is not None
            else DEFAULT_RUNS_DIR
        )

    def record(
        self,
        context: RunContext,
        result: TrainingResult,
        validation: ValidationReport,
        plan_preview: Mapping[str, object],
    ) -> ArtifactRef:
        """Save fitted candidates and a safe, inspectable run summary locally."""

        run_dir = self.runs_dir / context.run_id
        run_dir.mkdir(parents=True, exist_ok=False)
        model_files: dict[str, str] = {}
        for name, model in sorted(result.models.items()):
            filename = f"{name}.joblib"
            joblib.dump(model, run_dir / filename)
            model_files[name] = filename

        metrics = redact_sensitive(dict(result.metrics))
        summary = {
            "run_id": context.run_id,
            "plan_id": context.plan_id,
            "plan_hash": context.plan_hash,
            "plan_version": context.plan_version,
            "selected_model": result.selected_model,
            "metrics": metrics,
            "model_files": model_files,
            "status": "completed",
            "status_timeline": [
                {"stage": stage, "status": "completed"}
                for stage in ("connect", "validate", "train", "log")
            ],
            "validation": {
                "valid": validation.valid,
                "row_count": validation.row_count,
                "column_count": validation.column_count,
                "missing_value_cells": sum(validation.missing_values.values()),
                "columns_with_missing_values": len(validation.missing_values),
                "duplicate_rows": validation.duplicate_rows,
                "target_present": validation.target_present,
                "target_missing": validation.target_missing,
                "target_class_count": len(validation.target_classes),
            },
            "plan_preview": redact_sensitive(dict(plan_preview)),
            "quarantine_status": "passed",
            "redaction_status": "sensitive keys redacted",
        }
        metrics_path = run_dir / "metrics.json"
        metrics_path.write_text(
            json.dumps(summary, sort_keys=True, indent=2, allow_nan=False),
            encoding="utf-8",
        )
        return ArtifactRef(
            uri=str(run_dir),
            version=context.plan_version,
            metadata={"run_id": context.run_id, "files": (*model_files.values(), "metrics.json")},
        )
