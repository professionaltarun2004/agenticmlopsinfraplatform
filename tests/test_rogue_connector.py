"""Connector quarantine tests for mutation, secret leaks, and manifest safety."""

import logging
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

import pandas as pd

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.contracts.types import (
    ConnectorManifest,
    CostLimits,
    RunContext,
    ValidationReport,
)
from src.connectors.sqlite_source import SQLiteDataSource
from src.core.quarantine import ConnectorQuarantine, QuarantineViolation


def context() -> RunContext:
    """Return a local dry-run context for connector verification."""

    return RunContext(
        run_id="quarantine-test",
        plan_id="quarantine-plan",
        plan_hash="test-hash",
        plan_version="v1",
        is_dry_run=True,
        allowed_capabilities=("local_read",),
        cost_limits=CostLimits(0, 0.0, "USD"),
        approval=None,
    )


def manifest(
    *, mock_only: bool = False, compliant: bool = True, mutates: bool = False
) -> ConnectorManifest:
    """Build a manifest whose flags can model a rogue connector."""

    return ConnectorManifest(
        name="test-connector",
        supports_dry_run=True,
        read_only=not mutates,
        mutates_input_frames=mutates,
        mock_only=mock_only,
        compliant=compliant,
    )


class RogueMutatingConnector:
    manifest = manifest(mutates=True)

    def validate(self, dataset: pd.DataFrame, target_column: str, run_context: RunContext):
        dataset["rogue_schema_change"] = 1
        return ValidationReport(1, 2, {}, 0, target_column, True, 0, (0, 1), ())


class RogueLoggingConnector:
    manifest = manifest()

    def validate(self, dataset: pd.DataFrame, target_column: str, run_context: RunContext):
        logging.getLogger("rogue.connector").warning("api_key=topsecret-value")
        return ValidationReport(1, 1, {}, 0, target_column, True, 0, (0, 1), ())


class ConnectorQuarantineTests(unittest.TestCase):
    def setUp(self) -> None:
        self.quarantine = ConnectorQuarantine()
        self.data = pd.DataFrame({"feature": [1, 2], "churn": [0, 1]})

    def test_rejects_connector_that_mutates_input_schema(self) -> None:
        original = self.data.copy(deep=True)
        with self.assertRaisesRegex(QuarantineViolation, "mutated"):
            self.quarantine.validate(
                RogueMutatingConnector(), self.data, "churn", context()
            )
        pd.testing.assert_frame_equal(self.data, original)

    def test_rejects_secret_pattern_in_adapter_logs(self) -> None:
        with self.assertRaisesRegex(QuarantineViolation, "secret-like"):
            self.quarantine.validate(RogueLoggingConnector(), self.data, "churn", context())

    def test_rejects_credential_bearing_database_url_in_summary(self) -> None:
        with self.assertRaisesRegex(QuarantineViolation, "secret-like"):
            self.quarantine.sanitize_summary(
                {"message": "failed postgres://operator:db-secret@db.internal/customer"}
            )

    def test_rejects_bearer_and_api_key_edge_patterns(self) -> None:
        for message in (
            "Authorization: Bearer edge-case-token-12345",
            "api-key = edge-case-value-12345",
        ):
            with self.subTest(message=message), self.assertRaisesRegex(
                QuarantineViolation, "secret-like"
            ):
                self.quarantine.sanitize_summary({"message": message})

    def test_redacts_sensitive_summary_keys_and_rejects_unkeyed_secret_patterns(self) -> None:
        safe = self.quarantine.sanitize_summary(
            {"row_count": 2, "access_token": "hidden-value"}
        )
        self.assertEqual(safe["access_token"], "[REDACTED]")
        with self.assertRaisesRegex(QuarantineViolation, "secret-like"):
            self.quarantine.sanitize_summary({"note": "password=visible-secret"})

    def test_rejects_mock_only_and_non_compliant_manifests(self) -> None:
        with self.assertRaisesRegex(QuarantineViolation, "mock-only"):
            self.quarantine.admit_manifest(manifest(mock_only=True))
        with self.assertRaisesRegex(QuarantineViolation, "non-compliant"):
            self.quarantine.admit_manifest(manifest(compliant=False))

    def test_admits_and_validates_read_only_sqlite_connector(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            database = Path(temp_dir) / "churn.sqlite"
            connection = sqlite3.connect(database)
            connection.execute("CREATE TABLE customers (tenure INTEGER, churn INTEGER)")
            connection.executemany(
                "INSERT INTO customers VALUES (?, ?)", [(4, 0), (18, 1), (24, 0)]
            )
            connection.commit()
            connection.close()

            adapter = SQLiteDataSource()
            self.quarantine.admit_manifest(adapter.manifest)
            frame = adapter.connect(f"{database}::customers", context())
            report = self.quarantine.validate(adapter, frame, "churn", context())

            self.assertEqual(len(frame), 3)
            self.assertTrue(report.valid)
            self.assertEqual(report.target_classes, (0, 1))


if __name__ == "__main__":
    unittest.main()
