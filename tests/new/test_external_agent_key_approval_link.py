"""A pending key request opens its existing one-card native review."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from maverick.approval_cards import decode_approval_detail
from maverick_dashboard._shared import _world
from tests.new.test_external_agent_credential_resume import _approve, _start, _status
from tests.new.test_external_agent_credential_resume import person as person
from tests.new.test_external_agent_credential_resume import signing_key as signing_key
from tests.new.test_native_exact_approval_review import article, assert_exact_privacy


def test_controller_links_only_a_validated_pending_credential_approval():
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js is not installed")
    suite = Path(__file__).with_name("external_agent_key_approval_link.cjs")
    result = subprocess.run([node, "--test", str(suite)], check=False, capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, result.stdout + result.stderr


def test_exact_key_approval_card_matches_queue_without_loading_it(person, monkeypatch):
    administrator, approver = person("admin"), person("approver")
    wanted = _start(administrator)
    neighbor = _start(administrator, agent_id="billing")
    url = f"/approvals?review={wanted}#approval-{wanted}"
    world = _world()
    bound = decode_approval_detail(world.get_approval(wanted).detail)
    full = approver.get(f"/approvals#approval-{wanted}")
    assert full.status_code == 200 and f'id="approval-{neighbor}"' in full.text
    before = article(full, wanted)
    assert f'data-binding="{bound["binding_sha256"]}"' in before

    def unexpected_queue():
        pytest.fail("Opening one key approval must not load the whole queue.")

    monkeypatch.setattr(world, "pending_approvals", unexpected_queue)
    assert_exact_privacy(person("viewer").get(url), 403)
    review = approver.get(url)
    assert_exact_privacy(review, 200)
    assert article(review, wanted) == before
    assert f'id="approval-{neighbor}"' not in review.text
    assert 'href="/approvals">See all waiting approvals' in review.text
    assert _status(administrator, wanted).json()["status"] == "pending"
    _approve(approver, wanted)
    assert _status(administrator, wanted).json()["status"] == "approved"
    stale = approver.get(url)
    assert_exact_privacy(stale, 404)
    assert "This approval is not available to review." in stale.text
    assert _status(administrator, neighbor, agent_id="billing").json()["status"] == "pending"
