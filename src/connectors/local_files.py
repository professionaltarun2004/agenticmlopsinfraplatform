"""Read-only local CSV/Parquet source adapter with basic dataset validation."""

from pathlib import Path

import pandas as pd

from src.contracts.types import ConnectorManifest, RunContext, ValidationReport


class LocalFileDataSource:
    """Load local CSV or Parquet datasets without external calls or writes."""

    manifest = ConnectorManifest(
        name="local-csv-parquet",
        supports_dry_run=True,
        read_only=True,
        mutates_input_frames=False,
        mock_only=False,
        compliant=True,
    )

    def connect(self, source_ref: str, context: RunContext) -> pd.DataFrame:
        """Read a local data file after approval-gated workflow entry."""

        path = Path(source_ref).expanduser().resolve(strict=True)
        if not path.is_file():
            raise ValueError("dataset path must identify a local file")
        suffix = path.suffix.lower()
        if suffix == ".csv":
            return pd.read_csv(path)
        if suffix in {".parquet", ".pq"}:
            return pd.read_parquet(path)
        raise ValueError("only CSV and Parquet datasets are supported")

    def validate(
        self, dataset: pd.DataFrame, target_column: str, context: RunContext
    ) -> ValidationReport:
        """Count missing values and duplicate rows and check target usability."""

        missing = {
            str(column): int(count)
            for column, count in dataset.isna().sum().items()
            if int(count) > 0
        }
        target_present = target_column in dataset.columns
        target_missing = int(dataset[target_column].isna().sum()) if target_present else 0
        target_classes = (
            tuple(dataset[target_column].dropna().drop_duplicates().tolist())
            if target_present
            else ()
        )
        errors: list[str] = []
        if dataset.empty:
            errors.append("dataset is empty")
        if not target_present:
            errors.append("target column is missing")
        elif target_missing:
            errors.append("target column contains missing values")
        elif len(target_classes) < 2:
            errors.append("target column must contain at least two classes")

        return ValidationReport(
            row_count=int(len(dataset)),
            column_count=int(len(dataset.columns)),
            missing_values=missing,
            duplicate_rows=int(dataset.duplicated().sum()),
            target_column=target_column,
            target_present=target_present,
            target_missing=target_missing,
            target_classes=target_classes,
            errors=tuple(errors),
        )
