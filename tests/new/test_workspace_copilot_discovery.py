"""Copilot opens the administrator's native review for one saved discovery."""
from __future__ import annotations

import json
import re
import time
from urllib.parse import urlencode

import pytest
from fastapi.testclient import TestClient

from maverick import agent_watch, external_agents, record_documents
from maverick_dashboard import ui_visibility
from tests.new import signin_kit

LOOKUP = "/api/v1/workspace-copilot/discovery"
ROSTER = "/external-agents"
FIRST = "foundry:project/production-invoices"
SECOND = "foundry:project/staging-invoices"
TITLE = "Invoice helper"
PRIVATE = "private, no-store"
WATCH_ON = '[agent_watch]\nenable = true\nplatforms = ["foundry"]\n'


class _SavedFoundry:
    name = "foundry"

    def __init__(self, _settings):
        pass

    def list_agents(self):
        pytest.fail("Discovery lookup must read the saved snapshot without contacting the platform.")


def _save_found(*references, title=TITLE):
    current = time.time()
    found = {reference.partition(":")[2]: {
        "name": title,
        "state": "enabled",
        "description": f"Review metadata for {reference}",
        "owner": "platform-owner@example.test",
        "first_seen_at": current - 60,
        "last_seen_at": current,
    } for reference in references}
    record_documents.at(agent_watch.store_path()).write_text(json.dumps({
        "version": agent_watch.SCHEMA_VERSION,
        "platforms": {"foundry": {"not_enrolled": len(found), "last_success_at": current}},
        "unenrolled": {"foundry": found},
        "agents": {},
    }))


@pytest.fixture(scope="module")
def signing_key():
    return signin_kit.new_key()


@pytest.fixture
def person(tmp_path, monkeypatch, request, signing_key):
    from maverick_dashboard.app import app

    stop = signin_kit.start(tmp_path, monkeypatch, request, signing_key)
    try:
        signin_kit.configure(tmp_path, WATCH_ON)
        agent_watch._load_watchers()
        monkeypatch.setitem(agent_watch._FACTORIES, "foundry", _SavedFoundry)
        _save_found(FIRST, SECOND)
        yield lambda name: signin_kit.client_for(app, signing_key, name)
    finally:
        stop()


def _lookup(client, external_ref=FIRST):
    return client.get(LOOKUP, params={"external_ref": external_ref})


def test_exact_saved_discoveries_with_same_title_open_distinct_native_reviews(person):
    admin = person("admin")
    viewer = person("viewer")
    store = record_documents.at(agent_watch.store_path())
    snapshot = store.read_text()
    for reference in (FIRST, SECOND):
        href = f"{ROSTER}?{urlencode({'add': reference})}#xa-add"
        prefilled = admin.get(href)
        assert prefilled.status_code == 200
        enrollment = re.search(r'id="xa-enrollment-data"[^>]*>(.*?)</script>', prefilled.text, re.S)
        assert enrollment and json.loads(enrollment[1])["prefill"] == reference
        assert f'value="{reference}"' in prefilled.text
        assert f'value="Review metadata for {reference}"' in prefilled.text
        read_only_page = viewer.get(href)
        assert read_only_page.status_code == 200
        assert 'id="xa-enrollment-data"' not in read_only_page.text

        response = _lookup(admin, reference)
        assert response.status_code == 200, response.text
        assert response.headers["Cache-Control"] == PRIVATE
        assert response.json() == {"id": reference, "label": TITLE, "platform": "Microsoft Foundry", "href": href}
        assert "platform-owner@example.test" not in response.text
        assert "Review metadata" not in response.text
    assert _lookup(viewer).status_code == 403
    anonymous = TestClient(admin.app, base_url=str(admin.base_url), follow_redirects=False)
    try:
        assert _lookup(anonymous).status_code in (401, 403)
    finally:
        anonymous.close()
    assert external_agents.roster() == []
    assert store.read_text() == snapshot


def test_discovery_lookup_rechecks_the_admins_visibility_for_the_native_page(person):
    admin = person("admin")
    url = _lookup(admin).json()["href"]
    record_documents.at(ui_visibility.store_path()).write_text(json.dumps({ROSTER: {"admin": False}}))
    response = _lookup(admin)
    assert response.status_code == 403
    assert FIRST not in response.text and "href" not in response.json()
    assert admin.get(url).status_code == 403


def test_malformed_missing_duplicate_and_overlong_references_never_echo_input(person):
    admin = person("admin")
    assert admin.get(LOOKUP).status_code == 422
    duplicate = admin.get(LOOKUP, params=[("external_ref", FIRST), ("external_ref", SECOND)])
    assert duplicate.status_code == 422
    assert FIRST not in duplicate.text and SECOND not in duplicate.text
    invalid = ("", "private input with no reference", "Foundry:project/invoices", " foundry:a", "foundry:",
               "foundry:project/secret \tvalue", "foundry:bad\x00id", "foundry:" + "y" * 512)
    for ref in invalid:
        response = _lookup(admin, ref)
        assert response.status_code == 422
        assert not ref or ref not in response.text
        assert "href" not in response.json()


def test_disabled_claimed_ambiguous_and_nonmatching_discoveries_share_one_refusal(person, tmp_path, monkeypatch):
    admin = person("admin")
    absent = _lookup(admin, "foundry:project/not-listed")
    assert absent.status_code == 404
    assert absent.headers["Cache-Control"] == PRIVATE

    signin_kit.configure(tmp_path, WATCH_ON.replace("enable = true", "enable = false"))
    checks_off = _lookup(admin)
    signin_kit.configure(tmp_path, WATCH_ON)
    with monkeypatch.context() as patch:
        patch.setenv("MAVERICK_EXTERNAL_AGENTS", "0")
        module_off = _lookup(admin)

    case_variant = "foundry:Project/production-invoices"
    mismatched = _lookup(admin, case_variant)
    _save_found(FIRST, SECOND, case_variant)
    ambiguous = _lookup(admin)
    _save_found(FIRST, SECOND)
    external_agents.enroll("claimed-invoice", "foundry", external_ref=case_variant)
    claimed = _lookup(admin)

    for response in (checks_off, module_off, mismatched, ambiguous, claimed):
        assert response.status_code == 404
        assert response.json() == absent.json()
        assert response.headers["Cache-Control"] == PRIVATE
    assert _lookup(admin, SECOND).status_code == 200


@pytest.mark.parametrize("store", ["config", "discovery", "enrollment", "visibility"])
def test_unreadable_lookup_dependencies_fail_closed_without_echo(person, tmp_path, store):
    admin = person("admin")
    sentinel = "private damaged saved content"
    if store == "config":
        signin_kit.configure(tmp_path, "[agent_watch\n" + sentinel)
    else:
        paths = {
            "discovery": agent_watch.store_path(),
            "enrollment": external_agents.registry_path(),
            "visibility": ui_visibility.store_path(),
        }
        record_documents.at(paths[store]).write_text("{" + sentinel)
    response = _lookup(admin)
    assert response.status_code == 503, (store, response.status_code)
    assert "no-store" in response.headers["Cache-Control"]
    assert sentinel not in response.text
    assert FIRST not in response.text and "href" not in response.json()


def test_platform_supplied_title_never_returns_secret_shaped_content(person):
    raw = "ghp_" + "TestingOneTwoThreeFourFiveSixSevenXyZ"
    _save_found(FIRST, title="Invoice helper " + raw)
    response = _lookup(person("admin"))
    assert response.status_code == 200
    assert raw not in response.text
    assert 0 < len(response.json()["label"]) <= 120


def test_secret_shaped_discovery_reference_never_returns_a_link(person):
    raw = "ghp_" + "TestingOneTwoThreeFourFiveSixSevenXyZ"
    ref = "foundry:project/" + raw
    _save_found(ref, SECOND)
    admin = person("admin")
    response = _lookup(admin, ref)
    assert response.status_code == 404
    assert response.json() == _lookup(admin, "foundry:project/not-listed").json()
    assert raw not in response.text
