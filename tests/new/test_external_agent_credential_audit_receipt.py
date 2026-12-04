"""A credential issuance receipt can recover signed audit without issuing another key."""
from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from maverick import agent_trust, external_agents, record_documents
from maverick.agent_trust import agent_for_token, hash_token, load_registry_strict
from maverick.approval_cards import decode_approval_detail
from maverick.audit import AuditRefused, EventKind
from maverick.audit.writer import AuditLog
from maverick_dashboard._shared import _world
from tests.new import signin_kit

AGENT = "helpdesk"
ISSUANCE = "0123456789abcdef" * 2
REQUEST = {"surface": "rest", "issuance_id": ISSUANCE}
PRIVATE = "private, no-store"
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
        signin_kit.configure(tmp_path, "[external_agents]\nmint_approval = false\n")
        record_documents.at(rbac.store_path()).write_text(json.dumps({
            **{f"user:{role}": role for role in signin_kit.ROLES},
            "user:other-admin": "admin",
        }))
        external_agents.enroll(AGENT, "custom")
        external_agents.enroll("billing", "custom")
        yield lambda name: signin_kit.client_for(app, signing_key, name)
    finally:
        stop()


def _url(agent_id=AGENT):
    return f"/api/v1/external-agents/{agent_id}/credentials"


def _assert_receipt(response, status):
    assert response.status_code == (202 if status == "audit_pending" else 200)
    assert response.headers["Cache-Control"] == PRIVATE
    assert "token" not in response.json().keys()
    assert response.json() == {"id": AGENT, **REQUEST, "status": status}


def _issued_rows(tmp_path):
    rows = [json.loads(line) for path in (tmp_path / "audit").glob("*.ndjson")
            for line in path.read_text().splitlines()]
    return [row for row in rows if row.get("kind") == EventKind.EXTERNAL_CREDENTIAL_MINTED
            and row.get("external_agent") == AGENT]


def _bearer_digest():
    return load_registry_strict()[AGENT].rest_token


def _assert_audit_identity(row):
    assert row["hash"] and row["sig"]
    assert row["issuance_id"] == ISSUANCE
    assert isinstance(row["credential_issuance_id"], str) and row["credential_issuance_id"]


@pytest.mark.parametrize("backend", ["sqlite", "postgres"])
def test_a_successful_issuance_shows_the_token_once_and_replays_its_signed_receipt(request, backend, tmp_path):
    if backend == "postgres":
        request.getfixturevalue("records_in_postgres")
    person = request.getfixturevalue("person")
    admin = person("admin")
    issued = admin.post(_url(), json=REQUEST)
    assert issued.status_code == 200
    assert issued.headers["Cache-Control"] == PRIVATE
    assert {key: issued.json()[key] for key in REQUEST} == REQUEST
    assert issued.json()["id"] == AGENT
    token = issued.json()["token"]
    assert isinstance(token, str) and token
    assert agent_for_token(token, "rest").id == AGENT

    record_documents._reset_for_tests()
    _assert_receipt(person("admin").post(_url(), json=REQUEST), "issued")
    _assert_receipt(person("admin").post(_url() + "/recover", json=REQUEST), "issued")
    assert agent_for_token(token, "rest").id == AGENT
    rows = _issued_rows(tmp_path)
    assert len(rows) == 1
    _assert_audit_identity(rows[0])
    audit_has_token = token in json.dumps(rows)
    assert not audit_has_token


def test_signed_audit_failure_records_one_durable_rotation_and_retry_never_shows_a_token(
    person, tmp_path, monkeypatch, caplog,
):
    admin = person("admin")
    seeded = admin.post(_url(), json={"surface": "rest"})
    assert seeded.status_code == 200
    old = seeded.json()["token"]
    old_digest = _bearer_digest()
    record = AuditLog.record_strict_signed
    generate = external_agents.secrets.token_urlsafe
    fixture_suffix = "credential-outage-disposable-seed-000000000000"
    generated = "ss-rest-" + fixture_suffix

    def unavailable(log, event):
        if event.kind == EventKind.EXTERNAL_CREDENTIAL_MINTED:
            raise AuditRefused("private signer details")
        return record(log, event)

    with monkeypatch.context() as patch:
        patch.setattr(AuditLog, "record_strict_signed", unavailable)
        patch.setattr(external_agents.secrets, "token_urlsafe", lambda size: fixture_suffix if size == 32 else generate(size))
        initial = admin.post(_url(), json=REQUEST)
        _assert_receipt(initial, "audit_pending")
        new_digest = _bearer_digest()
        assert new_digest == hash_token(generated) and new_digest != old_digest
        assert agent_for_token(old, "rest") is None
        _assert_receipt(person("admin").post(_url(), json=REQUEST), "audit_pending")
        _assert_receipt(person("admin").post(_url() + "/recover", json=REQUEST), "audit_pending")
        assert _bearer_digest() == new_digest
        assert len(_issued_rows(tmp_path)) == 1

    _assert_receipt(person("admin").post(_url() + "/recover", json=REQUEST), "issued")
    _assert_receipt(person("admin").post(_url(), json=REQUEST), "issued")
    assert _bearer_digest() == new_digest
    rows = _issued_rows(tmp_path)
    assert len(rows) == 2 and all(row["hash"] and row["sig"] for row in rows)
    _assert_audit_identity(next(row for row in rows if row.get("issuance_id") == ISSUANCE))
    for value in (old, generated, new_digest):
        assert not any(value in payload for payload in (initial.text, json.dumps(rows), caplog.text))


def test_recovery_reuses_the_signed_entry_if_marking_delivery_failed(person, tmp_path, monkeypatch):
    with monkeypatch.context() as patch:
        patch.setattr(agent_trust, "mark_credential_issuance_delivered", lambda *_args: False, raising=False)
        initial = person("admin").post(_url(), json=REQUEST)
    _assert_receipt(initial, "audit_pending")
    signed = _issued_rows(tmp_path)
    assert len(signed) == 1
    _assert_audit_identity(signed[0])
    digest = _bearer_digest()
    assert digest

    record_documents._reset_for_tests()
    _assert_receipt(person("admin").post(_url() + "/recover", json=REQUEST), "issued")
    _assert_receipt(person("admin").post(_url(), json=REQUEST), "issued")
    assert _bearer_digest() == digest
    assert _issued_rows(tmp_path) == signed


def test_recovery_distinguishes_missing_receipts_from_browser_permission_failures(person):
    admin = person("admin")
    recover = _url() + "/recover"
    not_found = admin.post(recover, json=REQUEST)
    assert not_found.status_code == 404
    assert not_found.headers["Cache-Control"] == PRIVATE
    assert not _bearer_digest()

    issued = admin.post(_url(), json=REQUEST)
    assert issued.status_code == 200
    digest = _bearer_digest()
    hidden = [
        person("other-admin").post(recover, json=REQUEST),
        admin.post(_url("billing") + "/recover", json=REQUEST),
        admin.post(recover, json={**REQUEST, "surface": "mcp"}),
        admin.post(recover, json={**REQUEST, "issuance_id": "a" * 32}),
    ]
    for response in hidden:
        assert response.status_code == 404
        assert response.json() == not_found.json()
        assert response.headers["Cache-Control"] == PRIVATE
    assert person("viewer").post(recover, json=REQUEST).status_code == 403
    assert person("approver").post(recover, json=REQUEST).status_code == 403

    from maverick_dashboard import oidc_login
    from maverick_dashboard.app import app

    browser = TestClient(app, base_url=ORIGIN, headers={"Origin": ORIGIN})
    cookie_request = SimpleNamespace(client=SimpleNamespace(host="127.0.0.1"),
                                     headers={"user-agent": "testclient"})
    browser.cookies.set(oidc_login.SESSION_COOKIE, oidc_login.mint_browser_session(
        cookie_request, sub="admin", secret=signin_kit.SESSION_SECRET, via="session", mfa=True, ttl=600,
    ))
    _assert_receipt(browser.post(recover, json=REQUEST), "issued")
    for path in (_url(), recover):
        assert browser.post(path, json=REQUEST, headers={"Origin": "https://elsewhere.test"}).status_code == 403
    assert _bearer_digest() == digest


@pytest.mark.parametrize("suffix", ["", "/recover"])
def test_invalid_issuance_ids_are_rejected_without_echo_or_credential_changes(person, suffix):
    admin = person("admin")
    guard = "private text for validation"
    url = _url() + suffix
    for invalid in ("0" * 31, "0" * 33, "0" * 5000, ISSUANCE.upper(), "g" * 32,
                    ISSUANCE + "\n", guard, 123, True, [guard], {"private": guard}):
        response = admin.post(url, json={**REQUEST, "issuance_id": invalid})
        assert response.status_code == 422
        assert response.headers["Cache-Control"] == PRIVATE
        assert guard not in response.text
        assert "token" not in response.json().keys()
    malformed = admin.post(url, content='{"surface":,"private":"' + guard + '"}',
                           headers={"Content-Type": "application/json"})
    assert malformed.status_code == 422
    assert malformed.headers["Cache-Control"] == PRIVATE
    assert guard not in malformed.text
    assert not _bearer_digest()


def test_an_old_receipt_replays_without_rotating_the_current_key(person, tmp_path):
    admin = person("admin")
    old_issued = admin.post(_url(), json=REQUEST)
    assert old_issued.status_code == 200
    old = old_issued.json()["token"]
    current_issued = admin.post(_url(), json={**REQUEST, "issuance_id": "a" * 32})
    assert current_issued.status_code == 200
    current = current_issued.json()["token"]
    assert current != old
    _assert_receipt(person("admin").post(_url() + "/recover", json=REQUEST), "issued")
    _assert_receipt(person("admin").post(_url(), json=REQUEST), "issued")
    assert agent_for_token(old, "rest") is None
    assert agent_for_token(current, "rest").id == AGENT
    assert len(_issued_rows(tmp_path)) == 2


def test_signed_history_blocks_old_issuance_after_agent_is_unenrolled_and_reenrolled(person, tmp_path):
    admin = person("admin")
    issued = admin.post(_url(), json=REQUEST)
    assert issued.status_code == 200
    original = issued.json()["token"]
    assert external_agents.unenroll(AGENT)
    external_agents.enroll(AGENT, "custom")
    assert agent_trust.credential_issuances(AGENT) == []
    assert not _bearer_digest()
    assert agent_for_token(original, "rest") is None

    replay = admin.post(_url(), json=REQUEST)
    assert replay.status_code == 409
    assert replay.headers["Cache-Control"] == PRIVATE
    assert "token" not in replay.json().keys()
    assert not _bearer_digest()
    assert agent_trust.credential_issuances(AGENT) == []
    rows = _issued_rows(tmp_path)
    assert len(rows) == 1
    _assert_audit_identity(rows[0])

    replacement = admin.post(_url(), json={**REQUEST, "issuance_id": "a" * 32})
    assert replacement.status_code == 200
    assert agent_for_token(replacement.json()["token"], "rest").id == AGENT
    assert len(_issued_rows(tmp_path)) == 2


def test_trust_change_audit_refusal_preserves_key_and_receipt_before_rotation(person, tmp_path, monkeypatch):
    admin = person("admin")
    issued = admin.post(_url(), json=REQUEST)
    assert issued.status_code == 200
    original = issued.json()["token"]
    original_digest = _bearer_digest()
    original_receipts = agent_trust.credential_issuances(AGENT)
    record = AuditLog.record
    attempts = []

    def refuse(log, event):
        if event.kind == EventKind.AGENT_TRUST_CHANGED:
            attempts.append(event.kind)
            raise AuditRefused("private pre-rotation audit refusal")
        return record(log, event)

    with monkeypatch.context() as patch:
        patch.setattr(AuditLog, "record", refuse)
        client = TestClient(admin.app, base_url=ORIGIN, headers=admin.headers, raise_server_exceptions=False)
        refused = client.post(_url(), json={**REQUEST, "issuance_id": "a" * 32})
    assert attempts == [EventKind.AGENT_TRUST_CHANGED]
    assert refused.status_code == 503
    assert refused.headers["Cache-Control"] == PRIVATE
    assert "token" not in refused.json().keys()
    assert "private pre-rotation audit refusal" not in refused.text
    assert _bearer_digest() == original_digest
    assert agent_trust.credential_issuances(AGENT) == original_receipts
    assert agent_for_token(original, "rest").id == AGENT
    assert len(_issued_rows(tmp_path)) == 1


def test_simultaneous_identical_requests_issue_one_key_and_one_signed_entry(person, tmp_path):
    ready = Barrier(2, timeout=10)

    def post():
        admin = person("admin")
        ready.wait()
        return admin.post(_url(), json=REQUEST)

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(post) for _ in range(2)]
        responses = [future.result(timeout=20) for future in futures]
    assert all(response.status_code in {200, 202} for response in responses)
    issued = [response for response in responses if "token" in response.json()]
    assert len(issued) == 1
    receipt = next(response for response in responses if "token" not in response.json())
    _assert_receipt(receipt, "issued" if receipt.status_code == 200 else "audit_pending")
    _assert_receipt(person("admin").post(_url() + "/recover", json=REQUEST), "issued")
    assert agent_for_token(issued[0].json()["token"], "rest").id == AGENT
    rows = _issued_rows(tmp_path)
    assert len(rows) == 1
    _assert_audit_identity(rows[0])


def test_approved_mint_can_resume_with_a_receipt_and_only_issues_one_key(person, tmp_path):
    signin_kit.configure(tmp_path, "[external_agents]\nmint_approval = true\n")
    admin = person("admin")
    start = admin.post(_url(), json=REQUEST)
    assert start.status_code == 409
    approval_id = start.json()["approval_id"]
    assert start.json()["status"] == "approval_required"
    assert not _bearer_digest()
    assert admin.post(_url() + "/recover", json=REQUEST).status_code == 404
    approval = _world().get_approval(approval_id)
    binding = decode_approval_detail(approval.detail)["binding_sha256"]
    decided = person("approver").post(
        f"/api/v1/approvals/{approval_id}/approve", json={"acknowledged": True},
        headers={"X-Second-Shift-Approval-Binding": binding},
    )
    assert decided.status_code == 204
    assert decided.headers["X-Second-Shift-Approval-State"] == "approved"
    resume = {**REQUEST, "approval_id": approval_id}
    issued = person("admin").post(_url(), json=resume)
    assert issued.status_code == 200
    token = issued.json()["token"]
    assert issued.json()["issuance_id"] == ISSUANCE
    _assert_receipt(person("admin").post(_url(), json=resume), "issued")
    _assert_receipt(person("admin").post(_url() + "/recover", json=REQUEST), "issued")
    second = admin.post(_url(), json={**resume, "issuance_id": "a" * 32})
    assert second.status_code == 409
    assert "token" not in second.json().keys()
    assert agent_for_token(token, "rest").id == AGENT
    rows = _issued_rows(tmp_path)
    assert len(rows) == 1 and rows[0]["mint_approval_id"] == approval_id
