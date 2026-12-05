"""Run the native Agent controls stop-result checks without live traffic."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest


def test_native_agent_controls_reports_stop_state_separately_from_audit_receipt():
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js is not installed")
    suite = Path(__file__).with_name("native_halt_result.cjs")
    result = subprocess.run([node, "--test", str(suite)], check=False, capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, result.stdout + result.stderr
