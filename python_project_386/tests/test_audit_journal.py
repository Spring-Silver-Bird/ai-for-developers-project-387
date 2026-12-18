import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / ".github/scripts/publish-audit-no-findings.py"
spec = importlib.util.spec_from_file_location("audit_journal", SCRIPT)
journal = importlib.util.module_from_spec(spec)
spec.loader.exec_module(journal)

SHA = "a" * 40
REPORT = "# Audit report\nRESULT: NO_FINDINGS\nISSUE: none\n## Scope\nBooking contract\n"


def test_publishes_no_findings_with_run_and_report(monkeypatch):
    calls = []

    def fake_gh(*args, payload=None):
        calls.append((args, payload))
        return [] if payload is None else {"id": 123}

    monkeypatch.setattr(journal, "gh", fake_gh)
    assert journal.publish(REPORT, "owner/repo", SHA, "https://github.com", "42") == "created"
    assert len(calls) == 2
    body = calls[1][1]["body"]
    assert f"<!-- audit-no-findings:{SHA} -->" in body
    assert "https://github.com/owner/repo/actions/runs/42" in body
    assert REPORT.strip() in body


def test_repeat_does_not_comment(monkeypatch):
    marker = f"<!-- audit-no-findings:{SHA} -->"
    calls = []

    def fake_gh(*args, payload=None):
        calls.append(payload)
        return [[{"body": marker, "user": {"login": "github-actions[bot]"}}]]

    monkeypatch.setattr(journal, "gh", fake_gh)
    assert journal.publish(REPORT, "owner/repo", SHA, "https://github.com", "43") == "existing"
    assert calls == [None]


@pytest.mark.parametrize("report", ["RESULT: FINDINGS\nISSUE: #1", "RESULT: NO_FINDINGS\nISSUE: #1", ""])
def test_invalid_reports_are_not_published(monkeypatch, report):
    def forbidden(*args, **kwargs):
        pytest.fail("GitHub must not be called")

    monkeypatch.setattr(journal, "gh", forbidden)
    with pytest.raises(ValueError):
        journal.publish(report, "owner/repo", SHA, "https://github.com", "42")


def test_non_bot_marker_does_not_suppress_result(monkeypatch):
    calls = []

    def fake_gh(*args, payload=None):
        calls.append(payload)
        if payload is None:
            return [[{"body": f"<!-- audit-no-findings:{SHA} -->", "user": {"login": "someone"}}]]
        return {"id": 1}

    monkeypatch.setattr(journal, "gh", fake_gh)
    assert journal.publish(REPORT, "owner/repo", SHA, "https://github.com", "42") == "created"
    assert len(calls) == 2
