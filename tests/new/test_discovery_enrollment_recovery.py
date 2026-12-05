"""Reviewed enrollment can resume or refuse an edit to a replaced record."""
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


def _manual_body():
    return {"id": AGENT, "platform": "custom", "enrollment_mode": "manual", "enrollment_id": ENROLLMENT,
            "description": "Private manual review", "owner": "fixture-owner@example.test",
            "starter": "internal_helper", "allow_tools": ["lookup_invoice:low"],
            "max_risk": "low", "max_dollars": 23.5}


def _assert_receipt(response, status, *, manual=False):
    assert response.status_code == (202 if status == "pending" else 200), response.text
    assert response.headers["Cache-Control"] == "private, no-store"
    platform, reference = ("custom", "") if manual else ("foundry", FIRST)
    expected = {"id": AGENT, "platform": platform, "external_ref": reference,
                "enrollment_id": ENROLLMENT, "status": status}
    if manual:
        expected["enrollment_mode"] = "manual"
    assert response.json() == expected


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


def _existing_agent(**changes):
    return {"id": AGENT, "platform": "foundry", "external_ref": FIRST,
            "description": "Shared agent name", "owner": "edit-owner@example.test", **changes}


def _edit_lookup(client, agent_id=AGENT):
    return client.get(f"{ENROLL}/{agent_id}/enrollment-edit")


def _edit_revision(client, *, platform="foundry", reference=FIRST):
    reviewed = _edit_lookup(client)
    assert reviewed.status_code == 200, reviewed.text
    assert reviewed.headers["Cache-Control"] == "private, no-store"
    revision = reviewed.json().get("enrollment_edit_revision")
    assert isinstance(revision, str) and re.fullmatch(r"[0-9a-f]{64}", revision)
    assert reviewed.json() == {"id": AGENT, "platform": platform, "external_ref": reference,
                               "enrollment_edit_revision": revision}
    return revision


@pytest.mark.parametrize("backend", ["sqlite", "postgres"])
@pytest.mark.parametrize("replace", [False, True], ids=["removed", "same-id-replacement"])
def test_enrollment_edit_cannot_apply_to_a_removed_or_replaced_agent(request, backend, replace, tmp_path):
    if backend == "postgres":
        request.getfixturevalue("records_in_postgres")
    person = request.getfixturevalue("person")
    admin, other = person("admin"), person("other-admin")
    assert admin.post(ENROLL, json=_existing_agent()).status_code == 201
    old_revision = _edit_revision(admin)
    old_enrollment = external_agents._load_sidecar(strict=True)[AGENT]
    assert other.delete(f"{ENROLL}/{AGENT}").status_code == 204
    if replace:
        assert other.post(ENROLL, json=_existing_agent(owner="changed-owner@example.test",
                                                      max_risk="low")).status_code == 201
        sidecar = external_agents._load_sidecar(strict=True)
        assert sidecar[AGENT]["enrollment_generation"] != old_enrollment["enrollment_generation"]
        # Prove that the generation protects even when the exact ID, timestamp,
        # display description, platform and reference are indistinguishable.
        sidecar[AGENT]["enrolled_at"] = old_enrollment["enrolled_at"]
        external_agents._save_sidecar(sidecar)
    _reopen_records()
    original_trust = agent_trust.lookup(AGENT)
    original_sidecar = external_agents._load_sidecar(strict=True)
    original_audit = _enrollment_audit_rows(tmp_path)

    proposed = _existing_agent(max_risk="high", enrollment_edit_revision=old_revision)
    stale = admin.post(ENROLL, json=proposed)
    assert stale.status_code == 409, stale.text
    assert stale.headers["Cache-Control"] == "private, no-store"
    assert old_revision not in stale.text and "changed-owner" not in stale.text
    assert agent_trust.lookup(AGENT) == original_trust
    assert external_agents._load_sidecar(strict=True) == original_sidecar
    assert _enrollment_audit_rows(tmp_path) == original_audit
    if not replace:
        missing = _edit_lookup(admin)
        assert missing.status_code == 409 and missing.json() == stale.json()
        assert agent_trust.lookup(AGENT) is None
        return

    current_revision = _edit_revision(admin)
    assert current_revision != old_revision
    fresh_proposal = {**proposed, "enrollment_edit_revision": current_revision}
    assert admin.post(ENROLL, json=fresh_proposal).status_code == 201
    _reopen_records()
    assert agent_trust.lookup(AGENT).max_risk == "high"
    assert external_agents._load_sidecar(strict=True)[AGENT]["enrollment_generation"] == (
        original_sidecar[AGENT]["enrollment_generation"]
    )


def test_enrollment_edit_requires_current_actor_role_visibility_and_origin(person):
    from maverick_dashboard import oidc_login, ui_visibility

    admin, other, viewer = person("admin"), person("other-admin"), person("viewer")
    assert admin.post(ENROLL, json=_existing_agent(max_risk="low")).status_code == 201
    current = _edit_revision(admin)
    proposed = _existing_agent(max_risk="high", enrollment_edit_revision=current)
    assert _edit_lookup(viewer).status_code == 403
    assert viewer.post(ENROLL, json=proposed).status_code == 403
    assert _edit_revision(other) != current
    assert other.post(ENROLL, json=proposed).status_code == 409
    assert current not in admin.get(AGENT_LOOKUP, params={"agent_id": AGENT}).text

    browser = TestClient(admin.app, base_url=ORIGIN, headers={"Origin": ORIGIN})
    cookie_source = SimpleNamespace(client=SimpleNamespace(host="127.0.0.1"), headers={"user-agent": "testclient"})
    browser.cookies.set(oidc_login.SESSION_COOKIE, oidc_login.mint_browser_session(
        cookie_source, sub="admin", secret=signin_kit.SESSION_SECRET, via="session", mfa=True, ttl=600,
    ))
    browser_proposal = {**proposed, "enrollment_edit_revision": _edit_revision(browser)}
    assert browser.post(ENROLL, json=browser_proposal, headers={"Origin": "https://elsewhere.test"}).status_code == 403

    record_documents.at(ui_visibility.store_path()).write_text(
        json.dumps({"/external-agents": {"admin": False}})
    )
    assert _edit_lookup(admin).status_code == 403
    assert admin.post(ENROLL, json=proposed).status_code == 403
    assert agent_trust.lookup(AGENT).max_risk == "low"
    # This page's visibility still does not govern preexisting API clients.
    assert admin.post(ENROLL, json=_existing_agent(max_risk="medium")).status_code == 201
    assert agent_trust.lookup(AGENT).max_risk == "medium"


def test_enrollment_edit_validates_revision_and_rejects_mixed_attempts(person):
    admin = person("admin")
    assert admin.post(ENROLL, json=_existing_agent(max_risk="low")).status_code == 201
    revision = _edit_revision(admin)
    proposed = _existing_agent(enrollment_edit_revision=revision)
    for extra in (
        {"enrollment_edit_revision": "Private invalid edit text"},
        {"enrollment_edit_revision": "A" * 64},
        {"enrollment_edit_revision": 12},
        {"enrollment_id": ENROLLMENT},
        {"discovery_revision": "a" * 64},
        {"enrollment_mode": "manual", "enrollment_id": ENROLLMENT},
    ):
        invalid = admin.post(ENROLL, json={**proposed, **extra})
        assert invalid.status_code == 422, invalid.text
        assert "Private invalid edit text" not in invalid.text and revision not in invalid.text
    assert agent_trust.lookup(AGENT).max_risk == "low"


def test_enrollment_edit_supports_old_rows_and_rechecks_the_platform_link(person):
    admin = person("admin")
    assert admin.post(ENROLL, json=_existing_agent(platform="custom", external_ref="")).status_code == 201
    sidecar = external_agents._load_sidecar(strict=True)
    del sidecar[AGENT]["enrollment_generation"]
    external_agents._save_sidecar(sidecar)
    legacy_revision = _edit_revision(admin, platform="custom", reference="")
    assert admin.post(ENROLL, json=_existing_agent()).status_code == 201
    stale = admin.post(ENROLL, json=_existing_agent(enrollment_edit_revision=legacy_revision))
    assert stale.status_code == 409, stale.text
    current = _edit_revision(admin)
    assert current != legacy_revision
    assert admin.post(ENROLL, json=_existing_agent(enrollment_edit_revision=current)).status_code == 201


@pytest.mark.parametrize("bad_record", ["trust", "sidecar", "generation", "settings"])
def test_enrollment_edit_refuses_unreadable_authority_without_private_data(person, tmp_path, bad_record):
    admin = person("admin")
    assert admin.post(ENROLL, json=_existing_agent()).status_code == 201
    current = _edit_revision(admin)
    private_marker = "Private corrupt authority text"
    if bad_record == "settings":
        signin_kit.configure(tmp_path, f"[{private_marker}")
    elif bad_record == "generation":
        sidecar = external_agents._load_sidecar(strict=True)
        sidecar[AGENT]["enrollment_generation"] = private_marker
        external_agents._save_sidecar(sidecar)
    else:
        path = agent_trust.managed_path() if bad_record == "trust" else external_agents.registry_path()
        record_documents.at(path).write_text(private_marker)
    for refused in (_edit_lookup(admin), admin.post(ENROLL, json=_existing_agent(enrollment_edit_revision=current))):
        assert refused.status_code == 503, refused.text
        assert refused.headers["Cache-Control"] == ("no-store" if bad_record == "settings" else "private, no-store")
        assert private_marker not in refused.text and current not in refused.text


@pytest.mark.parametrize("backend", ["sqlite", "postgres"])
def test_manual_review_recovers_the_exact_pending_enrollment_after_reopening(request, backend, tmp_path, monkeypatch):
    if backend == "postgres":
        request.getfixturevalue("records_in_postgres")
    person = request.getfixturevalue("person")
    admin = person("admin")
    body = _manual_body()
    pending = {"id": AGENT, "platform": "custom", "external_ref": "", "enrollment_id": ENROLLMENT,
               "enrollment_mode": "manual", "status": "pending"}

    with monkeypatch.context() as fail:
        fail.setattr(external_agents, "_save_sidecar", _unavailable_sidecar)
        accepted = admin.post(ENROLL, json=body)
        assert accepted.status_code == 202, accepted.text
        assert accepted.headers["Cache-Control"] == "private, no-store"
        assert accepted.json() == pending
        checking = _recover(admin)
        assert checking.status_code == 202 and checking.json() == pending

    _reopen_records()
    assert agent_trust.lookup(AGENT) is None and external_agents.roster() == []
    assert admin.get(AGENT_LOOKUP, params={"agent_id": AGENT}).status_code == 404
    mint = admin.post(f"{ENROLL}/{AGENT}/credentials", json={"surface": "rest"})
    assert mint.status_code == 400 and "token" not in mint.json()
    assert _enrollment_page_data(admin)["pending_enrollments"] == [pending]
    assert _enrollment_page_data(person("other-admin"))["pending_enrollments"] == []
    assert _recover(person("other-admin")).status_code == 404
    assert _recover(person("viewer")).status_code == 403
    assert _recover(admin, enrollment_id="a" * 32).status_code == 404
    assert admin.post(ENROLL, json={**body, "max_dollars": 900}).status_code == 409
    repeated = admin.post(ENROLL, json=body)
    assert repeated.status_code == 202 and repeated.json() == pending
    assert agent_trust.lookup(AGENT) is None

    checked = _recover(admin)
    completed = {**pending, "status": "complete"}
    assert checked.status_code == 200 and checked.json() == completed
    assert checked.headers["Cache-Control"] == "private, no-store"
    trust = agent_trust.lookup(AGENT)
    assert (trust.max_risk, trust.max_dollars, trust.allow_tools) == ("low", 23.5, frozenset({"lookup_invoice"}))
    row, = external_agents.roster()
    assert (row["id"], row["owner"], row["approval_at"], row["credentials"]) == (
        AGENT, "fixture-owner@example.test", "high", [],
    )
    assert admin.get(AGENT_LOOKUP, params={"agent_id": AGENT}).json()["connect_href"] == f"{ROSTER}?connect={AGENT}"
    assert _recover(admin).json() == completed
    receipt, = _enrollment_audit_rows(tmp_path)
    assert receipt["hash"] and receipt["sig"]

    assert admin.delete(f"{ENROLL}/{AGENT}").status_code == 204
    assert _recover(admin).status_code == 404
    replay = admin.post(ENROLL, json=body)
    assert replay.status_code == 409
    assert replay.headers["Cache-Control"] == "private, no-store"
    assert agent_trust.lookup(AGENT) is None and external_agents.roster() == []
    assert _enrollment_audit_rows(tmp_path) == [receipt]


def test_completed_manual_review_cannot_open_a_superseded_platform_link(person):
    admin = person("admin")
    original = _manual_body()
    added = admin.post(ENROLL, json=original)
    assert added.status_code == 201 and added.json()["status"] == "complete"

    changed = admin.post(ENROLL, json={"id": AGENT, "platform": "foundry", "external_ref": FIRST})
    assert changed.status_code == 201
    assert _recover(admin).status_code == 404
    assert admin.post(ENROLL, json=original).status_code == 409
    row, = external_agents.roster()
    assert (row["id"], row["platform"], row["external_ref"]) == (AGENT, "foundry", FIRST)


def test_manual_review_cannot_stage_when_enrollment_history_is_unavailable(person, monkeypatch):
    from maverick.audit.writer import AuditLog

    def unavailable(_log, _generation):
        raise OSError("Synthetic private audit read failure")

    monkeypatch.setattr(AuditLog, "has_agent_enrollment", unavailable)
    admin = person("admin")
    refused = admin.post(ENROLL, json=_manual_body())
    assert refused.status_code == 503
    assert refused.headers["Cache-Control"] == "private, no-store"
    assert "Synthetic private" not in refused.text
    assert _recover(admin).status_code == 404
    assert agent_trust.lookup(AGENT) is None and external_agents.roster() == []


def test_manual_review_requires_an_unambiguous_receipt_and_a_new_agent(person):
    admin = person("admin")
    body = _manual_body()
    no_receipt = {key: value for key, value in body.items() if key != "enrollment_id"}
    for invalid in (no_receipt, {**body, "discovery_revision": "a" * 64}):
        response = admin.post(ENROLL, json=invalid)
        assert response.status_code == 422
        assert response.headers["Cache-Control"] == "private, no-store"
        assert body["description"] not in response.text
    assert agent_trust.lookup(AGENT) is None and external_agents.roster() == []

    prior = agent_trust.put_agent({"id": AGENT, "direction": "inbound", "allow_tools": ["existing_tool"],
                                   "max_risk": "low"})
    assert admin.post(ENROLL, json=body).status_code == 409
    assert _recover(admin).status_code == 404
    assert agent_trust.lookup(AGENT) == prior and external_agents.roster() == []


def test_pending_manual_link_reserves_the_same_platform_record_from_discovery(person, monkeypatch):
    admin = person("admin")
    manual = {**_manual_body(), "platform": "foundry", "external_ref": FIRST.upper().replace("FOUNDRY:", "foundry:")}
    competing_id = "reviewed-discovery-contender"
    discovery = _body(agent_id=competing_id, enrollment_id="b" * 32)
    with monkeypatch.context() as fail:
        fail.setattr(external_agents, "_save_sidecar", _unavailable_sidecar)
        accepted = admin.post(ENROLL, json=manual)
        assert accepted.status_code == 202, accepted.text
        assert accepted.json()["external_ref"] == manual["external_ref"]
        refused = person("other-admin").post(ENROLL, json=discovery)
        assert refused.status_code == 409, refused.text
        assert agent_trust.lookup(competing_id) is None

    completed = _recover(admin)
    assert completed.status_code == 200
    assert completed.json() == {**accepted.json(), "status": "complete"}
    row, = external_agents.roster()
    assert (row["id"], row["platform"], row["external_ref"]) == (AGENT, "foundry", manual["external_ref"])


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


@pytest.mark.parametrize("manual", [False, True], ids=["discovery", "manual"])
def test_recovery_requires_the_exact_requesting_admin_and_browser_origin(person, monkeypatch, manual):
    admin = person("admin")
    other_admin = person("other-admin")
    with monkeypatch.context() as fail:
        fail.setattr(external_agents, "_save_sidecar", _unavailable_sidecar)
        pending = admin.post(ENROLL, json=_manual_body() if manual else _body())
        _assert_receipt(pending, "pending", manual=manual)

    own_data = _enrollment_page_data(admin)
    other_data = _enrollment_page_data(other_admin)
    assert own_data["pending_enrollments"] == [pending.json()]
    assert other_data["pending_enrollments"] == []
    assert own_data["receipt_scope"] != other_data["receipt_scope"]
    path, query = (AGENT_LOOKUP, {"agent_id": AGENT}) if manual else (LOOKUP, {"external_ref": FIRST})
    for client in (admin, other_admin):
        assert client.get(path, params=query).status_code == 404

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
    _assert_receipt(_recover(browser), "complete", manual=manual)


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


@pytest.mark.parametrize("manual", [False, True], ids=["discovery", "manual"])
@pytest.mark.parametrize("append_first", [False, True], ids=["refused", "append-ack-lost"])
def test_enrollment_audit_is_required_before_activation_and_recovery_keeps_one_entry(
    person, tmp_path, monkeypatch, append_first, manual,
):
    admin = person("admin")
    body = _manual_body() if manual else _body()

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
        _assert_receipt(admin.post(ENROLL, json=body), "pending", manual=manual)
        assert agent_trust.lookup(AGENT) is None
        assert external_agents._load_sidecar(strict=True)[AGENT]["external_ref"] == ("" if manual else FIRST)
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
    _assert_receipt(_recover(person("admin")), "complete", manual=manual)
    assert agent_trust.lookup(AGENT) is not None
    copilot = admin.get(AGENT_LOOKUP, params={"agent_id": AGENT})
    assert copilot.status_code == 200, copilot.text
    assert copilot.json()["connect_href"] == f"{ROSTER}?connect={AGENT}"
    native = admin.get(ROSTER, params={"connect": AGENT})
    assert native.status_code == 200, native.text
    assert f'data-open-id="{AGENT}"' in native.text
    _assert_receipt(_recover(person("admin")), "complete", manual=manual)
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
