#!/usr/bin/env python3
"""Publish an unchanged no-findings result once per commit in the audit journal."""

import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

JOURNAL_ISSUE = 41
MAIN_REPOSITORY = "Spring-Silver-Bird/ai-for-developers-project-387"


def journal_number(repository, configured):
    if configured:
        if not re.fullmatch(r"[1-9][0-9]*", configured):
            raise ValueError("Invalid journal issue number")
        return int(configured)
    if repository == MAIN_REPOSITORY:
        return JOURNAL_ISSUE
    raise ValueError("Audit journal issue must be configured for this repository")


def report_field(report, name, *, ignore_case=False):
    """Use the first field, as the audit workflow does for RESULT."""
    flags = re.MULTILINE | (re.IGNORECASE if ignore_case else 0)
    match = re.search(rf"^[ \t]*{re.escape(name)}:[ \t]*([^\r\n]*)", report, flags=flags)
    return match.group(1).strip() if match else None


def gh(*args, payload=None):
    result = subprocess.run(
        ["gh", "api", *args],
        input=json.dumps(payload) if payload is not None else None,
        text=True,
        capture_output=True,
        check=True,
    )
    return json.loads(result.stdout)


def publish(report, repository, sha, server_url, run_id, *, issue_number=JOURNAL_ISSUE):
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository):
        raise ValueError("Invalid repository")
    if not re.fullmatch(r"[0-9a-f]{40}", sha) or not re.fullmatch(r"[0-9]+", run_id):
        raise ValueError("Invalid commit or run ID")
    result = report_field(report, "RESULT")
    if result not in {"NO_FINDINGS", "DATA_UNAVAILABLE"}:
        raise ValueError("Missing publishable result")
    if (report_field(report, "ISSUE", ignore_case=True) or "").lower() != "none":
        raise ValueError("Missing ISSUE: none")
    if len(report) > 50000:
        raise ValueError("Report too large")

    reason = report_field(report, "REASON") or ""
    if result == "DATA_UNAVAILABLE" and not reason:
        raise ValueError("Missing reason for unavailable data")
    if result == "NO_FINDINGS":
        marker = f"<!-- audit-no-findings:{sha} -->"
        heading = "Аудит: подтверждённых находок нет"
    else:
        reason_hash = hashlib.sha256(reason.encode("utf-8")).hexdigest()
        marker = f"<!-- audit-data-unavailable:{sha}:{reason_hash} -->"
        heading = "Аудит: DATA_UNAVAILABLE — данных недостаточно для вывода"
    endpoint = f"repos/{repository}/issues/{issue_number}/comments"
    pages = gh(endpoint, "--paginate", "--slurp")
    if not isinstance(pages, list) or not all(isinstance(page, list) for page in pages):
        raise ValueError("Unexpected GitHub comments response")
    for page in pages:
        for comment in page:
            if comment.get("user", {}).get("login") == "github-actions[bot]" and marker in (comment.get("body") or ""):
                return "existing"

    run_url = f"{server_url}/{repository}/actions/runs/{run_id}"
    body = (
        f"{marker}\n## {heading}\n\n"
        f"Проект: {repository}\n\nКоммит: `{sha}`\n\n[Запуск]({run_url})\n\n"
        f"### Отчёт агента\n\n{report.strip()}\n"
    )
    gh(endpoint, "--method", "POST", "--input", "-", payload={"body": body})
    return "created"


def main():
    report = Path(os.environ["RUNNER_TEMP"], "audit", "audit-report.md").read_text(encoding="utf-8")
    # Other results have their own issue and do not belong in this journal.
    if report_field(report, "RESULT") not in {"NO_FINDINGS", "DATA_UNAVAILABLE"}:
        print("No journal result to publish")
        return
    validation = json.loads(
        Path(os.environ["RUNNER_TEMP"], "audit", "audit-validation.json").read_text(encoding="utf-8")
    )
    if validation.get("result") != report_field(report, "RESULT"):
        raise ValueError("Report does not match validated result")
    repository = os.environ["GITHUB_REPOSITORY"]
    result = publish(
        report,
        repository,
        os.environ["GITHUB_SHA"],
        os.environ["GITHUB_SERVER_URL"],
        os.environ["GITHUB_RUN_ID"],
        issue_number=journal_number(repository, os.environ.get("AUDIT_JOURNAL_ISSUE", "")),
    )
    print(f"Audit journal: {result}")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, OSError, subprocess.CalledProcessError) as exc:
        print(f"Cannot publish audit result: {exc}", file=sys.stderr)
        sys.exit(1)
