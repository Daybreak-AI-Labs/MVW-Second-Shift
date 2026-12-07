"""The workspace Copilot can find only exact approvals the caller can open."""
from __future__ import annotations

import json

import pytest

from maverick import record_documents
from maverick_dashboard import ui_visibility
from maverick_dashboard._shared import _world
from tests.new import signin_kit

LOOKUP = "/api/v1/workspace-copilot/approval"


@pytest.fixture(scope="module")
def signing_key():
    return signin_kit.new_key()


@pytest.fixture
def person(tmp_path, monkeypatch, request, signing_key):
    from maverick_dashboard.app import app

    stop = signin_kit.start(tmp_path, monkeypatch, request, signing_key)
    try:
        yield lambda role: signin_kit.client_for(app, signing_key, role)
    finally:
        stop()


def _governance(action="send_contract", **fields):
    return _world().create_approval(
        f"external:helpdesk:{action}",
        provenance="external_agents",
        requested_by="agent:helpdesk",
        **fields,
    )


def _lookup(client, approval_id):
    return client.get(LOOKUP, params={"approval_id": approval_id})


def test_exact_pending_card_matches_the_native_queue(person):
    first = _governance(scope="A record with the same action", risk="high")
    wanted = _governance(scope="The intended vendor contract", risk="high", detail="Unprojected card detail")
    approver = person("approver")
    response = _lookup(approver, wanted)
    assert response.status_code == 200, response.text
    assert response.headers["Cache-Control"] == "private, no-store"
    assert response.json() == {
        "id": wanted,
        "label": "Send contract",
        "href": f"/approvals#approval-{wanted}",
        "risk": "high",
        "target": "The intended vendor contract",
    }
    queue = approver.get("/approvals")
    assert f'id="approval-{wanted}"' in queue.text
    assert _lookup(approver, first).json()["target"] == "A record with the same action"
    assert "Unprojected card detail" not in response.text
    assert _world().get_approval(wanted).status == "pending"


def test_wrong_role_and_hidden_approvals_page_are_refused(person):
    approval_id = _governance()
    viewer = person("viewer")
    assert viewer.get("/approvals").status_code == 403
    assert _lookup(viewer, approval_id).status_code == 403
    record_documents.at(ui_visibility.store_path()).write_text(
        json.dumps({"/approvals": {"approver": False}}),
    )
    approver = person("approver")
    assert approver.get("/approvals").status_code == 403
    assert _lookup(approver, approval_id).status_code == 403


def test_private_and_decided_approvals_are_absent_from_lookup(person):
    world = _world()
    mine = world.create_approval("check_my_record", requested_by="user:approver")
    private = world.create_approval("check_private_record", requested_by="user:operator")
    to_decide = _governance()
    approver = person("approver")
    assert _lookup(approver, mine).json()["id"] == mine
    missing = _lookup(approver, 2147483647)
    assert missing.status_code == 404
    inaccessible = _lookup(approver, private)
    assert inaccessible.status_code == 404
    assert inaccessible.json() == missing.json()
    assert f'id="approval-{private}"' not in approver.get("/approvals").text
    denied = approver.post(f"/api/v1/approvals/{to_decide}/deny", json={})
    assert denied.status_code == 204, denied.text
    assert _lookup(approver, to_decide).status_code == 404


def test_malformed_identifiers_are_never_echoed(person):
    approver = person("approver")
    assert approver.get(LOOKUP).status_code == 422
    assert approver.get(LOOKUP, params=[("approval_id", "1"), ("approval_id", "2")]).status_code == 422
    for value in ("01", "0", "-2", "+3", " 4 ", "٥", "2147483648", "secret-value-not-an-id", "9" * 100):
        response = _lookup(approver, value)
        assert response.status_code == 422, (value, response.text)
        assert response.json() == {"detail": "Enter one exact approval ID from Approvals."}


def test_corrupt_visibility_returns_an_unavailable_error(person):
    approval_id = _governance()
    record_documents.at(ui_visibility.store_path()).write_text("{corrupt rules")
    response = _lookup(person("approver"), approval_id)
    assert response.status_code == 503
    assert response.json() == {"detail": "Page permissions could not be read. Try again."}


def test_unreadable_record_fails_closed_without_raw_error(person, monkeypatch):
    approval_id = _governance()
    world = _world()

    def unreadable(*args, **kwargs):
        raise OSError("Internal approval-store failure with private content")

    with monkeypatch.context() as m:
        m.setattr(type(world), "get_approval", unreadable)
        response = _lookup(person("approver"), approval_id)
        assert response.status_code == 503, response.text
        assert response.json() == {"detail": "The approval could not be read. Try again."}
    assert _lookup(person("approver"), approval_id).status_code == 200


def test_summary_redacts_before_humanizing_and_does_not_echo_unknown_risk(person):
    example_key = "sk-proj-" + "example-key-used-only-in-tests"
    created = _governance(f"send_{example_key}", scope=f"Payroll {example_key}", risk=example_key)
    response = _lookup(person("approver"), created)
    assert response.status_code == 200, response.text
    assert "example" not in response.text and example_key not in response.text
    assert set(response.json()) == {"id", "label", "href", "target"}
    assert response.json()["target"].startswith("Payroll ")


def test_approval_target_uses_the_native_card_label_without_returning_its_details(person):
    from maverick.approval_cards import encode_operation_approval_detail

    action = "external:helpdesk:send_contract"
    detail = encode_operation_approval_detail(
        action=action, summary="Review the request",
        target_label="The supplier contract", target={}, parameters={},
        actor="agent:helpdesk", role="external_agent_operator",
        parameter_summary=["Never expose the detailed review in the lookup"],
        known_effects=["Read one record"], unresolved_assumptions=["None declared"],
        before="Waiting", after="Decided", irreversible=False,
    )
    approval_id = _governance(scope="External system", detail=detail)
    response = _lookup(person("approver"), approval_id)
    assert response.status_code == 200, response.text
    assert response.json()["target"] == "The supplier contract"
    assert "Never expose" not in response.text
