"""Read-only Outside agents need the native roster, not the enrollment controller."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from maverick import external_agents
from tests.new import signin_kit
from tests.new import test_roster_key_assets as keys

person = keys.person
signing_key = keys.signing_key
_ENROLLMENT_ASSET = "/static/second-shift-outside-agents.js"


class RosterMarkup(keys.PageMarkup):
    def __init__(self, body):
        self.enrollment = []
        self.filters = None
        self.filter_scripts = []
        self.actions = []
        self.reset_links = []
        self._link = None
        self._inline = None
        super().__init__(body)

    def handle_starttag(self, tag, attrs):
        super().handle_starttag(tag, attrs)
        fields = dict(attrs)
        if tag == "script" and urlsplit(fields.get("src", "")).path == _ENROLLMENT_ASSET:
            self.enrollment.append(fields)
        if tag == "script" and "src" not in fields:
            self._inline = fields
        if tag == "form" and fields.get("id") == "xa-filters":
            self.filters = fields
        if tag == "button" and fields.get("data-xa-connect"):
            self.actions.append(fields["data-xa-connect"])
        if tag == "a":
            self._link = fields.get("href")

    def handle_data(self, data):
        if self._link and data.strip() == "Show everything":
            self.reset_links.append(self._link)
        if self._inline is not None and "#xa-filters select" in data:
            self.filter_scripts.append(self._inline)

    def handle_endtag(self, tag):
        if tag == "a":
            self._link = None
        if tag == "script":
            self._inline = None


def _assert_enrollment_asset(page):
    from maverick_dashboard.app import static_url

    (script,) = page.enrollment
    assert "defer" in script and script.get("nonce")
    assert script["src"] == static_url("second-shift-outside-agents.js")
    assert urlsplit(script["src"]).query.startswith("v=")


def _assert_filter_nonce(page, response):
    (inline,) = page.filter_scripts
    assert inline.get("nonce")
    (source,) = [part.strip().split() for part in response.headers["Content-Security-Policy"].split(";")
                 if part.strip().startswith("script-src ")]
    assert f"'nonce-{inline['nonce']}'" in source


def test_native_filter_enhancement_does_not_depend_on_the_enrollment_controller():
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js is not installed")
    suite = Path(__file__).with_name("roster_filter_binding.cjs")
    result = subprocess.run([node, "--test", str(suite)], check=False, capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize("role", ["viewer", "governance_lead", "operator"])
def test_reader_can_filter_reset_and_open_exact_guide_without_enrollment_controller(person, role):
    external_agents.note_seen("helpdesk", kind="screen")
    external_agents.enroll("travel-guide", "copilot", description="Travel guide")
    client = keys.browser(person(role), role)
    response = client.get("/external-agents?level=added&platform=custom&connect=helpdesk-staging")
    assert response.status_code == 200, response.text
    page = RosterMarkup(response.text)
    assert page.filters and (page.filters["method"], page.filters["action"]) == ("get", "/external-agents")
    assert 'name="level"' in response.text and 'name="platform"' in response.text
    assert "Show these</button>" in response.text
    assert page.actions == ["helpdesk-staging"] and page.reset_links == ["/external-agents"]
    assert page.guide is not None and page.guide["data-open-id"] == "helpdesk-staging"
    assert any("data-xa-guide-key" in item and "disabled" in item for item in page.buttons)
    assert not any("data-xa-mint" in item for item in page.buttons)

    reset = client.get(page.reset_links[0])
    assert reset.status_code == 200, reset.text
    everything = RosterMarkup(reset.text)
    assert set(everything.actions) == {"helpdesk", "helpdesk-staging", "travel-guide"}
    assert not everything.reset_links and everything.guide is not None and "data-open-id" not in everything.guide
    assert not page.enrollment and not everything.enrollment
    _assert_filter_nonce(page, response)
    _assert_filter_nonce(everything, reset)


def test_signed_admin_can_still_load_deferred_versioned_enrollment_controller(person):
    response = keys.browser(person("admin"), "admin").get("/external-agents?connect=helpdesk-staging")
    assert response.status_code == 200, response.text
    assert 'id="xa-add"' in response.text
    page = RosterMarkup(response.text)
    _assert_enrollment_asset(page)
    _assert_filter_nonce(page, response)
    assert any(item.get("data-xa-mint") == "helpdesk-staging" and "disabled" not in item for item in page.buttons)
    assert page.guide is not None and page.guide["data-open-id"] == "helpdesk-staging"


def test_signed_admin_empty_roster_keeps_the_enrollment_controller(tmp_path, monkeypatch, request, signing_key):
    from maverick_dashboard.app import app

    stop = signin_kit.start(tmp_path, monkeypatch, request, signing_key)
    try:
        client = keys.browser(signin_kit.client_for(app, signing_key, "admin"), "admin")
        response = client.get("/external-agents")
        assert response.status_code == 200, response.text
        assert "No outside agents yet" in response.text and 'id="xa-add"' in response.text
        page = RosterMarkup(response.text)
        assert not page.actions
        _assert_enrollment_asset(page)
    finally:
        stop()


def test_disabled_connection_does_not_load_the_controller_or_enable_admin_keys(person, monkeypatch):
    monkeypatch.setenv("MAVERICK_EXTERNAL_AGENTS", "0")
    assert not external_agents.enabled()
    response = keys.browser(person("admin"), "admin").get("/external-agents")
    assert response.status_code == 200, response.text
    assert "Connection closed" in response.text and 'id="xa-add"' not in response.text
    page = RosterMarkup(response.text)
    assert not page.enrollment and not page.scripts and not any("data-xa-mint" in item for item in page.buttons)
    _assert_filter_nonce(page, response)
    guide_keys = [item for item in page.buttons if "data-xa-guide-key" in item]
    assert guide_keys and all("disabled" in item for item in guide_keys)
