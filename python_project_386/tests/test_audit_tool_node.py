import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def test_audit_tool_behaviour():
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js is required for audit tool tests")
    subprocess.run([node, "--test", ".opencode/tests/audit-tool.test.mjs"], cwd=ROOT, check=True)
