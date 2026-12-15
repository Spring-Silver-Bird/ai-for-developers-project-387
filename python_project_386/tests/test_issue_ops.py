import os
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = REPO_ROOT / ".opencode" / "bin" / "issue-ops"
REPO = "Spring-Silver-Bird/ai-for-developers-project-387"


def run_issue_ops(*args: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", str(SCRIPT), *args],
        capture_output=True,
        text=True,
        check=False,
        timeout=10,
        env=env,
    )


@pytest.fixture
def gh_stub(tmp_path: Path) -> tuple[dict[str, str], Path]:
    """Put a fake `gh` on PATH that records its arguments and fakes database ids."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "gh.log"
    stub = bin_dir / "gh"
    stub.write_text(
        "#!/usr/bin/env bash\n"
        'printf "%s\\n" "$*" >> "$GH_STUB_LOG"\n'
        'case "$*" in\n'
        '  *"--jq .id"*) echo 4242 ;;\n'
        "esac\n",
        encoding="utf-8",
    )
    stub.chmod(0o755)
    env = dict(os.environ, PATH=f"{bin_dir}{os.pathsep}{os.environ['PATH']}", GH_STUB_LOG=str(log))
    return env, log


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
        ("label", "7", "ready-for-human"),
        ("label", "7", "wontfix"),
        ("label", "7", "bug --body hacked"),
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


def test_label_uses_a_single_issue_edit(gh_stub):
    env, log = gh_stub
    result = run_issue_ops("label", "7", "bug", env=env)

    assert result.returncode == 0, result.stderr
    assert log.read_text(encoding="utf-8").splitlines() == ["issue edit 7 --add-label bug"]


def test_sub_resolves_the_child_database_id(gh_stub):
    # The GitHub endpoint takes the child's database id, not its issue number.
    env, log = gh_stub
    result = run_issue_ops("sub", "7", "8", env=env)

    assert result.returncode == 0, result.stderr
    assert log.read_text(encoding="utf-8").splitlines() == [
        f"api repos/{REPO}/issues/8 --jq .id",
        f"api --method POST repos/{REPO}/issues/7/sub_issues -F sub_issue_id=4242",
    ]


def test_blocked_by_links_two_issues(gh_stub):
    env, log = gh_stub
    result = run_issue_ops("blocked-by", "9", "4242", env=env)

    assert result.returncode == 0, result.stderr
    assert log.read_text(encoding="utf-8").splitlines() == [
        f"api --method POST repos/{REPO}/issues/9/dependencies/blocked_by -F issue_id=4242",
    ]


def test_id_returns_the_database_id(gh_stub):
    env, log = gh_stub
    result = run_issue_ops("id", "8", env=env)

    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "4242"
    assert log.read_text(encoding="utf-8").splitlines() == [
        f"api repos/{REPO}/issues/8 --jq .id",
    ]
