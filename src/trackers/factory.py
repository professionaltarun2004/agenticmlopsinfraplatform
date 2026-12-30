"""Explicit tracker selection with local JSON as the safe default."""

from __future__ import annotations

import os
from pathlib import Path

from src.contracts.types import Tracker
from src.core.paths import DEFAULT_RUNS_DIR
from src.trackers.local_tracker import LocalTracker
from src.trackers.mlflow_tracker import MlflowClient, MlflowTracker


def create_tracker(
    *,
    provider: str | None = None,
    tracking_uri: str | Path | None = None,
    runs_dir: str | Path | None = None,
    mlflow_client: MlflowClient | None = None,
) -> Tracker:
    """Select a tracker explicitly; omitted provider always means local JSON."""

    selected = (provider or "local_json").strip().lower()
    if selected in {"local", "local_json"}:
        return LocalTracker(runs_dir or DEFAULT_RUNS_DIR)
    if selected == "mlflow":
        if tracking_uri is None:
            raise ValueError("MLflow opt-in requires an explicit tracking URI")
        return MlflowTracker(
            tracking_uri,
            local_tracker=LocalTracker(runs_dir or DEFAULT_RUNS_DIR),
            client=mlflow_client,
        )
    raise ValueError("unsupported tracker provider")


def tracker_from_environment(runs_dir: str | Path | None = None) -> Tracker:
    """Read only explicit opt-in settings; no provider is selected by default."""

    provider = os.environ.get("MLOPS_TRACKER_PROVIDER", "local_json")
    if provider.strip().lower() != "mlflow":
        return create_tracker(provider=provider, runs_dir=runs_dir)
    return create_tracker(
        provider=provider,
        tracking_uri=os.environ.get("MLFLOW_TRACKING_URI"),
        runs_dir=runs_dir,
    )
