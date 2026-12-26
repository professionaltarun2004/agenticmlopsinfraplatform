"""Read-only PostgreSQL DataSource adapter with explicit table allowlisting."""

import re
from contextlib import contextmanager
from typing import Any, Callable, Iterator, Sequence

import pandas as pd

from src.contracts.types import ConnectorManifest, RunContext, ValidationReport
from src.connectors.local_files import LocalFileDataSource
from src.core.quarantine import ConnectorQuarantine, QuarantineViolation


ConnectionFactory = Callable[[str], Any]
_IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_SENSITIVE_IDENTIFIER = re.compile(
    r"(?:password|passwd|secret|token|api[_-]?key|credential|authorization)",
    re.IGNORECASE,
)
_SECRET_VALUE = re.compile(
    r"(?i)\b(?:api[_-]?key|access[_-]?token|auth(?:orization)?|password|"
    r"passwd|secret|client[_-]?secret)\b\s*[:=]\s*"
    r"(?:bearer\s+)?[^\s,;]+|\bbearer\s+[A-Za-z0-9._~+/-]{8,}"
)


class PostgresSourceError(RuntimeError):
    """Safe PostgreSQL adapter error with connection details omitted."""


def _default_connection_factory(dsn: str) -> Any:
    """Connect through an installed PostgreSQL DB-API driver, loaded lazily."""

    try:
        import psycopg  # type: ignore[import-not-found]

        return psycopg.connect(dsn)
    except ImportError:
        try:
            import psycopg2  # type: ignore[import-not-found]

            return psycopg2.connect(dsn)
        except ImportError:
            raise PostgresSourceError(
                "install psycopg or inject a PostgreSQL connection factory"
            ) from None


class PostgresDataSource:
    """Read explicitly allowlisted PostgreSQL tables through a DB-API client.

    ``source_ref`` must be a fully qualified ``schema.table`` present in the
    constructor allowlist. Schema discovery and inspection require a dry-run
    context. Row reads require an exact-plan approval containing ``local_read``.
    """

    manifest = ConnectorManifest(
        name="postgres-read-only",
        supports_dry_run=True,
        read_only=True,
        mutates_input_frames=False,
        mock_only=False,
        compliant=True,
    )

    def __init__(
        self,
        dsn: str,
        allowed_tables: Sequence[str],
        connection_factory: ConnectionFactory | None = None,
    ) -> None:
        if not dsn:
            raise ValueError("PostgreSQL DSN is required")
        self._dsn = dsn
        self._allowed_tables = frozenset(self._validate_table_ref(item) for item in allowed_tables)
        self._connection_factory = connection_factory or _default_connection_factory

    @staticmethod
    def _validate_table_ref(table_ref: str) -> str:
        """Validate a qualified table reference and reject sensitive table names."""

        parts = table_ref.split(".")
        if len(parts) != 2 or not all(_IDENTIFIER.fullmatch(part) for part in parts):
            raise ValueError("table allowlist entries must use safe schema.table identifiers")
        if _SENSITIVE_IDENTIFIER.search(table_ref):
            raise ValueError("sensitive table identifiers cannot be allowlisted")
        return table_ref

    def _resolve_table(self, source_ref: str) -> tuple[str, str]:
        """Return separately quoted-safe identifiers only for allowlisted tables."""

        table_ref = self._validate_table_ref(source_ref)
        if table_ref not in self._allowed_tables:
            raise PermissionError("PostgreSQL table is not allowlisted")
        schema, table = table_ref.split(".", 1)
        return schema, table

    @contextmanager
    def _readonly_cursor(self) -> Iterator[Any]:
        """Open a cursor whose first statement makes its transaction read-only."""

        connection = None
        cursor = None
        try:
            try:
                connection = self._connection_factory(self._dsn)
                cursor = connection.cursor()
                cursor.execute("SET TRANSACTION READ ONLY")
            except Exception:
                raise PostgresSourceError("PostgreSQL read-only connection failed") from None
            yield cursor
        except QuarantineViolation:
            raise
        except PostgresSourceError:
            raise
        except Exception:
            raise PostgresSourceError("PostgreSQL read-only query failed") from None
        finally:
            if connection is not None:
                try:
                    connection.rollback()
                except Exception:
                    pass
            if cursor is not None:
                try:
                    cursor.close()
                except Exception:
                    pass
            if connection is not None:
                try:
                    connection.close()
                except Exception:
                    pass

    @staticmethod
    def _require_dry_run(context: RunContext) -> None:
        if not context.is_dry_run:
            raise PermissionError("schema discovery and inspection require dry-run context")

    @staticmethod
    def _quote(identifier: str) -> str:
        """Quote a previously validated PostgreSQL identifier."""

        return '"' + identifier.replace('"', '""') + '"'

    def discover_tables(self, context: RunContext) -> tuple[str, ...]:
        """Discover only configured allowlisted tables visible in the database."""

        self._require_dry_run(context)
        if not self._allowed_tables:
            return ()
        schemas = sorted({table_ref.split(".", 1)[0] for table_ref in self._allowed_tables})
        query = (
            "SELECT table_schema, table_name FROM information_schema.tables "
            "WHERE table_schema = ANY(%s) AND table_type = 'BASE TABLE'"
        )
        with self._readonly_cursor() as cursor:
            cursor.execute(query, (schemas,))
            available = {
                f"{schema}.{table}"
                for schema, table in cursor.fetchall()
                if f"{schema}.{table}" in self._allowed_tables
            }
        return tuple(sorted(available))

    def inspect(self, source_ref: str, context: RunContext) -> dict[str, Any]:
        """Return schema-only metadata for one allowlisted table during dry-run."""

        self._require_dry_run(context)
        schema, table = self._resolve_table(source_ref)
        query = f"SELECT * FROM {self._quote(schema)}.{self._quote(table)} LIMIT 0"
        with self._readonly_cursor() as cursor:
            cursor.execute(query)
            columns = tuple(str(description[0]) for description in (cursor.description or ()))
        if any(_SENSITIVE_IDENTIFIER.search(column) for column in columns):
            raise QuarantineViolation("schema contains a sensitive column; inspection blocked")
        summary = {
            "table": source_ref,
            "columns": columns,
            "read_only": True,
            "schema_only": True,
        }
        return ConnectorQuarantine().sanitize_summary(summary)

    def connect(self, source_ref: str, context: RunContext) -> pd.DataFrame:
        """Read an approved allowlisted table without logging rows or credentials."""

        if context.is_dry_run:
            raise PermissionError("dry-run may inspect schema but cannot read table rows")
        approval = context.approval
        if (
            approval is None
            or approval.plan_hash != context.plan_hash
            or approval.plan_version != context.plan_version
            or "local_read" not in approval.permissions
            or "local_read" not in context.allowed_capabilities
        ):
            raise PermissionError("an exact-plan local_read approval is required")
        schema, table = self._resolve_table(source_ref)
        quoted_table = f"{self._quote(schema)}.{self._quote(table)}"
        with self._readonly_cursor() as cursor:
            cursor.execute(f"SELECT * FROM {quoted_table} LIMIT 0")
            columns = tuple(str(description[0]) for description in (cursor.description or ()))
            if any(_SENSITIVE_IDENTIFIER.search(column) for column in columns):
                raise QuarantineViolation("table contains a sensitive column; row read blocked")
            cursor.execute(f"SELECT * FROM {quoted_table}")
            rows = cursor.fetchall()
        if any(
            isinstance(value, str) and _SECRET_VALUE.search(value)
            for row in rows
            for value in row
        ):
            raise QuarantineViolation("secret-like table value detected; row read blocked")
        try:
            return pd.DataFrame.from_records(rows, columns=columns)
        except Exception:
            raise PostgresSourceError("PostgreSQL rows could not be returned safely") from None

    def validate(
        self, dataset: pd.DataFrame, target_column: str, context: RunContext
    ) -> ValidationReport:
        """Reuse local structural validation without mutating the input frame."""

        return LocalFileDataSource().validate(dataset, target_column, context)
