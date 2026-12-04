"""Reviewed enrollment can resume after its trust and roster writes split."""
from __future__ import annotations

import json
import re
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from maverick import agent_trust, agent_watch, config, external_agents, outside_roster, record_documents, revocation
from maverick.audit import AuditRefused, EventKind
from maverick.audit.writer import AuditLog
from tests.new import signin_kit
from tests.new.test_workspace_copilot_discovery import FIRST, LOOKUP, ROSTER, SECOND, WATCH_ON, _save_found, _SavedFoundry

ENROLL = "/api/v1/external-agents"
AGENT_LOOKUP = "/api/v1/workspace-copilot/agent"
AGENT = "reviewed-invoice-agent"
ENROLLMENT = "0123456789abcdef" * 2
ORIGIN = "http://127.0.0.1"


@pytest.fixture(scope="module")
def signing_key():
    return signin_kit.new_key()


@pytest.fixture
def person(tmp_path, monkeypatch, request, signing_key):
    from maverick_dashboard import rbac
    from maverick_dashboard.app import app

    stop = signin_kit.start(tmp_path, monkeypatch, request, signing_key)
    try:
        signin_kit.configure(tmp_path, WATCH_ON)
        agent_watch._load_watchers()
        monkeypatch.setitem(agent_watch._FACTORIES, "foundry", _SavedFoundry)
        _save_found(FIRST, SECOND)
        record_documents.at(rbac.store_path()).write_text(json.dumps({
            **{f"user:{role}": role for role in signin_kit.ROLES},
            "user:other-admin": "admin",
        }))

        def client(name):
            return TestClient(app, base_url=ORIGIN, headers={
                "Origin": ORIGIN, "Authorization": f"Bearer {signin_kit.mint(signing_key, name)}",
            }, raise_server_exceptions=False)

        yield client
    finally:
        stop()


def _body(*, agent_id=AGENT, reference=FIRST, enrollment_id=ENROLLMENT):
    discovery, = (entry for entry in agent_watch.unenrolled() if entry["external_ref"] == reference)
    return {"id": agent_id, "platform": "foundry", "external_ref": reference,
            "enrollment_id": enrollment_id, "discovery_revision": outside_roster.discovery_revision(discovery),
            "description": "Private enrollment detail", "owner": "fixture-owner@example.test",
            "department": "Operations", "starter": "internal_helper"}


def _recover(client, *, agent_id=AGENT, enrollment_id=ENROLLMENT):
    return client.post(f"{ENROLL}/{agent_id}/enrollment/recover", json={"enrollment_id": enrollment_id})


def _assert_receipt(response, status):
    assert response.status_code == (202 if status == "pending" else 200), response.text
    assert response.headers["Cache-Control"] == "private, no-store"
    assert response.json() == {"id": AGENT, "platform": "foundry", "external_ref": FIRST,
                               "enrollment_id": ENROLLMENT, "status": status}


def _assert_created(response):
    assert response.status_code == 201, response.text
    result = response.json()
    assert {key: result[key] for key in ("id", "platform", "external_ref", "enrollment_id")} == {
        "id": AGENT, "platform": "foundry", "external_ref": FIRST, "enrollment_id": ENROLLMENT,
    }


def _enrollment_page_data(client):
    response = client.get(ROSTER)
    assert response.status_code == 200
    data = re.search(r'id="xa-enrollment-data"[^>]*>(.*?)</script>', response.text, re.S)
    assert data
    return json.loads(data[1])


def _reopen_records():
    record_documents._reset_for_tests()
    config.reset_config_cache()
    revocation.reset_shared()


def _enrollment_audit_rows(tmp_path):
    rows = [json.loads(line) for path in (tmp_path / "audit").glob("*.ndjson")
            for line in path.read_text().splitlines()]
    return [row for row in rows if row.get("kind") == EventKind.EXTERNAL_AGENT_ENROLLED
            and row.get("external_agent") == AGENT]


def _unavailable_sidecar(_entries):
    raise OSError("Synthetic private reviewed enrollment write failure")


@pytest.mark.parametrize("backend", ["sqlite", "postgres"])
def test_split_save_leaves_no_effective_trust_and_recovers_after_reopening_store(request, backend, monkeypatch):
    if backend == "postgres":
        request.getfixturevalue("records_in_postgres")
    person = request.getfixturevalue("person")
    body = _body()
    with monkeypatch.context() as fail:
        fail.setattr(external_agents, "_save_sidecar", _unavailable_sidecar)
        accepted = person("admin").post(ENROLL, json=body)
        _assert_receipt(accepted, "pending")
        assert agent_trust.lookup(AGENT) is None
        assert external_agents.roster() == []
        _assert_receipt(_recover(person("admin")), "pending")

    _reopen_records()
    admin = person("admin")
    changed = admin.post(ENROLL, json={**body, "owner": "different-owner@example.test"})
    assert changed.status_code == 409
    _assert_receipt(admin.post(ENROLL, json=body), "pending")
    assert agent_trust.lookup(AGENT) is None
    _assert_receipt(_recover(admin), "complete")
    assert agent_trust.lookup(AGENT).max_risk == "medium"
    row, = external_agents.roster()
    assert {key: row[key] for key in ("id", "platform", "external_ref", "owner", "starter", "approval_at")} == {
        "id": AGENT, "platform": "foundry", "external_ref": FIRST, "owner": "fixture-owner@example.test",
        "starter": "internal_helper", "approval_at": "high",
    }
    assert not row["credentials"]
    saved = external_agents._load_sidecar(strict=True)[AGENT]
    _assert_receipt(_recover(person("admin")), "complete")
    assert external_agents._load_sidecar(strict=True)[AGENT] == saved


def test_lost_acknowledgment_recovers_completed_enrollment_without_saving_again(person, monkeypatch):
    original = person("admin").post(ENROLL, json=_body())
    _assert_created(original)
    # Simulate a client that never read the successful reply, then a later
    # check that no longer lists the discovery that was already claimed.
    saved = external_agents._load_sidecar(strict=True)[AGENT]
    trust = agent_trust.lookup(AGENT)
    _save_found(SECOND)
    _reopen_records()

    def unexpected_write(_entries):
        pytest.fail("Reading a completed enrollment must not rewrite the roster.")

    monkeypatch.setattr(external_agents, "_save_sidecar", unexpected_write)
    _assert_receipt(_recover(person("admin")), "complete")
    assert external_agents._load_sidecar(strict=True)[AGENT] == saved
    assert agent_trust.lookup(AGENT) == trust


def test_recovery_requires_the_exact_requesting_admin_and_browser_origin(person, monkeypatch):
    admin = person("admin")
    other_admin = person("other-admin")
    with monkeypatch.context() as fail:
        fail.setattr(external_agents, "_save_sidecar", _unavailable_sidecar)
        pending = admin.post(ENROLL, json=_body())
        _assert_receipt(pending, "pending")

    own_data = _enrollment_page_data(admin)
    other_data = _enrollment_page_data(other_admin)
    assert own_data["pending_enrollments"] == [pending.json()]
    assert other_data["pending_enrollments"] == []
    assert own_data["receipt_scope"] != other_data["receipt_scope"]
    for client in (admin, other_admin):
        assert client.get(LOOKUP, params={"external_ref": FIRST}).status_code == 404

    missing = _recover(admin, agent_id="unknown-agent")
    assert missing.status_code == 404
    for response in (
        _recover(other_admin),
        _recover(admin, enrollment_id="a" * 32),
    ):
        assert response.status_code == 404
        assert response.json() == missing.json()
        assert FIRST not in response.text and ENROLLMENT not in response.text
    assert _recover(person("viewer")).status_code == 403
    assert _recover(person("approver")).status_code == 403

    from maverick_dashboard import oidc_login

    browser = TestClient(admin.app, base_url=ORIGIN, headers={"Origin": ORIGIN})
    cookie_source = SimpleNamespace(client=SimpleNamespace(host="127.0.0.1"), headers={"user-agent": "testclient"})
    browser.cookies.set(oidc_login.SESSION_COOKIE, oidc_login.mint_browser_session(
        cookie_source, sub="admin", secret=signin_kit.SESSION_SECRET, via="session", mfa=True, ttl=600,
    ))
    rejected = browser.post(f"{ENROLL}/{AGENT}/enrollment/recover", json={"enrollment_id": ENROLLMENT},
                            headers={"Origin": "https://elsewhere.test"})
    assert rejected.status_code == 403
    assert agent_trust.lookup(AGENT) is None and external_agents.roster() == []
    _assert_receipt(_recover(browser), "complete")


@pytest.mark.parametrize("backend", ["sqlite", "postgres"])
def test_pending_reference_cannot_be_enrolled_under_a_different_id_during_split(request, backend, monkeypatch):
    if backend == "postgres":
        request.getfixturevalue("records_in_postgres")
    person = request.getfixturevalue("person")
    winner = _body()
    contender = "same-discovery-another-id"
    other = _body(agent_id=contender, enrollment_id="a" * 32)
    writing = Event()
    started_other = Event()
    let_first_fail = Event()
    save = external_agents._save_sidecar
    enroll = external_agents.enroll

    def interrupted(entries):
        if AGENT in entries:
            writing.set()
            assert let_first_fail.wait(timeout=15)
            _unavailable_sidecar(entries)
        return save(entries)

    def observe_overlap(agent_id, *args, **kwargs):
        if agent_id == contender:
            started_other.set()
        return enroll(agent_id, *args, **kwargs)

    with monkeypatch.context() as fail:
        fail.setattr(external_agents, "_save_sidecar", interrupted)
        fail.setattr(external_agents, "enroll", observe_overlap)
        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(person("admin").post, ENROLL, json=winner)
            try:
                assert writing.wait(timeout=15)
                second = pool.submit(person("other-admin").post, ENROLL, json=other)
                assert started_other.wait(timeout=15)
            finally:
                let_first_fail.set()
            _assert_receipt(first.result(timeout=20), "pending")
            collision = second.result(timeout=20)
            assert collision.status_code == 409, collision.text
            assert ENROLLMENT not in collision.text

    assert agent_trust.lookup(AGENT) is None and agent_trust.lookup(contender) is None
    assert external_agents.roster() == []
    _assert_receipt(_recover(person("admin")), "complete")
    row, = external_agents.roster()
    assert (row["id"], row["external_ref"]) == (AGENT, FIRST)


def test_existing_unbound_trust_does_not_become_recoverable_or_get_overwritten(person):
    prior = agent_trust.put_agent({"id": AGENT, "direction": "inbound", "allow_tools": ["existing_tool"],
                                   "max_risk": "low"})
    admin = person("admin")
    rejected = admin.post(ENROLL, json=_body())
    assert rejected.status_code == 409
    assert _recover(admin).status_code == 404
    assert agent_trust.lookup(AGENT) == prior
    assert external_agents.roster() == []


def test_enrollment_ids_are_canonical_and_validation_never_echoes_input(person):
    admin = person("admin")
    body = _body()
    sentinel = "private enrollment input"
    for bad in (True, 1, sentinel, "0" * 31, "0" * 33, ENROLLMENT.upper(), {"value": sentinel}):
        for response in (admin.post(ENROLL, json={**body, "enrollment_id": bad}),
                         _recover(admin, enrollment_id=bad)):
            assert response.status_code == 422
            assert sentinel not in response.text
    unreviewed = {key: value for key, value in body.items() if key != "discovery_revision"}
    assert admin.post(ENROLL, json=unreviewed).status_code == 422
    assert agent_trust.lookup(AGENT) is None and external_agents.roster() == []


@pytest.mark.parametrize("append_first", [False, True], ids=["refused", "append-ack-lost"])
def test_enrollment_audit_is_required_before_activation_and_recovery_keeps_one_entry(
    person, tmp_path, monkeypatch, append_first,
):
    admin = person("admin")

    def interrupted(record):
        def failure(log, event):
            if event.kind == EventKind.EXTERNAL_AGENT_ENROLLED:
                if append_first:
                    assert record(log, event)
                raise AuditRefused("Synthetic private enrollment audit failure")
            return record(log, event)

        return failure

    with monkeypatch.context() as fail:
        fail.setattr(AuditLog, "record", interrupted(AuditLog.record))
        fail.setattr(AuditLog, "record_strict_signed", interrupted(AuditLog.record_strict_signed))
        _assert_receipt(admin.post(ENROLL, json=_body()), "pending")
        assert agent_trust.lookup(AGENT) is None
        assert external_agents._load_sidecar(strict=True)[AGENT]["external_ref"] == FIRST
        roster = admin.get(ENROLL)
        assert roster.status_code == 200, roster.text
        assert AGENT not in {row["id"] for row in roster.json()["agents"]}
        native = admin.get(ROSTER, params={"connect": AGENT})
        assert native.status_code == 200, native.text
        assert f'data-open-id="{AGENT}"' not in native.text
        assert f'data-xa-connect="{AGENT}"' not in native.text
        copilot = admin.get(AGENT_LOOKUP, params={"agent_id": AGENT})
        assert copilot.status_code == 404, copilot.text
        assert len(_enrollment_audit_rows(tmp_path)) == int(append_first)

    _reopen_records()
    _assert_receipt(_recover(person("admin")), "complete")
    assert agent_trust.lookup(AGENT) is not None
    copilot = admin.get(AGENT_LOOKUP, params={"agent_id": AGENT})
    assert copilot.status_code == 200, copilot.text
    assert copilot.json()["connect_href"] == f"{ROSTER}?connect={AGENT}"
    native = admin.get(ROSTER, params={"connect": AGENT})
    assert native.status_code == 200, native.text
    assert f'data-open-id="{AGENT}"' in native.text
    _assert_receipt(_recover(person("admin")), "complete")
    audit_row, = _enrollment_audit_rows(tmp_path)
    assert audit_row["hash"] and audit_row["sig"]


def test_lost_activation_acknowledgment_keeps_exact_active_enrollment(person, tmp_path, monkeypatch):
    finalize = agent_trust.complete_discovery_enrollment
    completed = []

    def acknowledgment_lost(*args, **kwargs):
        result = finalize(*args, **kwargs)
        completed.append(result)
        raise OSError("Synthetic private activation acknowledgment failure")

    with monkeypatch.context() as fail:
        fail.setattr(agent_trust, "complete_discovery_enrollment", acknowledgment_lost)
        initial = person("admin").post(ENROLL, json=_body())
    assert completed
    if initial.status_code == 202:
        _assert_receipt(initial, "pending")
    else:
        _assert_created(initial)
    trust = agent_trust.lookup(AGENT)
    assert trust is not None
    saved = external_agents._load_sidecar(strict=True)[AGENT]
    _reopen_records()
    _assert_receipt(_recover(person("admin")), "complete")
    assert agent_trust.lookup(AGENT) == trust
    assert external_agents._load_sidecar(strict=True)[AGENT] == saved
    assert len(_enrollment_audit_rows(tmp_path)) == 1
