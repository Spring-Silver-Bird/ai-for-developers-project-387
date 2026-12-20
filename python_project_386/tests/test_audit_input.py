import json
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / ".github/scripts/collect-audit-input.py"
FILES = (
    "contract/calendar/booking.tsp",
    "python_project_386/python_project_386/calendar_store.py",
    "python_project_386/tests/test_calendar.py",
    "python_project_386/tests/test_contract.py",
)


@pytest.fixture
def repository(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    for path in FILES:
        file = repo / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text("first line\nevent_type_id evidence\n", encoding="utf-8")
    return repo


def commit(repo):
    subprocess.run(["git", "-C", str(repo), "add", "."], check=True)
    subprocess.run(
        [
            "git",
            "-C",
            str(repo),
            "-c",
            "user.name=Audit Test",
            "-c",
            "user.email=audit@example.invalid",
            "commit",
            "-qm",
            "fixture",
        ],
        check=True,
    )
    return subprocess.check_output(["git", "-C", str(repo), "rev-parse", "HEAD"], text=True).strip()


def collect(repo, sha, output):
    subprocess.run(["python3", str(SCRIPT), "--repo", str(repo), "--sha", sha, "--output", str(output)], check=True)
    return json.loads((output / "audit-input-status.json").read_text(encoding="utf-8"))


def test_complete_input_is_collected_from_commit(repository, tmp_path):
    sha = commit(repository)
    (repository / FILES[0]).write_text("uncommitted change", encoding="utf-8")
    output = tmp_path / "out"
    result = collect(repository, sha, output)
    assert result == {"status": "AVAILABLE", "reason": ""}
    report = (output / "audit-input.txt").read_text(encoding="utf-8")
    assert "event_type_id evidence" in report
    assert "uncommitted change" not in report
    assert all(path in report for path in FILES)


@pytest.mark.parametrize("missing_content", [None, "no relevant data\n"])
def test_missing_or_incomplete_source_is_unavailable(repository, tmp_path, missing_content):
    target = repository / FILES[0]
    if missing_content is None:
        target.unlink()
    else:
        target.write_text(missing_content, encoding="utf-8")
    result = collect(repository, commit(repository), tmp_path / "out")
    assert result["status"] == "DATA_UNAVAILABLE"
    assert FILES[0] in result["reason"]
