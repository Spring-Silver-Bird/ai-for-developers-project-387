#!/usr/bin/env python3
"""Validate the report against collected input and the actual tool results."""

import json
import os
import re
import sys
from pathlib import Path


def field(report, name):
    match = re.search(rf"(?m)^[ \t]*{re.escape(name)}:[ \t]*([^\r\n]*)", report)
    return match.group(1).strip() if match else None


def validate(report, input_status, events):
    result = field(report, "RESULT")
    issue = field(report, "ISSUE")
    if input_status.get("status") not in {"AVAILABLE", "DATA_UNAVAILABLE"}:
        raise ValueError("Invalid input availability status")
    if input_status["status"] == "DATA_UNAVAILABLE" and result != "DATA_UNAVAILABLE":
        raise ValueError("Unavailable input cannot produce an audit finding or no-findings result")
    sandbox_training_run = (
        os.environ.get("GITHUB_REPOSITORY") == "Spring-Silver-Bird/calendar-audit-sandbox"
        and os.environ.get("GITHUB_EVENT_NAME") == "workflow_dispatch"
        and os.environ.get("TRAINING") == "true"
    )
    if sandbox_training_run and input_status["status"] == "AVAILABLE" and result in {"NO_FINDINGS", "DATA_UNAVAILABLE"}:
        raise ValueError("Sandbox training with available input must execute the educational fixture")
    if sandbox_training_run and result == "DATA_UNAVAILABLE" and "TRAINING ONLY" not in report:
        raise ValueError("Sandbox unavailable-data report must be marked TRAINING ONLY")
    calls = []
    for event in events:
        if event.get("type") == "error":
            raise ValueError("Agent output contains an error event")
        part = event.get("part", {})
        if event.get("type") != "tool_use" or part.get("tool") != "create_audit_issue":
            continue
        state = part.get("state", {})
        if state.get("status") != "completed":
            raise ValueError("Audit issue tool did not complete successfully")
        output = json.loads(state.get("output", ""))
        if not isinstance(output, dict):
            raise ValueError("Invalid audit issue tool output")
        calls.append((state.get("input", {}), output))
    if len(calls) > 1:
        raise ValueError("More than one audit issue tool call")
    if result in {"NO_FINDINGS", "DATA_UNAVAILABLE"}:
        if issue != "none" or calls:
            raise ValueError("Result without findings cannot refer to an issue or issue tool call")
        reason = field(report, "REASON") or ""
        if result == "DATA_UNAVAILABLE":
            if not reason:
                raise ValueError("Missing reason for unavailable data")
            if input_status["status"] == "DATA_UNAVAILABLE" and reason != input_status.get("reason"):
                raise ValueError("Unavailable input reason does not match the collected status")
        return {"result": result, "issue": None, "reason": reason}
    if result not in {"FINDINGS", "REGRESSION", "TRAINING"} or len(calls) != 1:
        raise ValueError("Invalid result or missing audit issue tool call")
    match = re.fullmatch(r"(?:existing[ \t]+)?#([1-9][0-9]*)", issue or "")
    if not match:
        raise ValueError("Missing issue number")
    args, output = calls[0]
    if output.get("issue") != int(match.group(1)):
        raise ValueError("Report issue does not match tool output")
    expected = {
        "FINDINGS": {"created", "existing", "needs_review"},
        "REGRESSION": {"regression"},
        "TRAINING": {"created", "existing", "needs_review"},
    }
    if output.get("status") not in expected[result]:
        raise ValueError("Report result does not match tool output")
    fingerprint = args.get("fingerprint")
    sandbox_fingerprint = fingerprint == "audit-test-gap-sandbox-regression-fixture"
    if (
        os.environ.get("GITHUB_REPOSITORY") == "Spring-Silver-Bird/calendar-audit-sandbox"
        and os.environ.get("TRAINING") == "true"
        and not sandbox_fingerprint
    ):
        raise ValueError("Sandbox training requires the reserved educational fingerprint")
    sandbox_training = sandbox_fingerprint and sandbox_training_run
    if sandbox_fingerprint and (not sandbox_training or result not in {"TRAINING", "REGRESSION"}):
        raise ValueError("Sandbox training cannot be reported as a production finding")
    if fingerprint == "audit-training-manual" and result != "TRAINING":
        raise ValueError("Training cannot be reported as a production finding")
    if result == "TRAINING":
        if fingerprint != "audit-training-manual" and not sandbox_training:
            raise ValueError("Training result is not linked to the training fingerprint")
        if output.get("status") == "needs_review" and not field(report, "REASON"):
            raise ValueError("Training result needs an explicit human-review reason")
    return {"result": result, "issue": int(match.group(1)), "reason": field(report, "REASON") or ""}


def main():
    if len(sys.argv) != 4:
        raise ValueError("Expected report, input status and agent output paths")
    report = Path(sys.argv[1]).read_text(encoding="utf-8")
    status = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
    with Path(sys.argv[3]).open(encoding="utf-8") as source:
        events = [json.loads(line) for line in source if line.strip()]
    print(json.dumps(validate(report, status, events), ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, TypeError, OSError) as exc:
        print(f"Invalid audit output: {exc}", file=sys.stderr)
        sys.exit(1)
