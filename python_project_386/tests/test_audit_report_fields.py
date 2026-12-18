import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / ".github/scripts/audit-report-fields.sh"


@pytest.mark.parametrize("line", ["RESULT: FINDINGS", "  RESULT: FINDINGS  ", "\tRESULT: FINDINGS"])
def test_result_accepts_indentation(tmp_path, line):
    report = tmp_path / "report.md"
    report.write_text(line + "\n")
    result = subprocess.run(
        ["bash", "-c", 'source "$1"; audit_report_result "$2"', "bash", str(SCRIPT), str(report)],
        capture_output=True,
        text=True,
        check=True,
    )
    assert result.stdout == "FINDINGS\n"


@pytest.mark.parametrize(
    ("line", "expected"),
    [("ISSUE: #42", True), ("  ISSUE: existing #42  ", True), ("ISSUE: none", False), ("ISSUE: #42x", False)],
)
def test_issue_line_requires_number(tmp_path, line, expected):
    report = tmp_path / "report.md"
    report.write_text(line + "\n")
    result = subprocess.run(
        ["bash", "-c", 'source "$1"; audit_report_has_issue "$2"', "bash", str(SCRIPT), str(report)],
        check=False,
    )
    assert (result.returncode == 0) is expected
