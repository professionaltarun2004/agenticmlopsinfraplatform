"""Quarantine checks for connector safety, summaries, and admission manifests."""

import io
import json
import logging
import re
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import asdict, is_dataclass
from typing import Any, Mapping

import pandas as pd
from pandas.testing import assert_frame_equal

from src.contracts.types import ConnectorManifest, RunContext, ValidationReport
from src.core.gates import redact_sensitive


_SECRET_PATTERN = re.compile(
    r"(?i)\b(?:postgres(?:ql)?|mysql|mongodb(?:\+srv)?)://[^@\s:/]+:[^@\s/]+@[^?\s]+|"
    r"\b(?:api[_-]?key|access[_-]?token|auth(?:orization)?|password|"
    r"passwd|secret|client[_-]?secret)\b\s*[:=]\s*"
    r"(?:bearer\s+)?[^\s,;]+|\bbearer\s+[A-Za-z0-9._~+/-]{8,}"
)


class QuarantineViolation(PermissionError):
    """Raised when a connector violates the read-only safety contract."""


class ConnectorQuarantine:
    """Check data-source behavior before results are trusted or adapters admitted."""

    def admit_manifest(self, manifest: ConnectorManifest) -> None:
        """Reject mock-only, non-compliant, or unsafe connector manifests."""

        if manifest.mock_only:
            raise QuarantineViolation("mock-only connectors cannot be admitted")
        if not manifest.compliant:
            raise QuarantineViolation("connector manifest is marked non-compliant")
        if not manifest.supports_dry_run:
            raise QuarantineViolation("connector must support dry-run verification")
        if not manifest.read_only or manifest.mutates_input_frames:
            raise QuarantineViolation("connector manifest exceeds read-only boundaries")

    def sanitize_summary(self, summary: Any) -> Any:
        """Redact sensitive-key values and reject secret-like values in summaries."""

        if is_dataclass(summary):
            summary = asdict(summary)
        safe = redact_sensitive(summary)
        serialized = json.dumps(safe, sort_keys=True, default=str)
        if _SECRET_PATTERN.search(serialized):
            raise QuarantineViolation("secret-like value found in connector summary")
        return safe

    def validate(
        self,
        adapter: Any,
        dataset: pd.DataFrame,
        target_column: str,
        context: RunContext,
    ) -> ValidationReport:
        """Validate against a defensive copy and reject mutation or secret leaks."""

        probe = dataset.copy(deep=True)
        before = probe.copy(deep=True)
        log_buffer = io.StringIO()
        handler = logging.StreamHandler(log_buffer)
        root_logger = logging.getLogger()
        previous_handlers = root_logger.handlers[:]
        previous_level = root_logger.level
        root_logger.handlers = [handler]
        root_logger.setLevel(logging.DEBUG)
        result: Any = None
        adapter_error: Exception | None = None
        try:
            with redirect_stdout(log_buffer), redirect_stderr(log_buffer):
                try:
                    result = adapter.validate(probe, target_column, context)
                except Exception as error:
                    adapter_error = error
        finally:
            root_logger.handlers = previous_handlers
            root_logger.setLevel(previous_level)
            handler.close()

        try:
            assert_frame_equal(probe, before, check_dtype=True, check_like=False)
        except AssertionError as error:
            raise QuarantineViolation(
                "connector mutated the input frame or schema during validation"
            ) from error

        if _SECRET_PATTERN.search(log_buffer.getvalue()):
            raise QuarantineViolation("secret-like value found in connector logs")
        if adapter_error is not None:
            raise adapter_error
        self.sanitize_summary(result)
        if not isinstance(result, ValidationReport):
            raise QuarantineViolation("connector returned an unsupported validation summary")
        return result
