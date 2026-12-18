#!/usr/bin/env bash
# Helpers for extracting and validating the audit agent's final report.
audit_report_result() {
  grep -m1 -E '^[[:space:]]*RESULT:' "$1" | sed -E 's/^[[:space:]]*RESULT:[[:space:]]*//; s/[[:space:]]*$//'
}

audit_report_has_issue() {
  grep -Eq '^[[:space:]]*ISSUE:[[:space:]]*(existing[[:space:]]+)?#[0-9]+[[:space:]]*$' "$1"
}
