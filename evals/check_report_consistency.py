"""Fail unless the dry-eval JSON and Markdown reports describe the same cases."""

import json
import re
from pathlib import Path


REPORT_DIR = Path(__file__).resolve().parent / "reports"
json_report = json.loads((REPORT_DIR / "latest.json").read_text(encoding="utf-8"))
markdown_report = (REPORT_DIR / "latest.md").read_text(encoding="utf-8")
markdown_cases = re.findall(
    r"^\| `([^`]+)` \| (PASS|FAIL) \|$", markdown_report, flags=re.MULTILINE
)
json_cases = [
    (scenario["name"], "PASS" if scenario["passed"] else "FAIL")
    for scenario in json_report["scenarios"]
]
result_line = re.search(r"\*\*Result:\*\* (\d+)/(\d+) passed; (\d+) failed\.", markdown_report)

if result_line is None:
    raise SystemExit("Markdown report has no parseable result line")
if markdown_cases != json_cases:
    raise SystemExit("Markdown scenarios do not match JSON scenarios")
if (int(result_line[1]), int(result_line[2]), int(result_line[3])) != (
    json_report["passed"],
    json_report["total"],
    json_report["failed"],
):
    raise SystemExit("Markdown totals do not match JSON totals")

print(f"Eval JSON/Markdown consistent: {json_report['passed']}/{json_report['total']}")
