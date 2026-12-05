"""An exact native Audit link proves one ordinary isolation, not current state."""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from maverick.audit import default_audit_log
from maverick.audit.events import AuditEvent
from tests.new import test_audit_page as audit_tests

signing_key = audit_tests.signing_key
installation = audit_tests.installation
app = audit_tests.app
person = audit_tests.person

_AGENT = "synthetic-helpdesk"
_PRINCIPAL = f"agent:{_AGENT}"
_REASON = "Private synthetic containment explanation"
_ACTOR = "user:synthetic-reviewer@example.test"


def _append(*, writer="control_plane", **changes):
    log = default_audit_log()
    fields = {"verb": "contain", "principal": _PRINCIPAL, "actor": _ACTOR,
              "ok": True, "detail": _REASON, "isolation_mode": "ordinary"} | changes
    assert log.record(AuditEvent(ts=audit_tests._ts("2026-01-02"), kind="control_plane_action", agent=writer, payload=fields))
    path = next(log.audit_dir.glob("????-??-??.ndjson"))
    row = json.loads(path.read_text(encoding="utf-8").splitlines()[-1])
    assert row["sig"]
    return path, row


def test_only_new_successful_ordinary_external_control_events_get_the_server_marker(monkeypatch):
    from maverick import agent_control_plane, agent_edr, audit

    written = []
    monkeypatch.setattr(agent_control_plane, "enabled", lambda **_: True)

    def write(_kind, **fields):
        written.append(fields)
        return True

    monkeypatch.setattr(audit, "audit_event", write)
    landed = True

    def fake_contain(*_args, **_kwargs):
        return SimpleNamespace(notes=[], failed=[], revoked=[_PRINCIPAL], contained=landed)

    monkeypatch.setattr(agent_edr, "contain", fake_contain)
    agent_control_plane.contain(_PRINCIPAL, reason=_REASON, actor=_ACTOR)
    agent_control_plane.contain(_PRINCIPAL, reason=_REASON, actor=_ACTOR, _revoked_at=1.0)
    agent_control_plane.contain("user:fixture", reason=_REASON, actor=_ACTOR)
    landed = False
    agent_control_plane.contain(_PRINCIPAL, reason=_REASON, actor=_ACTOR)
    assert [row.get("isolation_mode") for row in written] == ["ordinary", None, None, None]


def test_an_auditor_can_open_two_exact_isolations_but_copilot_keeps_its_allowlist(person, monkeypatch):
    from maverick.audit import signing

    first = _append()
    second = _append(detail="Another private explanation")
    _append(verb="release", isolation_mode=None)
    auditor = person("auditor")

    def no_chain_check(*_args, **_kwargs):
        pytest.fail("Opening ordinary Audit rows cannot trigger full chain verification.")

    with monkeypatch.context() as patch:
        patch.setattr(signing, "verify_chain", no_chain_check)
        listing = auditor.get("/audit", params={"agent": _AGENT})
        assert listing.status_code == 200
        for path, row in (first, second):
            href = audit_tests._entry_url(path, row)
            assert f'href="{href}"' in listing.text
            opened = auditor.get(href)
            assert opened.status_code == 200 and opened.headers["Cache-Control"] == "private, no-store"
            assert all(text in opened.text for text in ("Agent isolated", _AGENT, "Recorded", "Not checked yet",
                                                       f'{href}?verify=1'))
            assert all(text not in opened.text for text in (_ACTOR, _REASON, "Another private explanation", "Raw fields"))
            assert audit_tests._copilot_entry(auditor, path, row).status_code == 404
    path, row = first
    href = audit_tests._entry_url(path, row)
    assert "Entry verified" in auditor.get(href, params={"verify": 1}).text
    assert person("viewer").get(href).status_code == 403
    monkeypatch.setenv("MAVERICK_TENANT", "isolation-audit-neighbor")
    assert auditor.get(href).status_code == 404


@pytest.mark.parametrize("changes", [
    {"isolation_mode": None}, {"isolation_mode": "scheduled"}, {"timebox_id": "synthetic-timebox"},
    {"ok": False}, {"ok": 1}, {"verb": "release"}, {"principal": "user:fixture"}, {"principal": "*"},
    {"writer": "synthetic-unsupported-source"},
])
def test_other_or_unmarked_control_rows_have_no_exact_isolation_link(person, changes):
    path, row = _append(**changes)
    href = audit_tests._entry_url(path, row)
    auditor = person("auditor")
    assert href not in auditor.get("/audit").text
    assert auditor.get(href).status_code == 404


@pytest.mark.parametrize(("damage", "status"), [("unsigned", 404), ("signature", 409), ("duplicate", 409)])
def test_an_untrusted_or_ambiguous_isolation_has_no_link_or_detail(person, damage, status):
    path, row = _append()
    href = audit_tests._entry_url(path, row)
    original = path.read_text(encoding="utf-8")
    if damage == "unsigned":
        del row["sig"]
    if damage == "signature":
        row["sig"] = "0" * 128
    path.write_text(original + original if damage == "duplicate" else json.dumps(row) + "\n", encoding="utf-8")
    auditor = person("auditor")
    assert href not in auditor.get("/audit").text
    response = auditor.get(href)
    assert response.status_code == status
    assert "Agent isolated" not in response.text and _REASON not in response.text


def test_isolation_detail_is_withheld_when_requested_chain_check_fails(person, monkeypatch):
    from maverick.audit import signing

    path, row = _append()
    href = audit_tests._entry_url(path, row)
    auditor = person("auditor")

    def unavailable(*_args, **_kwargs):
        raise OSError("Fixture private diagnostic")

    with monkeypatch.context() as patch:
        patch.setattr(signing, "verify_chain", unavailable)
        response = auditor.get(href, params={"verify": 1})
        assert response.status_code == 503
        assert "Agent isolated" not in response.text and "Fixture private diagnostic" not in response.text
    assert "Entry verified" in auditor.get(href, params={"verify": 1}).text
