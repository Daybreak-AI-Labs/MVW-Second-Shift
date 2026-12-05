"""The signed shell leaves the protected Copilot controller off the startup path."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from maverick import record_documents
from maverick_dashboard import ui_visibility
from tests.new import test_workspace_copilot as copilot_tests

person = copilot_tests.person
signing_key = copilot_tests.signing_key
ASSET = "/static/second-shift-workspace-copilot.js"


class Shell(HTMLParser):
    def __init__(self, html: str):
        super().__init__()
        self.scripts = []
        self.elements = {}
        self.feed(html)

    def handle_starttag(self, tag, attributes):
        fields = dict(attributes)
        if tag == "script" and fields.get("src"):
            self.scripts.append(urlsplit(fields["src"]).path)
        if element := fields.get("id"):
            self.elements[element] = fields


@pytest.mark.parametrize("route", ["/", "/external-agents", "/approvals"])
def test_signed_pages_offer_a_versioned_lazy_controller_without_starting_it(person, route):
    client = person("admin")
    answer = client.get(route)
    assert answer.status_code == 200
    shell = Shell(answer.text)
    launcher = shell.elements["workspace-copilot-launch"]
    assert launcher["aria-expanded"] == "false"
    assert "hidden" in shell.elements[launcher["aria-controls"]]
    assert ASSET not in shell.scripts
    assert "/static/second-shift-ui.js" in shell.scripts
    url = urlsplit(launcher["data-workspace-copilot-src"])
    assert url.path == ASSET and not (url.scheme or url.netloc or url.fragment)
    assert re.fullmatch(r"v=[0-9a-f]{8}", url.query)
    assert "script-src 'self' 'nonce-" in answer.headers["Content-Security-Policy"]


def test_hidden_copilot_stays_off_the_shell_and_script_never_becomes_public(person):
    client = person("viewer")
    record_documents.at(ui_visibility.store_path()).write_text(json.dumps({
        path: {"viewer": False} for path in ("/external-agents", "/approvals", "/audit", "/models")
    }))
    answer = client.get("/")
    assert answer.status_code == 200
    shell = Shell(answer.text)
    assert "workspace-copilot-launch" not in shell.elements
    assert "data-workspace-copilot-src" not in answer.text and ASSET not in shell.scripts
    # Asset sign-in and cache behavior do not depend on the page-rendering gate.
    versioned = ASSET + "?v=0abc0000"
    signed = client.get(versioned)
    assert signed.status_code == 200 and "javascript" in signed.headers["Content-Type"]
    assert "no-store" in signed.headers["Cache-Control"] and "public" not in signed.headers["Cache-Control"]
    anonymous = client.get(versioned, headers={"Authorization": ""}, follow_redirects=False)
    assert anonymous.status_code in {302, 303, 307, 401, 403}
    assert "javascript" not in anonymous.headers.get("Content-Type", "")


def test_loader_handles_first_open_retries_and_context_changes_without_an_api_call():
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js is not installed")
    suite = Path(__file__).with_name("workspace_copilot_loading.cjs")
    answer = subprocess.run([node, "--test", str(suite)], check=False, capture_output=True, text=True, timeout=15)
    assert answer.returncode == 0, answer.stdout + answer.stderr
