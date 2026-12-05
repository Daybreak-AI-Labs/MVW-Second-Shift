"""Expiry delivery is bounded, independent of the stop, and restart-safe."""
from __future__ import annotations

import asyncio
import threading
from dataclasses import dataclass
from types import SimpleNamespace

import pytest

from maverick import audit, live_run_expiry, paths
from maverick_dashboard import app as dashboard


@dataclass(frozen=True)
class _Expiry:
    goal_id: int
    event_id: int
    agent_id: str
    occurred_at: float
    signing_required: bool


@pytest.mark.parametrize(("stored", "configured", "unreadable", "required"), [
    (False, False, False, False),
    (True, False, False, True),
    (False, True, False, True),
    (False, False, True, True),
])
def test_signing_choice_keeps_required_or_unknown_state(monkeypatch, stored, configured, unreadable, required):
    from maverick import config
    from maverick.audit import writer

    monkeypatch.setattr(config, "load_config", lambda: {})
    monkeypatch.delenv("MAVERICK_AUDIT_SIGN", raising=False)
    monkeypatch.setattr(config, "config_source_errors", lambda *, include_tenant: unreadable)
    monkeypatch.setattr(audit, "default_audit_log", lambda: SimpleNamespace(live_expiry_signing_required=stored))
    monkeypatch.setattr(writer, "_resolve_signing", lambda explicit: configured)
    assert live_run_expiry.live_expiry_signing_required() is required


@pytest.mark.parametrize(("environment", "configuration", "required"), [
    ("false", {}, False),
    ("ambiguous", {}, True),
    (None, {"audit": {"sign": False}}, False),
    (None, {"audit": {"sign": []}}, True),
    (None, {"audit": "invalid section"}, True),
])
def test_unsigned_expiry_needs_an_unambiguous_switch(monkeypatch, environment, configuration, required):
    from maverick import config
    from maverick.audit import writer

    if environment is None:
        monkeypatch.delenv("MAVERICK_AUDIT_SIGN", raising=False)
    else:
        monkeypatch.setenv("MAVERICK_AUDIT_SIGN", environment)
    monkeypatch.setattr(config, "load_config", lambda: configuration)
    monkeypatch.setattr(config, "config_source_errors", lambda *, include_tenant: {})
    monkeypatch.setattr(audit, "default_audit_log", lambda: SimpleNamespace(live_expiry_signing_required=False))
    monkeypatch.setattr(writer, "_resolve_signing", lambda explicit: False)
    assert live_run_expiry.live_expiry_signing_required() is required


def test_drain_advances_past_refusals_without_acknowledging_them(monkeypatch, caplog):
    first = _Expiry(11, 41, "expiry-first", 123456.25, False)
    second = _Expiry(12, 42, "expiry-second", 123456.50, True)
    third = _Expiry(13, 43, "expiry-third", 123456.75, False)
    calls, acknowledgments, promotions = [], [], []

    class Store:
        def _pending_live_expiry_audits(self, *, after, limit):
            assert limit == 8
            if after is None:
                return [first, second], (12, "42")
            assert after == (12, "42")
            return [third], None

        def _require_live_expiry_audit_signing(self, receipt):
            promotions.append(receipt)
            return receipt == first  # the third intent changed before promotion

        def _ack_live_expiry_audit(self, receipt):
            acknowledgments.append(receipt)
            return True

    def write(kind, **fields):
        assert kind == "external_run_expiry_recorded"
        calls.append(fields)
        if fields["goal_id"] == first.goal_id:
            assert promotions == [first]  # Persist the stronger policy before any append.
            raise audit.AuditRefused("private signer diagnostic")
        return True

    monkeypatch.setattr(live_run_expiry, "live_expiry_signing_required", lambda: True)
    monkeypatch.setattr(audit, "audit_event", write)
    world = Store()
    cursor = live_run_expiry.drain_live_expiry_audits(world, after=None)
    assert cursor == (12, "42")
    assert live_run_expiry.drain_live_expiry_audits(world, after=cursor) is None
    assert promotions == [first, third]
    assert acknowledgments == [second]
    assert [(call["goal_id"], call["occurred_at"], call["_require_signed"]) for call in calls] == [
        (first.goal_id, first.occurred_at, True), (second.goal_id, second.occurred_at, True),
    ]
    assert "private signer diagnostic" not in caplog.text


def test_unconfirmed_delivery_reuses_exact_business_fields(monkeypatch):
    saved = _Expiry(19, 54, "expiry-retry", 123456.125, False)
    calls, acknowledgments = [], []

    class Store:
        def _pending_live_expiry_audits(self, *, after, limit):
            return [saved], None

        def _require_live_expiry_audit_signing(self, receipt):
            pytest.fail("Deliberately unsigned local policy must not be promoted")

        def _ack_live_expiry_audit(self, receipt):
            acknowledgments.append(receipt)
            return True

    def write(kind, **fields):
        calls.append((kind, fields))
        return len(calls) == 2

    monkeypatch.setattr(live_run_expiry, "live_expiry_signing_required", lambda: False)
    monkeypatch.setattr(audit, "audit_event", write)
    for count in range(2):
        assert live_run_expiry.drain_live_expiry_audits(Store(), after=None) is None
        assert acknowledgments == ([saved] if count else [])
    assert calls[0] == calls[1]
    kind, fields = calls[0]
    assert kind == "external_run_expiry_recorded"
    assert fields.keys() == {"agent", "goal_id", "external_agent", "live_expiry_event_id", "occurred_at", "_require_signed"}
    assert fields["occurred_at"] == saved.occurred_at
    assert len(fields["live_expiry_event_id"]) == 64
    assert fields["_require_signed"] is False


def test_drain_only_uses_installation_scope_even_when_expiry_and_gateway_are_off(monkeypatch):
    from maverick import external_agents

    checked = []
    monkeypatch.setenv("MAVERICK_TENANT", "installation")
    monkeypatch.setenv("MAVERICK_ORPHAN_RECLAIM_SECONDS", "0")
    monkeypatch.setattr(external_agents, "enabled", lambda: False)

    class Store:
        def _pending_live_expiry_audits(self, *, after, limit):
            checked.append((paths.current_tenant_id_strict(), after, limit))
            return [], None

    monkeypatch.setattr(dashboard, "_world", Store)
    request = paths.set_tenant("selected-in-browser")
    try:
        assert dashboard._drain_live_expiry_audits_once(None) is None
        assert paths.current_tenant_id_strict() == "selected-in-browser"
    finally:
        paths.reset_tenant(request)
    assert checked == [("installation", None, 8)]


@pytest.mark.asyncio
async def test_shutdown_waits_for_audit_but_it_does_not_park_the_expiry_sweep(monkeypatch):
    loop = asyncio.get_running_loop()
    entered, swept = asyncio.Event(), asyncio.Event()
    release = threading.Event()
    finished = []

    async def sleep(delay):
        if delay == 1.0:
            return
        await asyncio.Future()

    def deliver(cursor):
        assert cursor is None
        loop.call_soon_threadsafe(entered.set)
        assert release.wait(5)
        finished.append(True)
        return None

    def sweep():
        loop.call_soon_threadsafe(swept.set)
        return 15.0

    monkeypatch.setattr(dashboard, "_drain_live_expiry_audits_once", deliver)
    monkeypatch.setattr(dashboard, "_sweep_live_runs_once", sweep)
    monkeypatch.setattr(dashboard, "asyncio", SimpleNamespace(sleep=sleep, CancelledError=asyncio.CancelledError))
    worker = asyncio.create_task(dashboard._live_run_expiry_audit_loop())
    sweep_worker = None
    try:
        await asyncio.wait_for(entered.wait(), 1)
        sweep_worker = asyncio.create_task(dashboard._live_run_expiry_loop())
        await asyncio.wait_for(swept.wait(), 1)
        worker.cancel()
        await asyncio.sleep(0)
        assert not worker.done() and not finished
    finally:
        release.set()
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(worker, 1)
        if sweep_worker is not None:
            sweep_worker.cancel()
            with pytest.raises(asyncio.CancelledError):
                await asyncio.wait_for(sweep_worker, 1)
    assert finished == [True]
