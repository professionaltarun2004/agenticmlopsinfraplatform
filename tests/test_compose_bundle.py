"""Offline checks for the read-only Compose inspection bundle."""

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from src.inspection.app import create_app


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]


class ComposeBundleTests(unittest.TestCase):
    def test_inspection_response_is_allowlisted_and_does_not_change_summary(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            run_dir = root / "demo-safe-run"
            run_dir.mkdir()
            summary_path = run_dir / "metrics.json"
            original = {
                "run_id": "demo-safe-run",
                "status": "completed",
                "status_timeline": [
                    {"stage": "connect", "status": "completed"},
                    {"stage": "validate", "status": "completed"},
                    {"stage": "train", "status": "completed"},
                    {"stage": "log", "status": "completed"},
                ],
                "plan_preview": {"plan_hash": "hash-1", "steps": ["connect", "train"]},
                "validation": {"valid": True, "row_count": 48},
                "selected_model": "baseline",
                "metrics": {"baseline_accuracy": 0.8},
                "quarantine_status": "passed",
                "raw_rows": [{"customer": "PRIVATE_ROW_SENTINEL"}],
                "model_files": {"baseline": "PRIVATE_MODEL_SENTINEL.joblib"},
                "api_key": "PRIVATE_TOKEN_SENTINEL",
            }
            summary_path.write_text(json.dumps(original), encoding="utf-8")
            before = summary_path.read_bytes()

            app = create_app(root)
            response = next(route.endpoint() for route in app.routes if route.path == "/api/runs")
            encoded = json.dumps(response, sort_keys=True)

            self.assertEqual(
                {(route.path, method) for route in app.routes if hasattr(route, "methods") for method in route.methods},
                {
                    ("/", "GET"),
                    ("/api/runs", "GET"),
                    ("/api/events", "GET"),
                    ("/api/connectors", "GET"),
                    ("/api/proposals", "POST"),
                    ("/api/drift/propose", "POST"),
                    ("/api/proposals/{digest}/approve", "POST"),
                    ("/api/proposals/{digest}/run", "POST"),
                },
            )
            self.assertEqual(response[0]["status"], "completed")
            self.assertEqual(response[0]["metrics"], {"baseline_accuracy": 0.8})
            self.assertEqual([step["stage"] for step in response[0]["status_timeline"]], ["connect", "validate", "train", "log"])
            self.assertEqual([step["stage"] for step in response[0]["stage_dag"]], ["connect", "validate", "train", "evaluate", "log"])
            for forbidden in ("PRIVATE_ROW_SENTINEL", "PRIVATE_MODEL_SENTINEL", "PRIVATE_TOKEN_SENTINEL", "raw_rows", "model_files", "api_key"):
                self.assertNotIn(forbidden, encoded)
            self.assertEqual(summary_path.read_bytes(), before)

    def test_compose_config_is_valid_and_mounts_runs_with_expected_permissions(self) -> None:
        if shutil.which("docker") is None:
            self.skipTest("Docker CLI is unavailable")
        result = subprocess.run(
            ["docker", "compose", "--profile", "cli", "config", "--format", "json"],
            cwd=REPOSITORY_ROOT,
            check=False,
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        config = json.loads(result.stdout)
        services = config["services"]
        inspection = services["inspection"]
        runner = services["runner"]
        inspection_mount = next(mount for mount in inspection["volumes"] if mount["target"] == "/app/runs")
        runner_mount = next(mount for mount in runner["volumes"] if mount["target"] == "/app/runs")
        self.assertFalse(inspection_mount.get("read_only", False))
        self.assertFalse(runner_mount.get("read_only", False))
        self.assertTrue(inspection["read_only"])
        self.assertTrue(runner["read_only"])
        self.assertEqual(runner["network_mode"], "none")
        self.assertNotIn("environment", inspection)
        self.assertNotIn("environment", runner)
        self.assertNotIn("env_file", inspection)
        self.assertNotIn("env_file", runner)


if __name__ == "__main__":
    unittest.main()
