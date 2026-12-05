"""The signed Audit list reports the business expiry time without widening access."""
from __future__ import annotations

import json
import re
import time
from datetime import datetime, timezone

from maverick.audit import default_audit_log
from maverick.audit.events import AuditEvent
from tests.new import test_audit_page as audit_tests

signing_key = audit_tests.signing_key
installation = audit_tests.installation
app = audit_tests.app
person = audit_tests.person

KIND = "external_run_expiry_recorded"
AGENT = "support-east"
EXPIRY = datetime(2026, 1, 2, 3, 4, 5, tzinfo=timezone.utc).timestamp()
EVENT_ID = "a1" * 32
TASK = 123


def _write_expiry():
    log = default_audit_log()
    assert log.record(AuditEvent(ts=time.time(), kind=KIND, agent="external_agents", goal_id=TASK,
                                 payload={"external_agent": AGENT, "occurred_at": EXPIRY,
                                          "live_expiry_event_id": EVENT_ID}))
    day = next(log.audit_dir.glob("????-??-??.ndjson"))
    row = json.loads(day.read_text(encoding="utf-8"))
    assert row["sig"] and row["ts"] > row["occurred_at"]
    return day.stem, row


def test_signed_expiry_uses_business_time_and_never_offers_an_exact_permalink(person, monkeypatch):
    from maverick.audit import signing

    day, row = _write_expiry()
    url = f"/audit/entry/{day}/{row['hash']}"
    auditor = person("auditor")

    def no_implicit_check(*args, **kwargs):
        raise AssertionError("Loading Audit should not verify a signed day without a user's request.")

    with monkeypatch.context() as patch:
        patch.setattr(signing, "verify_chain", no_implicit_check)
        listing = auditor.get("/audit", params={"group": "agents", "agent": AGENT, "start": day, "end": day})
    assert listing.status_code == 200 and listing.headers["Cache-Control"] == "private, no-store"
    body = listing.text.split("<tbody>", 1)[1].split("</tbody>", 1)[0]
    assert "Run expired after it stopped checking in." in body
    assert "2 Jan 2026, 03:04:05 UTC" in body
    assert "Task #123" in body and "Recorded" in body
    assert "Outside agents" in body and re.search(rf"<td>{AGENT}</td>", body)
    assert "Second Shift" in body and "external_agents" not in body
    assert EVENT_ID not in body and url not in body and "Raw fields" not in body
    assert auditor.get("/audit", params={"person": "external_agents"}).text.count("Run expired") == 0
    assert auditor.get("/audit", params={"start": "2026-01-02", "end": "2026-01-02"}).text.count("Run expired") == 0
    assert auditor.get(url).status_code == 404
    assert auditor.get("/api/v1/workspace-copilot/audit-entry", params={"day": day, "row_hash": row["hash"]}).status_code == 404
    check = auditor.get("/audit/integrity")
    assert check.status_code == 200 and check.json()["state"] == "intact"


def test_expiry_respects_existing_audit_roles_and_the_current_workspace(person, monkeypatch):
    monkeypatch.setenv("MAVERICK_TENANT", "audit-expiry-first")
    _write_expiry()
    auditor, viewer = person("auditor"), person("viewer")
    assert AGENT in auditor.get("/audit").text
    assert (refused := viewer.get("/audit")).status_code == 403 and AGENT not in refused.text
    monkeypatch.setenv("MAVERICK_TENANT", "audit-expiry-second")
    other = auditor.get("/audit")
    assert other.status_code == 200 and AGENT not in other.text


def test_malformed_expiry_does_not_show_raw_identities_or_use_delivery_time_as_expiry(person, installation):
    day = "2026-02-04"
    fields = {"external_agent": AGENT, "goal_id": TASK, "occurred_at": EXPIRY,
              "actor": "user:raw-auditor@example.test", "live_expiry_event_id": EVENT_ID}
    invalid = [
        {"external_agent": "user:raw-agent@example.test"},
        {"occurred_at": True},
        {"occurred_at": str(EXPIRY)},
        {"occurred_at": 1e300},
        {"goal_id": "raw-goal"},
        {"writer": "user:raw-writer@example.test"},
    ]
    audit_tests._write_day(installation, day, [audit_tests._row(KIND, day, **(fields | change)) for change in invalid])
    response = person("auditor").get("/audit", params={"group": "agents"})
    assert response.status_code == 200
    body = response.text.split("<tbody>", 1)[1].split("</tbody>", 1)[0]
    assert body.count("Run expiry details could not be read.") == len(invalid)
    assert "Run expired after it stopped checking in." not in body
    assert all(value not in body for value in ("raw-agent", "raw-auditor", "raw-writer", "raw-goal", EVENT_ID,
                                              "Task #", "1970", "2 Jan 2026, 03:04:05 UTC"))
