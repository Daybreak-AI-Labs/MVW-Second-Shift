"""A browser checks and resumes one enrolled agent's exact credential approval."""
from __future__ import annotations

import json

import pytest

from maverick import external_agents, record_documents
from maverick.agent_trust import agent_for_token
from maverick.approval_cards import decode_approval_detail
from maverick_dashboard._shared import _world
from tests.new import signin_kit


@pytest.fixture(scope="module")
def signing_key():
    return signin_kit.new_key()


@pytest.fixture
def person(tmp_path, monkeypatch, request, signing_key):
    from maverick_dashboard import rbac
    from maverick_dashboard.app import app

    stop = signin_kit.start(tmp_path, monkeypatch, request, signing_key)
    try:
        signin_kit.configure(tmp_path, "[external_agents]\nmint_approval = true\n")
        record_documents.at(rbac.store_path()).write_text(json.dumps({
            **{f"user:{role}": role for role in signin_kit.ROLES}, "user:other-admin": "admin",
        }))
        external_agents.enroll("helpdesk", "custom")
        external_agents.enroll("billing", "custom")
        yield lambda name: signin_kit.client_for(app, signing_key, name)
    finally:
        stop()


def _url(agent_id):
    return f"/api/v1/external-agents/{agent_id}/credentials"


def _start(client, *, agent_id="helpdesk", surface="rest"):
    response = client.post(_url(agent_id), json={"surface": surface})
    assert response.status_code == 409, response.text
    assert response.headers["Cache-Control"] == "private, no-store"
    assert response.json()["status"] == "approval_required"
    assert "token" not in response.json()
    return response.json()["approval_id"]


def _status(client, approval_id, *, agent_id="helpdesk", surface="rest"):
    return client.get(_url(agent_id) + "/approval", params={"surface": surface, "approval_id": approval_id})


def _approve(client, approval_id):
    approval = _world().get_approval(approval_id)
    response = client.post(f"/api/v1/approvals/{approval_id}/approve", json={"acknowledged": True},
                           headers={"X-Second-Shift-Approval-Binding": decode_approval_detail(approval.detail)["binding_sha256"]})
    assert response.status_code == 204, response.text
    assert response.headers["X-Second-Shift-Approval-State"] == "approved"


def _finish(client, approval_id, *, agent_id="helpdesk", surface="rest"):
    return client.post(_url(agent_id), json={"surface": surface, "approval_id": approval_id})


@pytest.mark.parametrize("backend", ["sqlite", "postgres"])
def test_mint_status_is_exact_and_resume_rotates_once(request, backend, tmp_path):
    if backend == "postgres":
        request.getfixturevalue("records_in_postgres")
    person = request.getfixturevalue("person")
    admin = person("admin")
    signin_kit.configure(tmp_path, "[external_agents]\nmint_approval = false\n")
    seed = admin.post(_url("helpdesk"), json={"surface": "rest"})
    assert seed.status_code == 200, seed.text
    old = seed.json()["token"]
    signin_kit.configure(tmp_path, "[external_agents]\nmint_approval = true\n")
    approval_id = _start(admin)
    expected = {"id": "helpdesk", "surface": "rest", "approval_id": approval_id}
    pending = _status(admin, approval_id)
    assert pending.status_code == 200, pending.text
    assert pending.headers["Cache-Control"] == "private, no-store"
    assert pending.json() == {**expected, "status": "pending"}
    assert agent_for_token(old, "rest").id == "helpdesk"

    _approve(person("approver"), approval_id)
    # A new browser/client reads the original record without minting anything.
    resumed = person("admin")
    assert _status(resumed, approval_id).json() == {**expected, "status": "approved"}
    assert agent_for_token(old, "rest").id == "helpdesk"
    minted = _finish(resumed, approval_id)
    assert minted.status_code == 200, minted.text
    assert minted.headers["Cache-Control"] == "private, no-store"
    token = minted.json()["token"]
    assert token != old and agent_for_token(old, "rest") is None
    assert agent_for_token(token, "rest").id == "helpdesk"
    spent = _status(person("admin"), approval_id)
    assert spent.status_code == 409, spent.text
    assert token not in spent.text and "token" not in spent.json()
    assert _finish(resumed, approval_id).status_code == 409
    assert agent_for_token(token, "rest").id == "helpdesk"


def test_mint_status_keeps_role_actor_agent_and_surface_bound(person):
    admin = person("admin")
    approval_id = _start(admin)
    missing = _status(admin, 2_147_483_647)
    assert missing.status_code == 404, missing.text
    mismatches = [
        _status(person("other-admin"), approval_id),
        _status(admin, approval_id, agent_id="billing"),
        _status(admin, approval_id, surface="mcp"),
    ]
    assert all(response.status_code == 404 and response.json() == missing.json() for response in mismatches)
    assert _status(person("approver"), approval_id).status_code == 403
    assert _status(person("viewer"), approval_id).status_code == 403


def test_explicit_resume_does_not_skip_approval_when_mint_policy_turns_off(person, tmp_path):
    admin = person("admin")
    approval_id = _start(admin)
    signin_kit.configure(tmp_path, "[external_agents]\nmint_approval = false\n")
    pending = _finish(admin, approval_id)
    assert pending.status_code in {400, 409} and "token" not in pending.json(), pending.text

    _approve(person("approver"), approval_id)
    minted = _finish(admin, approval_id)
    assert minted.status_code == 200, minted.text
    token = minted.json()["token"]
    repeated = _finish(admin, approval_id)
    assert repeated.status_code == 409, repeated.text
    assert agent_for_token(token, "rest").id == "helpdesk"


@pytest.mark.parametrize("approval_value", [True, "1", 0, -1, 2_147_483_648, "private input for validation"])
def test_resume_requires_exact_positive_integer_without_echoing_input(person, approval_value):
    admin = person("admin")
    approval_id = _start(admin)
    _approve(person("approver"), approval_id)
    response = _finish(admin, approval_value)
    assert response.status_code == 422, response.status_code
    assert "private input for validation" not in response.text
    assert "token" not in response.json()
    assert _status(admin, approval_id).json()["status"] == "approved"


def test_exact_enrollment_replacement_invalidates_existing_mint_approval(person, monkeypatch):
    admin = person("admin")
    approval_id = _start(admin)
    _approve(person("approver"), approval_id)
    original_timestamp = external_agents._load_sidecar(strict=True)["helpdesk"]["enrolled_at"]
    assert external_agents.unenroll("helpdesk")
    with monkeypatch.context() as frozen_clock:
        frozen_clock.setattr(external_agents.time, "time", lambda: original_timestamp)
        external_agents.enroll("helpdesk", "custom")
    assert external_agents._load_sidecar(strict=True)["helpdesk"]["enrolled_at"] == original_timestamp
    response = _status(admin, approval_id)
    assert response.status_code == 409 and "token" not in response.json(), response.text
    refused = _finish(admin, approval_id)
    assert refused.status_code == 409 and "token" not in refused.json(), refused.text


def test_mint_status_refuses_unreadable_enrollment_without_echoing_it(person, monkeypatch):
    admin = person("admin")
    approval_id = _start(admin)

    def broken(**kwargs):
        raise external_agents.ExternalAgentsDependencyError("private enrollment data")

    monkeypatch.setattr(external_agents, "_load_sidecar", broken)
    response = _status(admin, approval_id)
    assert response.status_code == 503, response.text
    assert "private enrollment data" not in response.text
