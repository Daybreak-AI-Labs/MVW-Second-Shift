"""Run the native emergency stop controller's offline interaction checks."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest


def test_the_native_emergency_stop_requires_confirmation_and_verified_status():
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js is not installed")
    suite = Path(__file__).with_name("native_halt_pill.cjs")
    result = subprocess.run([node, "--test", str(suite)], check=False, capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, result.stdout + result.stderr
