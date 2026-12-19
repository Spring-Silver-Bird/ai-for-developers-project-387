#!/usr/bin/env python3
"""Publish an unchanged no-findings result once per commit in the audit journal."""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

JOURNAL_ISSUE = 41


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


def publish(report, repository, sha, server_url, run_id):
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository):
        raise ValueError("Invalid repository")
    if not re.fullmatch(r"[0-9a-f]{40}", sha) or not re.fullmatch(r"[0-9]+", run_id):
        raise ValueError("Invalid commit or run ID")
    if report_field(report, "RESULT") != "NO_FINDINGS":
        raise ValueError("Missing NO_FINDINGS result")
    if (report_field(report, "ISSUE", ignore_case=True) or "").lower() != "none":
        raise ValueError("Missing ISSUE: none")
    if len(report) > 50000:
        raise ValueError("Report too large")

    marker = f"<!-- audit-no-findings:{sha} -->"
    endpoint = f"repos/{repository}/issues/{JOURNAL_ISSUE}/comments"
    pages = gh(endpoint, "--paginate", "--slurp")
    if not isinstance(pages, list) or not all(isinstance(page, list) for page in pages):
        raise ValueError("Unexpected GitHub comments response")
    for page in pages:
        for comment in page:
            if comment.get("user", {}).get("login") == "github-actions[bot]" and marker in (comment.get("body") or ""):
                return "existing"

    run_url = f"{server_url}/{repository}/actions/runs/{run_id}"
    body = (
        f"{marker}\n## Аудит: подтверждённых находок нет\n\n"
        f"Проект: {repository}\n\nКоммит: `{sha}`\n\n[Запуск]({run_url})\n\n"
        f"### Отчёт агента\n\n{report.strip()}\n"
    )
    gh(endpoint, "--method", "POST", "--input", "-", payload={"body": body})
    return "created"


def main():
    report = Path(os.environ["RUNNER_TEMP"], "audit", "audit-report.md").read_text(encoding="utf-8")
    # Publish only a validated no-findings result. Other results have their own issue.
    if report_field(report, "RESULT") != "NO_FINDINGS":
        print("No no-findings result to publish")
        return
    result = publish(
        report,
        os.environ["GITHUB_REPOSITORY"],
        os.environ["GITHUB_SHA"],
        os.environ["GITHUB_SERVER_URL"],
        os.environ["GITHUB_RUN_ID"],
    )
    print(f"Audit journal: {result}")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, OSError, subprocess.CalledProcessError) as exc:
        print(f"Cannot publish audit result: {exc}", file=sys.stderr)
        sys.exit(1)
