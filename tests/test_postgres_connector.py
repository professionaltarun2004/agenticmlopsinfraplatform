"""Offline contract and safety tests for the PostgreSQL source adapter."""

import sys
import unittest
from pathlib import Path
from typing import Any

import pandas as pd

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.contracts.types import CostLimits, PlanApproval, RunContext
from src.connectors.postgres_source import PostgresDataSource, PostgresSourceError
from src.core.quarantine import ConnectorQuarantine, QuarantineViolation


class FakeCursor:
    """Small DB-API cursor fixture; it never opens a socket."""

    def __init__(
        self,
        *,
        tables: list[tuple[str, str]],
        columns: list[str],
        rows: list[tuple[Any, ...]],
        query_error: Exception | None = None,
    ) -> None:
        self.tables = tables
        self.columns = columns
        self.rows = rows
        self.query_error = query_error
        self.description: list[tuple[str]] = []
        self.result: list[tuple[Any, ...]] = []
        self.statements: list[tuple[str, Any]] = []
        self.closed = False

    def execute(self, query: str, parameters: Any = None) -> None:
        self.statements.append((query, parameters))
        if self.query_error is not None and query != "SET TRANSACTION READ ONLY":
            raise self.query_error
        if "information_schema.tables" in query:
            self.description = [("table_schema",), ("table_name",)]
            self.result = list(self.tables)
        elif query.startswith("SELECT *"):
            self.description = [(column,) for column in self.columns]
            self.result = [] if "LIMIT 0" in query else list(self.rows)
        else:
            self.result = []

    def fetchall(self) -> list[tuple[Any, ...]]:
        return list(self.result)

    def close(self) -> None:
        self.closed = True


class FakeConnection:
    """Connection fixture that records transaction and close behavior."""

    def __init__(self, cursor: FakeCursor) -> None:
        self.fake_cursor = cursor
        self.rolled_back = False
        self.closed = False

    def cursor(self) -> FakeCursor:
        return self.fake_cursor

    def rollback(self) -> None:
        self.rolled_back = True

    def close(self) -> None:
        self.closed = True


class FakeFactory:
    """Injectable factory returning only in-memory fake DB-API connections."""

    def __init__(self, cursor: FakeCursor, error: Exception | None = None) -> None:
        self.cursor = cursor
        self.error = error
        self.dsn_values: list[str] = []
        self.connections: list[FakeConnection] = []

    def __call__(self, dsn: str) -> FakeConnection:
        self.dsn_values.append(dsn)
        if self.error is not None:
            raise self.error
        connection = FakeConnection(self.cursor)
        self.connections.append(connection)
        return connection


def dry_run_context() -> RunContext:
    return RunContext(
        run_id="pg-dry-run",
        plan_id="pg-plan",
        plan_hash="plan-digest",
        plan_version="v1",
        is_dry_run=True,
        allowed_capabilities=("local_read",),
        cost_limits=CostLimits(0, 0.0, None),
        approval=None,
    )


def approved_context() -> RunContext:
    approval = PlanApproval(
        plan_hash="plan-digest",
        plan_version="v1",
        permissions=("local_read",),
        max_external_cost=0.0,
    )
    return RunContext(
        run_id="pg-approved-run",
        plan_id="pg-plan",
        plan_hash="plan-digest",
        plan_version="v1",
        is_dry_run=False,
        allowed_capabilities=("local_read",),
        cost_limits=CostLimits(0, 0.0, None),
        approval=approval,
    )


def make_source(
    *,
    columns: list[str] | None = None,
    rows: list[tuple[Any, ...]] | None = None,
    factory_error: Exception | None = None,
    query_error: Exception | None = None,
) -> tuple[PostgresDataSource, FakeFactory, FakeCursor]:
    cursor = FakeCursor(
        tables=[("public", "customers"), ("public", "other_table")],
        columns=columns or ["tenure", "churn"],
        rows=rows or [(12, 0), (25, 1)],
        query_error=query_error,
    )
    factory = FakeFactory(cursor, factory_error)
    source = PostgresDataSource(
        dsn="postgresql://operator:secret@localhost/example",
        allowed_tables=("public.customers",),
        connection_factory=factory,
    )
    return source, factory, cursor


class PostgresConnectorTests(unittest.TestCase):
    def test_discovers_only_allowlisted_tables_and_inspects_schema_in_dry_run(self) -> None:
        source, factory, cursor = make_source()
        context = dry_run_context()

        self.assertEqual(source.discover_tables(context), ("public.customers",))
        schema = source.inspect("public.customers", context)

        self.assertEqual(schema["columns"], ["tenure", "churn"])
        self.assertTrue(schema["schema_only"])
        self.assertNotIn("secret", repr(schema))
        self.assertEqual(
            [query for query, _ in cursor.statements],
            [
                "SET TRANSACTION READ ONLY",
                "SELECT table_schema, table_name FROM information_schema.tables "
                "WHERE table_schema = ANY(%s) AND table_type = 'BASE TABLE'",
                "SET TRANSACTION READ ONLY",
                "SELECT * FROM \"public\".\"customers\" LIMIT 0",
            ],
        )

    def test_connect_reads_only_after_exact_local_read_approval(self) -> None:
        source, factory, cursor = make_source()

        frame = source.connect("public.customers", approved_context())

        pd.testing.assert_frame_equal(frame, pd.DataFrame({"tenure": [12, 25], "churn": [0, 1]}))
        self.assertEqual(cursor.statements[0][0], "SET TRANSACTION READ ONLY")
        self.assertEqual(
            [query for query, _ in cursor.statements],
            [
                "SET TRANSACTION READ ONLY",
                "SELECT * FROM \"public\".\"customers\" LIMIT 0",
                "SELECT * FROM \"public\".\"customers\"",
            ],
        )
        self.assertTrue(factory.connections[0].rolled_back)
        self.assertTrue(factory.connections[0].closed)
        self.assertNotIn("secret", repr(frame))

    def test_schema_inspection_rejects_non_dry_run_context(self) -> None:
        source, factory, _ = make_source()

        with self.assertRaisesRegex(PermissionError, "dry-run"):
            source.inspect("public.customers", approved_context())
        self.assertEqual(factory.dsn_values, [])

    def test_unallowlisted_table_is_rejected_before_connection(self) -> None:
        source, factory, _ = make_source()

        with self.assertRaises(PermissionError):
            source.connect("public.other_table", approved_context())
        self.assertEqual(factory.dsn_values, [])

    def test_malicious_table_reference_is_rejected_before_connection(self) -> None:
        source, factory, _ = make_source()

        with self.assertRaises(ValueError):
            source.connect('public.customers; DROP TABLE "public".customers', approved_context())
        self.assertEqual(factory.dsn_values, [])

    def test_row_read_requires_approval_and_is_not_allowed_in_dry_run(self) -> None:
        source, factory, _ = make_source()
        unapproved = approved_context()
        unapproved = RunContext(
            run_id=unapproved.run_id,
            plan_id=unapproved.plan_id,
            plan_hash=unapproved.plan_hash,
            plan_version=unapproved.plan_version,
            is_dry_run=False,
            allowed_capabilities=unapproved.allowed_capabilities,
            cost_limits=unapproved.cost_limits,
            approval=None,
        )

        with self.assertRaisesRegex(PermissionError, "exact-plan"):
            source.connect("public.customers", unapproved)
        self.assertEqual(factory.dsn_values, [])
        with self.assertRaisesRegex(PermissionError, "dry-run"):
            source.connect("public.customers", dry_run_context())

    def test_approval_for_different_plan_hash_is_rejected(self) -> None:
        source, factory, _ = make_source()
        approved = approved_context()
        mismatched = RunContext(
            run_id=approved.run_id,
            plan_id=approved.plan_id,
            plan_hash="different-plan-hash",
            plan_version=approved.plan_version,
            is_dry_run=False,
            allowed_capabilities=approved.allowed_capabilities,
            cost_limits=approved.cost_limits,
            approval=approved.approval,
        )

        with self.assertRaisesRegex(PermissionError, "exact-plan"):
            source.connect("public.customers", mismatched)
        self.assertEqual(factory.dsn_values, [])

    def test_approval_for_different_plan_version_is_rejected(self) -> None:
        source, factory, _ = make_source()
        approved = approved_context()
        mismatched = RunContext(
            run_id=approved.run_id,
            plan_id=approved.plan_id,
            plan_hash=approved.plan_hash,
            plan_version="v2",
            is_dry_run=False,
            allowed_capabilities=approved.allowed_capabilities,
            cost_limits=approved.cost_limits,
            approval=approved.approval,
        )

        with self.assertRaisesRegex(PermissionError, "exact-plan"):
            source.connect("public.customers", mismatched)
        self.assertEqual(factory.dsn_values, [])

    def test_sensitive_schema_column_is_blocked_before_rows_are_selected(self) -> None:
        source, _, cursor = make_source(columns=["customer_id", "api_token", "churn"])

        with self.assertRaisesRegex(QuarantineViolation, "sensitive column"):
            source.inspect("public.customers", dry_run_context())
        with self.assertRaisesRegex(QuarantineViolation, "sensitive column"):
            source.connect("public.customers", approved_context())
        self.assertFalse(any(query == 'SELECT * FROM "public"."customers"' for query, _ in cursor.statements))

    def test_secret_like_row_value_is_quarantined(self) -> None:
        source, _, _ = make_source(
            columns=["note", "churn"], rows=[("api_key=never-log-this", 1)]
        )

        with self.assertRaisesRegex(QuarantineViolation, "secret-like") as caught:
            source.connect("public.customers", approved_context())
        self.assertNotIn("never-log-this", str(caught.exception))

    def test_connection_error_does_not_expose_dsn_or_driver_details(self) -> None:
        source, _, _ = make_source(
            factory_error=RuntimeError("password=do-not-expose-this-value")
        )

        with self.assertRaises(PostgresSourceError) as caught:
            source.inspect("public.customers", dry_run_context())
        self.assertNotIn("do-not-expose-this-value", str(caught.exception))

    def test_query_error_does_not_expose_credentials_or_driver_details(self) -> None:
        source, _, _ = make_source(
            query_error=RuntimeError("password=hidden-query-secret")
        )

        with self.assertRaises(PostgresSourceError) as caught:
            source.inspect("public.customers", dry_run_context())
        self.assertNotIn("hidden-query-secret", str(caught.exception))

    def test_validation_is_compatible_with_quarantine_guard(self) -> None:
        source, _, _ = make_source()
        frame = source.connect("public.customers", approved_context())
        report = ConnectorQuarantine().validate(
            source, frame, "churn", approved_context()
        )
        self.assertTrue(report.valid)
        self.assertEqual(report.target_classes, (0, 1))


if __name__ == "__main__":
    unittest.main()
