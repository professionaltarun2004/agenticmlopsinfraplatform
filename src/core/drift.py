"""Deterministic drift summaries and unapproved retraining proposals."""

from dataclasses import dataclass
from math import isfinite, sqrt
from typing import Any

import pandas as pd
from pandas.api.types import is_numeric_dtype

from src.contracts.types import PlanSpec


@dataclass(frozen=True)
class DriftSummary:
    """Aggregate feature/label shift scores without retaining source values."""

    feature_shift_score: float
    label_shift_score: float
    shifted_feature_count: int
    feature_count: int
    threshold: float
    retraining_recommended: bool
    feature_shift_scores: tuple[float, ...] = ()

    def as_safe_dict(self) -> dict[str, Any]:
        """Return only finite aggregate values suitable for run summaries."""

        return {
            "feature_shift_score": self.feature_shift_score,
            "label_shift_score": self.label_shift_score,
            "shifted_feature_count": self.shifted_feature_count,
            "feature_count": self.feature_count,
            "threshold": self.threshold,
            "retraining_recommended": self.retraining_recommended,
            "feature_shift_scores": self.feature_shift_scores,
        }


def _validate_frames(reference: pd.DataFrame, current: pd.DataFrame, target: str) -> None:
    if reference.empty or current.empty:
        raise ValueError("reference and current datasets must be non-empty")
    if not reference.columns.is_unique or not current.columns.is_unique:
        raise ValueError("datasets must have unique columns")
    if target not in reference.columns or target not in current.columns:
        raise ValueError("target column must exist in both datasets")
    if set(reference.columns) != set(current.columns):
        raise ValueError("reference and current schemas must match")


def _categorical_shift(reference: pd.Series, current: pd.Series) -> float:
    """Compute total variation distance over category proportions."""

    ref_counts = reference.value_counts(dropna=False, normalize=True)
    cur_counts = current.value_counts(dropna=False, normalize=True)
    categories = set(ref_counts.index).union(cur_counts.index)
    return min(
        1.0,
        sum(abs(float(ref_counts.get(category, 0.0)) - float(cur_counts.get(category, 0.0))) for category in categories) / 2.0,
    )


def _numeric_shift(reference: pd.Series, current: pd.Series) -> float:
    """Compute bounded mean displacement in pooled standard deviation units."""

    ref_values = pd.to_numeric(reference, errors="coerce").dropna()
    cur_values = pd.to_numeric(current, errors="coerce").dropna()
    if ref_values.empty or cur_values.empty:
        return 1.0
    ref_mean = float(ref_values.mean())
    cur_mean = float(cur_values.mean())
    pooled_scale = sqrt((float(ref_values.var(ddof=0)) + float(cur_values.var(ddof=0))) / 2.0)
    scale = max(pooled_scale, abs(ref_mean) * 0.05, abs(cur_mean) * 0.05, 1e-12)
    return min(1.0, abs(cur_mean - ref_mean) / scale)


def evaluate_drift(
    reference: pd.DataFrame,
    current: pd.DataFrame,
    *,
    target_column: str,
    threshold: float = 0.25,
) -> DriftSummary:
    """Compare aggregate feature and label distributions deterministically.

    No rows or category values are copied into the returned summary. Numeric
    features use bounded mean displacement; other features and labels use total
    variation distance. A retraining recommendation remains advisory.
    """

    if not isfinite(threshold) or not 0.0 <= threshold <= 1.0:
        raise ValueError("threshold must be finite and between zero and one")
    _validate_frames(reference, current, target_column)

    feature_scores: list[float] = []
    for column in reference.columns:
        if column == target_column:
            continue
        left, right = reference[column], current[column]
        if is_numeric_dtype(left.dtype) and is_numeric_dtype(right.dtype):
            feature_scores.append(_numeric_shift(left, right))
        else:
            feature_scores.append(_categorical_shift(left, right))

    label_score = _categorical_shift(reference[target_column], current[target_column])
    feature_score = max(feature_scores, default=0.0)
    return DriftSummary(
        feature_shift_score=feature_score,
        label_shift_score=label_score,
        shifted_feature_count=sum(score >= threshold for score in feature_scores),
        feature_count=len(feature_scores),
        threshold=threshold,
        retraining_recommended=max(feature_score, label_score) >= threshold,
        feature_shift_scores=tuple(feature_scores),
    )


def proposal_from_drift(
    summary: DriftSummary,
    *,
    dataset_path: str,
    target_column: str,
) -> PlanSpec | None:
    """Build an unapproved local plan only when drift recommends retraining.

    The plan contains aggregate drift scores and local input identifiers only;
    it does not approve or execute any work. Its standard deterministic hash
    therefore changes when the dataset, target, or threshold changes.
    """

    if not summary.retraining_recommended:
        return None
    if not dataset_path.strip() or not target_column.strip():
        raise ValueError("local dataset path and target column are required")
    return PlanSpec(
        plan_id="drift-triggered-local-retraining",
        version="v1",
        steps=("connect", "validate", "train", "log"),
        inputs={
            "dataset_path": dataset_path,
            "target_column": target_column,
            "drift_summary": summary.as_safe_dict(),
        },
        permissions=("local_read", "local_train", "local_artifact_write"),
        estimated_cost=0.0,
        estimated_llm_tokens=0,
    )
