"""Read-only local SQLite connector implementing the DataSource contract."""

import sqlite3
from pathlib import Path

import pandas as pd

from src.contracts.types import ConnectorManifest, RunContext, ValidationReport
from src.connectors.local_files import LocalFileDataSource


class SQLiteDataSource:
    """Read one named table from a local SQLite database in read-only mode.

    Source references use ``<database-path>::<table-name>``.
    """

    manifest = ConnectorManifest(
        name="local-sqlite-read-only",
        supports_dry_run=True,
        read_only=True,
        mutates_input_frames=False,
        mock_only=False,
        compliant=True,
    )

    def connect(self, source_ref: str, context: RunContext) -> pd.DataFrame:
        """Read the selected table using SQLite's read-only URI mode."""

        try:
            database_ref, table_name = source_ref.rsplit("::", 1)
        except ValueError as error:
            raise ValueError("SQLite source reference must be <path>::<table>") from error
        if not database_ref or not table_name:
            raise ValueError("SQLite database path and table name are required")

        path = Path(database_ref).expanduser().resolve(strict=True)
        if not path.is_file():
            raise ValueError("SQLite source path must identify a local file")
        quoted_table = '"' + table_name.replace('"', '""') + '"'
        connection = sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)
        try:
            return pd.read_sql_query(f"SELECT * FROM {quoted_table}", connection)
        finally:
            connection.close()

    def validate(
        self, dataset: pd.DataFrame, target_column: str, context: RunContext
    ) -> ValidationReport:
        """Use the local frame validator without modifying its input."""

        return LocalFileDataSource().validate(dataset, target_column, context)
