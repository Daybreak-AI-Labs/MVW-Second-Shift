"""The dashboard Copilot only reads an exact enrolled agent for the signed-in caller."""
from __future__ import annotations

import json
import re
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from threading import Barrier, Event, Lock, Thread

import pytest

from maverick import external_agents, record_documents, revocation
from maverick_dashboard import rbac, ui_visibility
from tests.new import signin_kit

LOOKUP = "/api/v1/workspace-copilot/agent"
CONTROLS = "/api/v1/agent-control-plane/principals"
LIMIT = "/api/v1/workspace-copilot/agent-limit"


@pytest.fixture(scope="module")
def signing_key():
    return signin_kit.new_key()


@pytest.fixture
def person(tmp_path, monkeypatch, request, signing_key):
    from maverick_dashboard.app import app

    stop = signin_kit.start(tmp_path, monkeypatch, request, signing_key)
    try:
        if record_documents.using_postgres():
            path = rbac.store_path()
            record_documents.at(path).write_text(path.read_text())
        external_agents.enroll("helpdesk", "custom", description="Help desk", owner="owner@example.test")
        external_agents.enroll("helpdesk-staging", "custom", description="Help desk")
        yield lambda role: signin_kit.client_for(app, signing_key, role)
    finally:
        stop()


def lookup(client, agent_id="helpdesk"):
    return client.get(LOOKUP, params={"agent_id": agent_id})


def test_exact_record_and_native_pause_resume_share_authority(person):
    responder = person("responder")
    result = lookup(responder)
    assert result.status_code == 200, result.text
    assert result.headers["Cache-Control"] == "private, no-store"
    saved = result.json()
    review_revision = saved["control"].pop("review_revision")
    assert re.fullmatch(r"[a-f0-9]{64}", review_revision)
    revision = saved.pop("revision")
    assert re.fullmatch(r"[a-f0-9]{64}", revision)
    limit = saved.pop("limit")
    assert limit["principal"] == "agent:helpdesk" and re.fullmatch(r"[a-f0-9]{64}", limit["enrollment_revision"])
    assert saved == {
        "id": "helpdesk",
        "label": "Helpdesk",
        "description": "Help desk",
        "platform": "Custom / other runtime",
        "href": "/external-agents/helpdesk",
        "connect_href": "/external-agents?connect=helpdesk",
        "control": {"principal": "agent:helpdesk", "paused": False, "can_pause": True, "can_resume": False},
    }
    principal = {"principal": "agent:helpdesk"}
    paused = responder.post(f"{CONTROLS}/suspend", json={**principal, "reason": "Scheduled maintenance"})
    assert paused.status_code == 200 and paused.json()["ok"], paused.text
    paused_result = lookup(responder).json()
    assert paused_result["control"].pop("review_revision") != review_revision
    assert paused_result["control"] == {**principal, "paused": True, "can_pause": False, "can_resume": True}
    assert paused_result["revision"] == revision
    resumed = responder.post(f"{CONTROLS}/resume", json=principal)
    assert resumed.status_code == 200 and resumed.json()["ok"], resumed.text
    restored_control = lookup(responder).json()["control"]
    assert restored_control.pop("review_revision") != review_revision
    assert restored_control == saved["control"]
    assert lookup(responder, "helpdesk-staging").json()["control"]["paused"] is False


def test_viewer_can_open_record_without_controls(person):
    viewer = person("viewer")
    result = lookup(viewer)
    assert result.status_code == 200 and result.json()["control"] is None
    assert viewer.get(result.json()["href"]).status_code == 200
    assert viewer.post(f"{CONTROLS}/suspend", json={"principal": "agent:helpdesk", "reason": "Maintenance"}).status_code == 403


def test_exact_connection_guide_is_viewable_without_exposing_the_access_key(person):
    admin = person("admin")
    viewer = person("viewer")
    credentials = "/api/v1/external-agents/helpdesk-staging/credentials"
    minted = admin.post(credentials, json={"surface": "rest"})
    assert minted.status_code == 200
    token = minted.json()["token"]
    first = lookup(viewer, "helpdesk")
    staging = lookup(viewer, "helpdesk-staging")
    assert first.status_code == staging.status_code == 200
    assert first.json()["description"] == staging.json()["description"] == "Help desk"
    assert first.json()["connect_href"] == "/external-agents?connect=helpdesk"
    link = staging.json()["connect_href"]
    assert link == "/external-agents?connect=helpdesk-staging"

    guide = viewer.get(link)
    assert guide.status_code == 200
    assert 'data-open-id="helpdesk-staging"' in guide.text
    assert 'data-open-id="helpdesk"' not in guide.text
    assert 'data-open-label="Help desk"' in guide.text
    readonly_buttons = re.findall(r"<button[^>]*data-xa-guide-key(?=[\s>])[^>]*>", guide.text)
    assert readonly_buttons and all("disabled" in button for button in readonly_buttons)

    manage_guide = admin.get(link)
    assert manage_guide.status_code == 200 and 'data-open-id="helpdesk-staging"' in manage_guide.text
    manage_buttons = re.findall(r"<button[^>]*data-xa-guide-key(?=[\s>])[^>]*>", manage_guide.text)
    assert manage_buttons and all("disabled" not in button for button in manage_buttons)
    if any(token in response.text for response in (first, staging, guide, manage_guide)):
        pytest.fail("Agent lookup or a pre-opened guide exposed the existing access key")
    assert viewer.post(credentials, json={"surface": "rest"}).status_code == 403


def test_page_visibility_overrides_apply_to_lookup_and_control(person):
    options = {"/external-agents": {"viewer": False}, "/agent-control-plane": {"responder": False}}
    record_documents.at(ui_visibility.store_path()).write_text(json.dumps(options))
    viewer, responder = person("viewer"), person("responder")
    assert viewer.get("/external-agents/helpdesk").status_code == 403
    restricted = lookup(viewer)
    assert restricted.status_code == 403 and "connect_href" not in restricted.json()
    assert viewer.get("/external-agents?connect=helpdesk").status_code == 403
    assert responder.get("/agent-control-plane").status_code == 403
    assert lookup(responder).json()["control"] is None


def test_ambiguous_invalid_and_unknown_lookup_never_matches(person):
    viewer = person("viewer")
    assert viewer.get(LOOKUP).status_code == 422
    assert viewer.get(LOOKUP, params=[("agent_id", "helpdesk"), ("agent_id", "helpdesk-staging")]).status_code == 422
    for value in ("HELpdesk", " helpdesk ", "helpdesk/staging", "x" * 65):
        response = lookup(viewer, value)
        assert response.status_code == 422
        assert value not in response.text
    for value in ("help", "unknown-agent"):
        missing = lookup(viewer, value)
        assert missing.status_code == 404 and "connect_href" not in missing.json()


def test_disabled_control_plane_and_security_containment_offer_no_write(person, monkeypatch):
    responder = person("responder")
    revocation.shared().revoke("agent:helpdesk", reason="Security isolation", protected=True)
    assert lookup(responder).json()["control"] is None
    monkeypatch.setenv("MAVERICK_CONTROL_PLANE", "0")
    assert lookup(responder, "helpdesk-staging").json()["control"] is None


def test_unreadable_enrollment_fails_closed_without_raw_error(person, monkeypatch):
    def unavailable(**kwargs):
        raise OSError("do not expose this internal exception")

    monkeypatch.setattr(external_agents, "_load_sidecar", unavailable)
    response = lookup(person("responder"))
    assert response.status_code == 503
    assert "internal exception" not in response.text


def test_corrupt_saved_sidecar_fails_closed(person):
    record_documents.at(external_agents.registry_path()).write_text("{malformed")
    response = lookup(person("responder"))
    assert response.status_code == 503
    assert "malformed" not in response.text


def test_deployment_pinned_revocation_cannot_be_resumed_from_copilot(person, tmp_path):
    signin_kit.configure(tmp_path, '[[agent_trust.agents]]\nid = "helpdesk"\nrevoked = true\n')
    control = lookup(person("responder")).json()["control"]
    assert re.fullmatch(r"[a-f0-9]{64}", control.pop("review_revision"))
    assert control == {
        "principal": "agent:helpdesk", "paused": True, "can_pause": False, "can_resume": False,
    }


def test_free_text_projection_omits_secret_and_owner(person):
    example_key = "sk-proj-" + "this-is-an-example-key-for-tests"
    external_agents.enroll("redact-demo", "custom", description=f"Demo {example_key}", owner="hidden@example.test")
    response = lookup(person("viewer"), "redact-demo")
    assert response.status_code == 200
    assert "Demo" in response.json()["description"]
    assert example_key not in response.text and "hidden@example.test" not in response.text


def test_replaced_enrollment_changes_the_revision(person):
    responder = person("responder")
    before = lookup(responder).json()
    assert external_agents.unenroll("helpdesk")
    external_agents.enroll("helpdesk", "custom", description="Help desk")
    after = lookup(responder).json()
    assert before["id"] == after["id"]
    assert before["revision"] != after["revision"]


def test_legacy_enrollment_without_a_revision_still_has_a_read_path(person):
    responder = person("responder")
    sidecar = external_agents._load_sidecar(strict=True)
    sidecar["helpdesk"].pop("enrolled_at")
    external_agents._save_sidecar(sidecar)
    result = lookup(responder)
    assert result.status_code == 200
    assert result.json()["control"] is None
    assert result.json()["revision"] == lookup(responder).json()["revision"]


@pytest.mark.parametrize("invalid", ['{malformed', '[]', '{"/external-agents":{"viewer":"hidden"}}'])
def test_unreadable_visibility_refuses_lookup_without_changing_manual_page_defaults(person, invalid):
    record_documents.at(ui_visibility.store_path()).write_text(invalid)
    viewer = person("viewer")
    assert viewer.get("/external-agents/helpdesk").status_code == 200
    response = lookup(viewer)
    assert response.status_code == 503
    assert response.json()["detail"] == "Page permissions could not be read. Try again."


@pytest.fixture(params=["sqlite", "postgres"])
def control_backend(request, monkeypatch):
    if request.param == "postgres":
        request.getfixturevalue("records_in_postgres")
    else:
        monkeypatch.setenv("MAVERICK_WORLD_BACKEND", "sqlite")
    return request.param


def reviewed_body(client, agent_id="helpdesk"):
    control = lookup(client, agent_id).json()["control"]
    return {"principal": control["principal"], "review_revision": control["review_revision"]}


def limit_body(client, agent_id="helpdesk", **limits):
    target = lookup(client, agent_id).json()["limit"]
    assert target["principal"] == f"agent:{agent_id}"
    assert re.fullmatch(r"[a-f0-9]{64}", target["enrollment_revision"])
    return {**target, **(limits or {"max_dollars": 12.25})}


def review_limit(client, body):
    response = client.post(f"{LIMIT}/review", json=body)
    assert response.status_code == 200, response.text
    return response.json()


def control_rows():
    from maverick.audit import default_audit_log

    return [row for path in default_audit_log().audit_dir.glob("????-??-??.ndjson")
            for line in path.read_text().splitlines() if (row := json.loads(line)).get("kind") == "control_plane_action"]


def test_reviewed_limit_is_exact_read_only_until_apply_and_signed_once(control_backend, person):
    from maverick.agent_trust import load_registry_strict

    responder = person("responder")
    body = limit_body(responder, deny_tools=["archive_ticket"], max_dollars=12.25,
                     max_risk="low", max_wall_seconds=900)
    original = load_registry_strict()
    before = control_rows()
    review = review_limit(responder, body)
    assert review["principal"] == body["principal"]
    assert review["enrollment_revision"] == body["enrollment_revision"]
    assert review["before"]["max_dollars"] == original["helpdesk"].max_dollars
    after = {"deny_tools": ["archive_ticket"], "max_dollars": 12.25, "max_risk": "low", "max_wall_seconds": 900}
    assert review["after"] == after
    assert load_registry_strict() == original and control_rows() == before
    command = {**body, "review_revision": review["review_revision"]}
    result = responder.post(f"{LIMIT}/apply", json=command)
    assert result.status_code == 200, result.text
    assert result.json() == {"principal": body["principal"], "limits": after, "audit_written": True}
    assert load_registry_strict()["helpdesk-staging"] == original["helpdesk-staging"]
    assert load_registry_strict()["helpdesk"].max_dollars == 12.25
    row, = control_rows()[len(before):]
    assert row["verb"] == "attenuate" and row["principal"] == body["principal"]
    assert row["actor"] == "user:responder" and row["ceiling"] == after and row["sig"]
    assert responder.post(f"{LIMIT}/apply", json=command).status_code == 409
    assert control_rows()[len(before):] == [row]


def test_limit_review_cannot_apply_a_different_proposal_actor_or_target(person):
    responder = person("responder")
    body = limit_body(responder)
    review = review_limit(responder, body)
    command = {**body, "review_revision": review["review_revision"]}
    before = control_rows()
    assert responder.post(f"{LIMIT}/apply", json={**command, "max_dollars": 10.25}).status_code == 409
    assert person("operator").post(f"{LIMIT}/apply", json=command).status_code == 409
    other_target = limit_body(responder, "helpdesk-staging")
    assert responder.post(f"{LIMIT}/apply", json={**command, **other_target}).status_code == 409
    assert control_rows() == before


def test_competing_native_change_and_same_timestamp_replacement_invalidate_limit(control_backend, person):
    responder = person("responder")
    body = limit_body(responder)
    command = {**body, "review_revision": review_limit(responder, body)["review_revision"]}
    native = responder.post(f"{CONTROLS}/attenuate", json={"principal": body["principal"], "max_dollars": 10.25})
    assert native.status_code == 200 and native.json()["ok"], native.text
    assert responder.post(f"{LIMIT}/apply", json=command).status_code == 409

    body = limit_body(responder, max_dollars=7.25)
    command = {**body, "review_revision": review_limit(responder, body)["review_revision"]}
    timestamp = external_agents._load_sidecar(strict=True)["helpdesk"]["enrolled_at"]
    assert external_agents.unenroll("helpdesk")
    external_agents.enroll("helpdesk", "custom", description="Help desk", owner="owner@example.test")
    sidecar = external_agents._load_sidecar(strict=True)
    sidecar["helpdesk"]["enrolled_at"] = timestamp
    external_agents._save_sidecar(sidecar)
    assert responder.post(f"{LIMIT}/review", json=body).status_code == 409
    assert responder.post(f"{LIMIT}/apply", json=command).status_code == 409


def test_limit_review_refuses_trust_identity_replacement_without_enrollment_edit(person):
    from maverick import agent_trust

    responder = person("responder")
    body = limit_body(responder)
    command = {**body, "review_revision": review_limit(responder, body)["review_revision"]}
    replacement = agent_trust._entry_from_agent(agent_trust.load_registry_strict()["helpdesk"])
    replacement["pubkey"] = "a" * 64
    agent_trust.put_agent(replacement)
    assert lookup(responder).json()["limit"] == {key: body[key] for key in ("principal", "enrollment_revision")}
    before = control_rows()
    refused = responder.post(f"{LIMIT}/apply", json=command)
    assert refused.status_code == 409, refused.text
    assert control_rows() == before


def test_limit_review_refuses_changed_spending_period(person):
    responder = person("responder")
    body = limit_body(responder)
    command = {**body, "review_revision": review_limit(responder, body)["review_revision"]}
    sidecar = external_agents._load_sidecar(strict=True)
    sidecar["helpdesk"]["period"] = "total" if sidecar["helpdesk"]["period"] != "total" else "monthly"
    external_agents._save_sidecar(sidecar)
    assert responder.post(f"{LIMIT}/apply", json=command).status_code == 409


def test_limit_review_checks_role_page_and_origin_on_each_request(person):
    responder = person("responder")
    body = limit_body(responder)
    command = {**body, "review_revision": review_limit(responder, body)["review_revision"]}
    before = control_rows()
    for role in ("viewer", "auditor"):
        client = person(role)
        assert lookup(client).json().get("limit") is None
        assert client.post(f"{LIMIT}/review", json=body).status_code == 403
        assert client.post(f"{LIMIT}/apply", json=command).status_code == 403
    foreign = {"Origin": "https://foreign.example"}
    assert responder.post(f"{LIMIT}/review", json=body, headers=foreign).status_code == 403
    assert responder.post(f"{LIMIT}/apply", json=command, headers=foreign).status_code == 403
    record_documents.at(ui_visibility.store_path()).write_text('{"/agent-control-plane":{"responder":false}}')
    assert responder.post(f"{LIMIT}/apply", json=command).status_code == 403
    assert lookup(responder).json().get("limit") is None and control_rows() == before


def test_limit_validation_is_private_and_native_widening_rules_hold(person):
    responder = person("responder")
    body = limit_body(responder)
    bad = responder.post(f"{LIMIT}/review", json={**body, "deny_tools": ["do not reflect this input"]})
    assert bad.status_code == 422 and "do not reflect this input" not in bad.text
    missing = responder.post(f"{LIMIT}/apply", json=body)
    assert missing.status_code == 422
    assert responder.post(f"{CONTROLS}/attenuate", json={"principal": body["principal"], "max_dollars": 8.25}).status_code == 200
    before = control_rows()
    widening = responder.post(f"{LIMIT}/review", json={**body, "deny_tools": ["archive_ticket"]})
    assert widening.status_code == 422 and control_rows() == before


def test_two_concurrent_applies_use_one_review_once(control_backend, person):
    responder = person("responder")
    body = limit_body(responder)
    command = {**body, "review_revision": review_limit(responder, body)["review_revision"]}
    before = control_rows()
    with ThreadPoolExecutor(max_workers=2) as pool:
        requests = [pool.submit(responder.post, f"{LIMIT}/apply", json=command) for _ in range(2)]
        assert sorted(result.result(timeout=20).status_code for result in requests) == [200, 409]
    assert len(control_rows()) == len(before) + 1


@pytest.fixture
def limit_record_pool(records_in_postgres, monkeypatch):
    from maverick import postgres_transactions

    with monkeypatch.context() as pool_state:
        pool_state.setenv("MAVERICK_PG_POOL_SIZE", "8")
        for name, value in (("_POOLS", {}), ("_CLOSED", False), ("_CLOSER", None), ("_CLOSE_FAILED", False)):
            pool_state.setattr(postgres_transactions, name, value)
        try:
            yield records_in_postgres
        finally:
            postgres_transactions.close_postgres_pools(timeout=5)
            assert not postgres_transactions.postgres_pools_pending()


def test_parallel_limits_leave_database_capacity_for_managed_trust(request, monkeypatch, limit_record_pool):
    from maverick import agent_trust

    count = 8
    signed_person = request.getfixturevalue("person")
    assert record_documents._store(limit_record_pool)._size == count
    clients = [signed_person("responder") for _ in range(count)]
    agents = [f"limit-batch-{index}" for index in range(count)]
    commands = []
    for agent, client in zip(agents, clients, strict=True):
        external_agents.enroll(agent, "custom", description="Same named agent")
        body = limit_body(client, agent, max_dollars=7.5)
        commands.append({**body, "review_revision": review_limit(client, body)["review_revision"]})
    before = control_rows()
    start = Barrier(count, timeout=15)
    lock = Lock()
    active, peak = 0, 0
    actual_authority = revocation.RevocationRegistry.containment_authority

    @contextmanager
    def observe_principal_lease(registry, principal):
        nonlocal active, peak
        with actual_authority(registry, principal):
            with lock:
                active += 1
                peak = max(active, peak)
            try:
                yield
            finally:
                with lock:
                    active -= 1

    monkeypatch.setattr(revocation.RevocationRegistry, "containment_authority", observe_principal_lease)

    def apply(client, command):
        start.wait()
        return client.post(f"{LIMIT}/apply", json=command).status_code

    with ThreadPoolExecutor(max_workers=count) as pool:
        requests = [pool.submit(apply, client, command) for client, command in zip(clients, commands, strict=True)]
        assert [result.result(timeout=25) for result in requests] == [200] * count
    assert peak == 1
    saved = agent_trust.load_registry_strict()
    assert all(saved[agent].max_dollars == 7.5 for agent in agents)
    audits = control_rows()[len(before):]
    assert len(audits) == count
    assert {row["principal"] for row in audits} == {f"agent:{agent}" for agent in agents}
    assert all(row["verb"] == "attenuate" and row["ok"] is True and row["sig"]
               and row["ceiling"]["max_dollars"] == 7.5 for row in audits)


@pytest.mark.parametrize("refuse", [False, True])
def test_applied_limit_without_audit_is_uncertain_and_cannot_replay(person, monkeypatch, refuse):
    from maverick import agent_control_plane, agent_trust
    from maverick.audit import AuditRefused

    def refuse_audit(*_args, **_kwargs):
        if refuse:
            raise AuditRefused("private signing diagnostic")
        return False

    responder = person("responder")
    body = limit_body(responder)
    command = {**body, "review_revision": review_limit(responder, body)["review_revision"]}
    before = control_rows()
    monkeypatch.setattr(agent_control_plane, "_audit", refuse_audit)
    answer = responder.post(f"{LIMIT}/apply", json=command)
    assert answer.status_code == 503 and "may have changed" in answer.text
    assert "private signing diagnostic" not in answer.text
    assert agent_trust.load_registry_strict()["helpdesk"].max_dollars == 12.25
    assert responder.post(f"{LIMIT}/apply", json=command).status_code == 409
    assert control_rows() == before


def test_reviewed_native_pause_resume_refuses_replay_and_a_newer_pause(control_backend, person):
    from maverick import agent_trust

    responder = person("responder")
    first_pause = {**reviewed_body(responder), "reason": "Initial approved pause"}
    first = responder.post(f"{CONTROLS}/suspend", json=first_pause)
    assert first.status_code == 200 and first.json()["ok"] and first.json()["audit_written"], first.text
    prior_pause = revocation.shared().revoked()["agent:helpdesk"]
    replay = responder.post(f"{CONTROLS}/suspend", json=first_pause)
    assert replay.status_code == 409, replay.text
    assert revocation.shared().revoked()["agent:helpdesk"] == prior_pause

    first_resume = reviewed_body(responder)
    resumed = responder.post(f"{CONTROLS}/resume", json=first_resume)
    assert resumed.status_code == 200 and resumed.json()["ok"] and resumed.json()["audit_written"], resumed.text
    old_cycle = responder.post(f"{CONTROLS}/suspend", json=first_pause)
    assert old_cycle.status_code == 409, old_cycle.text
    assert not revocation.shared().is_revoked("agent:helpdesk")
    manual = responder.post(f"{CONTROLS}/suspend", json={
        "principal": "agent:helpdesk", "reason": "A newer pause",
    })
    assert manual.status_code == 200 and manual.json()["ok"], manual.text
    latest_pause = revocation.shared().revoked()["agent:helpdesk"]
    stale_resume = responder.post(f"{CONTROLS}/resume", json=first_resume)
    assert stale_resume.status_code == 409, stale_resume.text
    assert revocation.shared().revoked()["agent:helpdesk"] == latest_pause
    assert agent_trust.load_registry_strict()["helpdesk"].revoked is True


def test_reviewed_mutation_does_not_operate_on_a_replacement_or_an_edited_record(control_backend, person):
    responder = person("responder")
    body = {**reviewed_body(responder), "reason": "Do not touch a different record"}
    external_agents.enroll("helpdesk", "custom", description="The agent now has a different purpose")
    edit = responder.post(f"{CONTROLS}/suspend", json=body)
    assert edit.status_code == 409, edit.text

    body = {**reviewed_body(responder), "reason": "Do not touch a different enrollment"}
    assert external_agents.unenroll("helpdesk")
    external_agents.enroll("helpdesk", "custom", description="The agent now has a different purpose")
    replacement = responder.post(f"{CONTROLS}/suspend", json=body)
    assert replacement.status_code == 409, replacement.text
    assert not revocation.shared().is_revoked("agent:helpdesk")


def test_reviewed_mutation_rechecks_origin_role_and_visibility(control_backend, person):
    responder = person("responder")
    viewer = person("viewer")
    body = {**reviewed_body(responder), "reason": "Authority is current"}
    foreign = responder.post(f"{CONTROLS}/suspend", json=body, headers={"Origin": "https://foreign.example"})
    assert foreign.status_code == 403, foreign.text
    assert viewer.post(f"{CONTROLS}/suspend", json=body).status_code == 403
    record_documents.at(ui_visibility.store_path()).write_text('{"/external-agents":{"responder":false}}'.replace("\\/", "/"))
    denied = responder.post(f"{CONTROLS}/suspend", json=body)
    assert denied.status_code == 403, denied.text
    assert not revocation.shared().is_revoked("agent:helpdesk")


def test_reviewed_pause_cannot_cross_a_concurrent_unenrollment(control_backend, person, monkeypatch):
    responder = person("responder")
    body = {**reviewed_body(responder), "reason": "Do not pause the replacement"}
    clearing_sidecar = Event()
    let_unenroll_finish = Event()
    pause_started = Event()
    pause_finished = Event()
    outcome = {}
    original_save = external_agents._save_sidecar

    def hold_unenrollment(entries):
        if "helpdesk" not in entries:
            clearing_sidecar.set()
            assert let_unenroll_finish.wait(10)
        original_save(entries)

    def unenroll():
        outcome["removed"] = external_agents.unenroll("helpdesk")

    def pause():
        pause_started.set()
        outcome["response"] = responder.post(f"{CONTROLS}/suspend", json=body)
        pause_finished.set()

    monkeypatch.setattr(external_agents, "_save_sidecar", hold_unenrollment)
    remover = Thread(target=unenroll, daemon=True)
    pauser = Thread(target=pause, daemon=True)
    remover.start()
    try:
        assert clearing_sidecar.wait(10)
        pauser.start()
        assert pause_started.wait(10)
        assert not pause_finished.wait(0.2)
    finally:
        let_unenroll_finish.set()
        remover.join(10)
        if pauser.ident is not None:
            pauser.join(10)
    assert not remover.is_alive() and not pauser.is_alive()
    assert outcome["removed"]
    assert outcome["response"].status_code == 409
    external_agents.enroll("helpdesk", "custom", description="Help desk")
    assert not revocation.shared().is_revoked("agent:helpdesk")
    if control_backend == "postgres":
        assert not external_agents.registry_path().exists()
        assert not revocation.shared().path.exists()
        assert record_documents.at(external_agents.registry_path()).exists()


def test_reviewed_pause_refuses_ancestor_containment_that_lands_at_apply(control_backend, person, monkeypatch):
    from maverick import agent_trust

    responder = person("responder")
    body = {**reviewed_body(responder), "reason": "Normal operating pause"}
    registry = revocation.shared()
    original_revoke = registry.revoke

    def contain_through_ancestor(principal, **kwargs):
        registry.revoke_subtree("agent:supervisor", {"agent:supervisor": ["agent:helpdesk"]},
                                reason="Incident containment", protected=True)
        return original_revoke(principal, **kwargs)

    monkeypatch.setattr(registry, "revoke", contain_through_ancestor)
    result = responder.post(f"{CONTROLS}/suspend", json=body)
    assert result.status_code == 409, result.text
    assert registry.revoked()["agent:helpdesk"].protected is True
    assert agent_trust.load_registry_strict()["helpdesk"].revoked is False


def test_reviewed_generation_save_failure_stops_before_revocation(control_backend, person, monkeypatch):
    from maverick import agent_trust

    responder = person("responder")
    body = {**reviewed_body(responder), "reason": "Generation must persist first"}

    def fail_to_save(entries):
        raise OSError("storage unavailable")

    monkeypatch.setattr(external_agents, "_save_sidecar", fail_to_save)
    response = responder.post(f"{CONTROLS}/suspend", json=body)
    assert response.status_code == 503
    assert not revocation.shared().is_revoked("agent:helpdesk")
    assert agent_trust.load_registry_strict()["helpdesk"].revoked is False


def test_replacement_with_same_timestamp_cannot_reuse_native_review(control_backend, person):
    responder = person("responder")
    looked_up = lookup(responder).json()
    reviewed = looked_up["control"]
    timestamp = external_agents._load_sidecar(strict=True)["helpdesk"]["enrolled_at"]
    assert external_agents.unenroll("helpdesk")
    external_agents.enroll("helpdesk", "custom", description="Help desk", owner="owner@example.test")
    sidecar = external_agents._load_sidecar(strict=True)
    sidecar["helpdesk"]["enrolled_at"] = timestamp
    external_agents._save_sidecar(sidecar)

    current = lookup(responder).json()
    assert current["revision"] == looked_up["revision"]
    assert current["control"]["review_revision"] != reviewed["review_revision"]
    refused = responder.post(f"{CONTROLS}/suspend", json={
        "principal": reviewed["principal"], "reason": "Reviewed a prior enrollment",
        "review_revision": reviewed["review_revision"],
    })
    assert refused.status_code == 409
    assert not revocation.shared().is_revoked("agent:helpdesk")
