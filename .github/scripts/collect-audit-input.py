#!/usr/bin/env python3
"""Collect a bounded snapshot of tracked source data for the audit."""

import argparse
import json
import re
import subprocess
from pathlib import Path

FILES = (
    "contract/calendar/booking.tsp",
    "python_project_386/python_project_386/calendar_store.py",
    "python_project_386/tests/test_calendar.py",
    "python_project_386/tests/test_contract.py",
)
MAX_SOURCE_BYTES = 1_000_000


def collect(repo, sha):
    if not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise ValueError("Invalid commit SHA")
    output = ["Repository audit input: Call Calendar API", f"Commit: {sha}", "Source excerpts, not conclusions."]
    errors = []
    for path in FILES:
        ref = f"{sha}:{path}"
        size = subprocess.run(["git", "-C", str(repo), "cat-file", "-s", ref], capture_output=True, check=False)
        if size.returncode != 0:
            errors.append(f"Не удалось прочитать файл {path} в проверяемом коммите")
            continue
        try:
            size_bytes = int(size.stdout.strip())
        except ValueError:
            errors.append(f"Не удалось определить размер файла {path}")
            continue
        if size_bytes > MAX_SOURCE_BYTES:
            errors.append(f"Файл {path} превышает лимит размера")
            continue
        source = subprocess.run(["git", "-C", str(repo), "show", ref], capture_output=True, check=False)
        try:
            text = source.stdout.decode("utf-8") if source.returncode == 0 else None
        except UnicodeDecodeError:
            text = None
        if text is None:
            errors.append(f"Не удалось прочитать содержимое файла {path}")
            continue
        lines = [f"{path}:{index}:{line}" for index, line in enumerate(text.splitlines(), 1) if "event_type_id" in line]
        if not lines:
            errors.append(f"В файле {path} нет необходимых строк event_type_id")
            continue
        output.extend(["", f"--- {path}: event_type_id references ---", *lines])
    return "\n".join(output) + "\n", "; ".join(errors)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", required=True, type=Path)
    parser.add_argument("--sha", required=True)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    report, reason = collect(args.repo, args.sha)
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "audit-input.txt").write_text(report, encoding="utf-8")
    status = {"status": "DATA_UNAVAILABLE" if reason else "AVAILABLE", "reason": reason}
    (args.output / "audit-input-status.json").write_text(
        json.dumps(status, ensure_ascii=False) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
