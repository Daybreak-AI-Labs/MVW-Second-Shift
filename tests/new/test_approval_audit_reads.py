"""An audit append describes its event using one fresh approval snapshot."""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from maverick import audit, channel_approvals
from maverick.factory import release


@pytest.mark.parametrize("status, final_status", [("approved", "approved"), ("denied", "denied"), ("approved", None)])
def test_approval_outbox_delivery_uses_one_exact_read(monkeypatch, status, final_status):
    calls = []
    event = SimpleNamespace(
        delivered_at=None, event_id="test-approval-event", approval_id=21, status=status,
        decided_by="user:alex", created_at=13.0, final_status=final_status,
    )
    approval = SimpleNamespace(goal_id=12, requested_by="user:alex", action="browser.click", risk="medium")

    def get_approval(approval_id):
        calls.append(("read", approval_id))
        return approval

    def mark_delivered(event_id, *, effect_guard):
        calls.append(("mark", event_id))
        assert effect_guard is guard
        return True

    def guard():
        calls.append(("guard",))

    def write(kind, **fields):
        calls.append(("audit", fields["approval_event_id"]))
        assert kind == audit.EventKind.APPROVAL_DECISION
        assert fields["goal_id"] == approval.goal_id
        assert fields["approval_id"] == event.approval_id
        assert fields["status"] == status
        assert "browser click" in fields["summary"] and "medium risk" in fields["summary"]
        assert ("more approvers" in fields["summary"]) == (final_status is None)
        assert fields.get("self_approval", False) == (status == "approved")
        return True

    monkeypatch.setattr(audit, "audit_event", write)
    world = SimpleNamespace(get_approval=get_approval, mark_approval_audit_delivered=mark_delivered)
    assert channel_approvals.deliver_approval_audit_event(world, event, effect_guard=guard)
    assert calls == [("guard",), ("read", 21), ("audit", event.event_id), ("mark", event.event_id)]


def test_unavailable_approval_uses_generic_audit_details(monkeypatch):
    event = SimpleNamespace(
        delivered_at=None, event_id="pending-audit", approval_id=21, status="approved",
        decided_by="user:alex", created_at=13.0, final_status="approved",
    )

    def get_approval(approval_id):
        assert approval_id == 21
        raise RuntimeError("approval details unavailable")

    def write(kind, **fields):
        assert kind == audit.EventKind.APPROVAL_DECISION
        assert fields["approval_event_id"] == event.event_id
        assert fields["summary"] == "user:alex approved 'the reviewed action' (unrated risk)."
        assert "goal_id" not in fields
        assert "self_approval" not in fields
        return True

    monkeypatch.setattr(audit, "audit_event", write)
    world = SimpleNamespace(get_approval=get_approval, mark_approval_audit_delivered=lambda key: key == event.event_id)
    assert channel_approvals.deliver_approval_audit_event(world, event)


@pytest.mark.parametrize("provenance, settles", [("external_agents", []), ("factory_release", ["reviewed-agent"])])
def test_delivered_vote_uses_its_own_world_for_factory_dispatch(monkeypatch, provenance, settles):
    event = SimpleNamespace(approval_id=19, event_id="stable-vote", delivered_at=1.0)
    world = Mock()
    world.pending_approval_audit_events.return_value = []
    world.get_approval_audit_event.return_value = event
    world.get_approval.return_value = SimpleNamespace(
        action="factory_release:reviewed-agent:1", provenance=provenance,
    )
    settled = []
    monkeypatch.setattr(release, "_world", lambda: pytest.fail("A delivered vote must reuse its existing world."))
    monkeypatch.setattr(release, "settle", settled.append)

    assert channel_approvals.audit_approval_decision(world, event)
    world.get_approval.assert_called_once_with(event.approval_id)
    assert settled == settles


def test_factory_decision_callback_can_still_find_its_default_world(monkeypatch):
    def find(approval_id):
        assert approval_id == 19
        return SimpleNamespace(action="factory_release:reviewed-agent:1", provenance="factory_release")

    settled = []
    monkeypatch.setattr(release, "_world", lambda: SimpleNamespace(get_approval=find))
    monkeypatch.setattr(release, "settle", settled.append)
    release.on_decision(19)
    assert settled == ["reviewed-agent"]
