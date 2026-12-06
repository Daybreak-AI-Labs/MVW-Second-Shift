"""Only authorized roster managers need the parser-blocking access key helper."""
from __future__ import annotations

import re
import shutil
import subprocess
import time
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from maverick.web_session import sign_session
from tests.new import signin_kit
from tests.new import test_workspace_copilot as copilot

person = copilot.person
signing_key = copilot.signing_key

_KEY_ASSET = "/static/second-shift-external-agent-key.js"
_CREDENTIALS = "/api/v1/external-agents/helpdesk-staging/credentials"


def browser(client, role):
    """Select the verified browser-session path, with the fixture's own secret."""
    del client.headers["Authorization"]
    now = time.time()
    client.cookies.set("ss_session", sign_session({"sub": role, "iat": now, "exp": now + 600}, signin_kit.SESSION_SECRET))
    return client


class PageMarkup(HTMLParser):
    def __init__(self, body):
        super().__init__()
        self.scripts = []
        self.buttons = []
        self.guide = None
        self.feed(body)
        self.close()

    def handle_starttag(self, tag, attrs):
        fields = dict(attrs)
        if tag == "script" and urlsplit(fields.get("src", "")).path == _KEY_ASSET:
            self.scripts.append(fields)
        if tag == "button":
            self.buttons.append(fields)
        if tag == "section" and fields.get("id") == "xa-connect":
            self.guide = fields


def _assert_key_helper(page):
    (script,) = page.scripts
    assert script.get("nonce")
    assert re.fullmatch(r"v=[0-9a-f]{8}", urlsplit(script["src"]).query)


def test_read_only_connect_guide_still_opens_and_checks_status_without_the_key_helper():
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js is not installed")
    suite = Path(__file__).with_name("connect_guide_binding.cjs")
    result = subprocess.run([node, "--test", str(suite)], check=False, capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize("role", ["viewer", "governance_lead", "operator"])
def test_signed_read_only_roster_keeps_the_connection_guide_without_key_helper(person, role):
    client = browser(person(role), role)
    exact = copilot.lookup(client, "helpdesk-staging")
    assert exact.status_code == 200
    connect = exact.json()["connect_href"]
    assert connect == "/external-agents?connect=helpdesk-staging"
    for target in (connect, "/external-agents"):
        answer = client.get(target)
        assert answer.status_code == 200, answer.text
        page = PageMarkup(answer.text)
        assert page.guide is not None
        assert page.guide.get("data-open-id") == ("helpdesk-staging" if "?connect" in target else None)
        assert page.guide.get("tabindex") == "-1"
        guide_keys = [button for button in page.buttons if "data-xa-guide-key" in button]
        assert guide_keys and all("disabled" in button and button.get("aria-disabled") == "true" for button in guide_keys)
        assert any(button.get("data-xa-connect") == "helpdesk-staging" for button in page.buttons)
        assert not any("data-xa-mint" in button for button in page.buttons)
        assert not page.scripts, "A non-manager's roster should not include the access key helper"
    assert client.post(_CREDENTIALS, json={"surface": "rest"}).status_code == 403


def test_signed_admin_roster_includes_the_key_helper_and_controls(person):
    answer = browser(person("admin"), "admin").get("/external-agents?connect=helpdesk-staging")
    assert answer.status_code == 200, answer.text
    page = PageMarkup(answer.text)
    assert page.guide is not None and page.guide.get("data-open-id") == "helpdesk-staging"
    _assert_key_helper(page)
    mint = [button for button in page.buttons if button.get("data-xa-mint") == "helpdesk-staging"]
    assert len(mint) == 1 and "disabled" not in mint[0]
    guide_keys = [button for button in page.buttons if "data-xa-guide-key" in button]
    assert guide_keys and all("disabled" not in button for button in guide_keys)


def test_signed_admin_empty_roster_still_includes_key_helper_for_enrollment(tmp_path, monkeypatch, request, signing_key):
    from maverick_dashboard.app import app

    stop = signin_kit.start(tmp_path, monkeypatch, request, signing_key)
    try:
        admin = browser(signin_kit.client_for(app, signing_key, "admin"), "admin")
        answer = admin.get("/external-agents")
        assert answer.status_code == 200, answer.text
        assert "No outside agents yet" in answer.text and 'id="xa-add"' in answer.text
        page = PageMarkup(answer.text)
        assert not any("data-xa-mint" in button for button in page.buttons)
        _assert_key_helper(page)
    finally:
        stop()


@pytest.mark.parametrize("role", ["admin", "viewer", "governance_lead"])
def test_signed_agent_detail_retains_its_asset_and_role_specific_control(person, role):
    answer = browser(person(role), role).get("/external-agents/helpdesk-staging")
    assert answer.status_code == 200, answer.text
    page = PageMarkup(answer.text)
    _assert_key_helper(page)
    (mint,) = [button for button in page.buttons if button.get("data-xa-mint") == "helpdesk-staging"]
    assert ("disabled" in mint) is (role != "admin")
    assert (mint.get("aria-disabled") == "true") is (role != "admin")
