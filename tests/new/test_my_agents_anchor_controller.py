"""Verify native My agents fragment focus without a browser or service."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest


def test_my_agents_anchor_controller():
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js is not installed")
    suite = Path(__file__).with_name("my_agents_anchor.cjs")
    result = subprocess.run([node, "--test", str(suite)], check=False, capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, result.stdout + result.stderr
