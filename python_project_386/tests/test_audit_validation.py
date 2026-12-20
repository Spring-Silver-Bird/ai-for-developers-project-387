import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / ".github/scripts/validate-audit-output.py"


def validate(tmp_path, report, input_status, events, *, env=None):
    report_file = tmp_path / "report.md"
    status_file = tmp_path / "input.json"
    output_file = tmp_path / "output.jsonl"
    report_file.write_text(report, encoding="utf-8")
    status_file.write_text(json.dumps(input_status), encoding="utf-8")
    output_file.write_text("\n".join(json.dumps(event) for event in events), encoding="utf-8")
    return subprocess.run(
        [sys.executable, str(SCRIPT), str(report_file), str(status_file), str(output_file)],
        capture_output=True,
        text=True,
        check=False,
        env={**os.environ, **(env or {})},
    )


def tool_result(status, issue):
    return {
        "type": "tool_use",
        "part": {
            "tool": "create_audit_issue",
            "state": {"status": "completed", "output": json.dumps({"status": status, "issue": issue})},
        },
    }


@pytest.mark.parametrize("result", ["NO_FINDINGS", "FINDINGS", "REGRESSION"])
def test_missing_input_cannot_be_reported_as_success(tmp_path, result):
    process = validate(
        tmp_path, f"RESULT: {result}\nISSUE: none\n", {"status": "DATA_UNAVAILABLE", "reason": "missing"}, []
    )
    assert process.returncode != 0


def test_unavailable_input_has_explicit_reason_and_no_issue(tmp_path):
    process = validate(
        tmp_path,
        "RESULT: DATA_UNAVAILABLE\nISSUE: none\nREASON: missing source\n",
        {"status": "DATA_UNAVAILABLE", "reason": "missing source"},
        [],
    )
    assert process.returncode == 0, process.stderr
    assert json.loads(process.stdout)["result"] == "DATA_UNAVAILABLE"


def test_regression_requires_matching_tool_result(tmp_path):
    report = "RESULT: REGRESSION\nISSUE: #12\n"
    status = {"status": "AVAILABLE", "reason": ""}
    assert validate(tmp_path, report, status, []).returncode != 0
    assert validate(tmp_path, report, status, [tool_result("created", 12)]).returncode != 0
    assert validate(tmp_path, report, status, [tool_result("regression", 13)]).returncode != 0
    process = validate(tmp_path, report, status, [tool_result("regression", 12)])
    assert process.returncode == 0, process.stderr


def test_needs_review_cannot_be_reported_as_no_findings(tmp_path):
    process = validate(
        tmp_path,
        "RESULT: NO_FINDINGS\nISSUE: none\n",
        {"status": "AVAILABLE", "reason": ""},
        [tool_result("needs_review", 10)],
    )
    assert process.returncode != 0


@pytest.mark.parametrize("status", ["created", "existing", "needs_review"])
def test_finding_requires_the_matching_issue_tool_response(tmp_path, status):
    process = validate(
        tmp_path,
        "RESULT: FINDINGS\nISSUE: existing #10\nREASON: Human review required\n",
        {"status": "AVAILABLE", "reason": ""},
        [tool_result(status, 10)],
    )
    assert process.returncode == 0, process.stderr


def test_finding_needs_review_requires_reason(tmp_path):
    process = validate(
        tmp_path,
        "RESULT: FINDINGS\nISSUE: #10\n",
        {"status": "AVAILABLE", "reason": ""},
        [tool_result("needs_review", 10)],
    )
    assert process.returncode != 0


def test_unavailable_result_without_reason_fails(tmp_path):
    process = validate(
        tmp_path,
        "RESULT: DATA_UNAVAILABLE\nISSUE: none\n",
        {"status": "AVAILABLE", "reason": ""},
        [],
    )
    assert process.returncode != 0


def test_failed_tool_is_not_a_valid_no_findings_result(tmp_path):
    failed = {"type": "tool_use", "part": {"tool": "create_audit_issue", "state": {"status": "error"}}}
    process = validate(
        tmp_path,
        "RESULT: NO_FINDINGS\nISSUE: none\n",
        {"status": "AVAILABLE", "reason": ""},
        [failed],
    )
    assert process.returncode != 0


def test_agent_error_event_cannot_be_reported_as_no_findings(tmp_path):
    process = validate(
        tmp_path,
        "RESULT: NO_FINDINGS\nISSUE: none\n",
        {"status": "AVAILABLE", "reason": ""},
        [{"type": "error", "error": {"name": "ProviderError"}}],
    )
    assert process.returncode != 0


def test_sandbox_training_result_is_limited_to_manual_sandbox_runs(tmp_path):
    event = tool_result("created", 12)
    event["part"]["state"]["input"] = {"fingerprint": "audit-test-gap-sandbox-regression-fixture"}
    report = "RESULT: TRAINING\nISSUE: #12\n"
    status = {"status": "AVAILABLE", "reason": ""}
    assert validate(tmp_path, report, status, [event]).returncode != 0
    process = validate(
        tmp_path,
        report,
        status,
        [event],
        env={
            "GITHUB_REPOSITORY": "Spring-Silver-Bird/calendar-audit-sandbox",
            "GITHUB_EVENT_NAME": "workflow_dispatch",
            "TRAINING": "true",
        },
    )
    assert process.returncode == 0, process.stderr


def test_training_issue_cannot_be_reported_as_production_finding(tmp_path):
    event = tool_result("created", 12)
    event["part"]["state"]["input"] = {"fingerprint": "audit-test-gap-sandbox-regression-fixture"}
    process = validate(
        tmp_path,
        "RESULT: FINDINGS\nISSUE: #12\n",
        {"status": "AVAILABLE", "reason": ""},
        [event],
    )
    assert process.returncode != 0


def test_sandbox_training_cannot_report_ordinary_finding(tmp_path):
    event = tool_result("created", 12)
    event["part"]["state"]["input"] = {"fingerprint": "audit-contract-drift-example"}
    process = validate(
        tmp_path,
        "RESULT: FINDINGS\nISSUE: #12\n",
        {"status": "AVAILABLE", "reason": ""},
        [event],
        env={
            "GITHUB_REPOSITORY": "Spring-Silver-Bird/calendar-audit-sandbox",
            "GITHUB_EVENT_NAME": "workflow_dispatch",
            "TRAINING": "true",
        },
    )
    assert process.returncode != 0


def test_sandbox_needs_review_requires_reason(tmp_path):
    event = tool_result("needs_review", 12)
    event["part"]["state"]["input"] = {"fingerprint": "audit-test-gap-sandbox-regression-fixture"}
    env = {
        "GITHUB_REPOSITORY": "Spring-Silver-Bird/calendar-audit-sandbox",
        "GITHUB_EVENT_NAME": "workflow_dispatch",
        "TRAINING": "true",
    }
    status = {"status": "AVAILABLE", "reason": ""}
    assert validate(tmp_path, "RESULT: TRAINING\nISSUE: #12\n", status, [event], env=env).returncode != 0
    process = validate(
        tmp_path, "RESULT: TRAINING\nISSUE: #12\nREASON: Human review required\n", status, [event], env=env
    )
    assert process.returncode == 0, process.stderr


@pytest.mark.parametrize("result", ["NO_FINDINGS", "DATA_UNAVAILABLE"])
def test_sandbox_available_input_requires_fixture_call(tmp_path, result):
    process = validate(
        tmp_path,
        f"RESULT: {result}\nISSUE: none\nREASON: missing evidence\n",
        {"status": "AVAILABLE", "reason": ""},
        [],
        env={
            "GITHUB_REPOSITORY": "Spring-Silver-Bird/calendar-audit-sandbox",
            "GITHUB_EVENT_NAME": "workflow_dispatch",
            "TRAINING": "true",
        },
    )
    assert process.returncode != 0


def test_sandbox_unavailable_input_still_skips_fixture(tmp_path):
    process = validate(
        tmp_path,
        "# TRAINING ONLY audit report\nRESULT: DATA_UNAVAILABLE\nISSUE: none\nREASON: missing source\n",
        {"status": "DATA_UNAVAILABLE", "reason": "missing source"},
        [],
        env={
            "GITHUB_REPOSITORY": "Spring-Silver-Bird/calendar-audit-sandbox",
            "GITHUB_EVENT_NAME": "workflow_dispatch",
            "TRAINING": "true",
        },
    )
    assert process.returncode == 0, process.stderr


def test_sandbox_unavailable_report_requires_training_marker(tmp_path):
    process = validate(
        tmp_path,
        "RESULT: DATA_UNAVAILABLE\nISSUE: none\nREASON: missing source\n",
        {"status": "DATA_UNAVAILABLE", "reason": "missing source"},
        [],
        env={
            "GITHUB_REPOSITORY": "Spring-Silver-Bird/calendar-audit-sandbox",
            "GITHUB_EVENT_NAME": "workflow_dispatch",
            "TRAINING": "true",
        },
    )
    assert process.returncode != 0
