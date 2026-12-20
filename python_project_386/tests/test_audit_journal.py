import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / ".github/scripts/publish-audit-no-findings.py"
spec = importlib.util.spec_from_file_location("audit_journal", SCRIPT)
journal = importlib.util.module_from_spec(spec)
spec.loader.exec_module(journal)

SHA = "a" * 40
REPORT = "# Audit report\nRESULT: NO_FINDINGS\nISSUE: none\n## Scope\nBooking contract\n"


def test_report_fields_accept_indentation():
    report = "  RESULT: NO_FINDINGS  \n\tISSUE: none \n"
    assert journal.report_field(report, "RESULT") == "NO_FINDINGS"
    assert journal.report_field(report, "ISSUE") == "none"


def test_issue_field_is_case_insensitive(monkeypatch):
    monkeypatch.setattr(journal, "gh", lambda *args, **kwargs: [])
    report = "RESULT: NO_FINDINGS\nissue: none\n"
    assert journal.publish(report, "owner/repo", SHA, "https://github.com", "42") == "created"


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


@pytest.mark.parametrize(
    "report",
    [
        "RESULT: FINDINGS\nISSUE: #1\n## Evidence\nRESULT: NO_FINDINGS\nISSUE: none\n",
        "RESULT: NO_FINDINGS\nISSUE: #1\n## Evidence\nISSUE: none\n",
    ],
)
def test_quoted_later_fields_do_not_override_first_fields(monkeypatch, report):
    def forbidden(*args, **kwargs):
        pytest.fail("GitHub must not be called")

    monkeypatch.setattr(journal, "gh", forbidden)
    with pytest.raises(ValueError):
        journal.publish(report, "owner/repo", SHA, "https://github.com", "42")


def test_main_does_not_publish_finding_with_quoted_no_findings(monkeypatch, tmp_path):
    audit = tmp_path / "audit"
    audit.mkdir()
    (audit / "audit-report.md").write_text(
        "RESULT: FINDINGS\nISSUE: #1\n## Evidence\nRESULT: NO_FINDINGS\nISSUE: none\n"
    )
    monkeypatch.setenv("RUNNER_TEMP", str(tmp_path))

    def forbidden(*args, **kwargs):
        pytest.fail("A finding must not be published as no findings")

    monkeypatch.setattr(journal, "publish", forbidden)
    journal.main()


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


def test_unavailable_data_is_published_without_claiming_no_findings(monkeypatch):
    calls = []

    def fake_gh(*args, payload=None):
        calls.append((args, payload))
        return [] if payload is None else {"id": 123}

    monkeypatch.setattr(journal, "gh", fake_gh)
    report = "RESULT: DATA_UNAVAILABLE\nISSUE: none\nREASON: missing source\n"
    assert journal.publish(report, "owner/repo", SHA, "https://github.com", "42") == "created"
    body = calls[1][1]["body"]
    assert "DATA_UNAVAILABLE" in body
    assert "missing source" in body
    assert "подтверждённых находок нет" not in body
    assert "https://github.com/owner/repo/actions/runs/42" in body


def test_unknown_repository_does_not_default_to_production_journal():
    with pytest.raises(ValueError):
        journal.journal_number("owner/sandbox", "")
    assert journal.journal_number("owner/sandbox", "7") == 7
    assert journal.journal_number("Spring-Silver-Bird/ai-for-developers-project-387", "") == 41


def test_identical_unavailable_result_is_not_repeated(monkeypatch):
    report = "RESULT: DATA_UNAVAILABLE\nISSUE: none\nREASON: missing source\n"
    calls = []

    def first_gh(*args, payload=None):
        calls.append(payload)
        return [] if payload is None else {"id": 123}

    monkeypatch.setattr(journal, "gh", first_gh)
    assert journal.publish(report, "owner/repo", SHA, "https://github.com", "42") == "created"
    marker = calls[-1]["body"].splitlines()[0]
    assert marker.startswith(f"<!-- audit-data-unavailable:{SHA}:")

    def second_gh(*args, payload=None):
        assert payload is None, "identical unavailable result must not be posted again"
        return [[{"body": marker, "user": {"login": "github-actions[bot]"}}]]

    monkeypatch.setattr(journal, "gh", second_gh)
    assert journal.publish(report, "owner/repo", SHA, "https://github.com", "43") == "existing"
