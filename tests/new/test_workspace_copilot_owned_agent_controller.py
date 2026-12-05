"""Check Copilot's owned-agent navigation controller without a service."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest


def test_copilot_owned_agent_controller():
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js is not installed")
    suite = Path(__file__).with_name("workspace_copilot_owned_agent.cjs")
    result = subprocess.run([node, "--test", str(suite)], check=False, capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, result.stdout + result.stderr
