import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = REPO_ROOT / ".opencode" / "bin" / "issue-ops"


def run_issue_ops(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", str(SCRIPT), *args],
        capture_output=True,
        text=True,
        check=False,
        timeout=10,
    )


def test_script_exists():
    assert SCRIPT.is_file(), "the CI agents call .opencode/bin/issue-ops"


def test_no_arguments_prints_usage():
    result = run_issue_ops()
    assert result.returncode == 64
    assert "usage: issue-ops" in result.stderr


def test_unknown_command_is_rejected():
    result = run_issue_ops("delete", "7")
    assert result.returncode == 64


@pytest.mark.parametrize(
    "args",
    [
        ("label", "7", "ready-for-agent"),
        ("label", "7", "wontfix --body hacked"),
        ("label", "abc", "bug"),
        ("label", "7"),
        ("sub", "7", "8", "9"),
        ("sub", "7", "eight"),
        ("blocked-by", "7", "-1"),
        ("id", "7", "--jq", ".title"),
    ],
)
def test_invalid_arguments_are_rejected_without_calling_gh(args):
    # Every rejected call must fail before gh is invoked, so no token is needed.
    result = run_issue_ops(*args)
    assert result.returncode == 64
    assert result.stdout == ""


def test_ready_for_agent_cannot_be_applied_by_triage():
    restricted = run_issue_ops("label", "7", "ready-for-agent")
    assert restricted.returncode == 64
    assert "label not allowed" in restricted.stderr
