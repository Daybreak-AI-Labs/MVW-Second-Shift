"""The signed Audit list reports the business expiry time without widening access."""
from __future__ import annotations

import json
import re
import time
from datetime import datetime, timezone

import pytest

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


def _lookup(client, day, row_hash):
    return client.get("/api/v1/workspace-copilot/audit-entry", params={"day": day, "row_hash": row_hash})


def test_signed_expiry_uses_business_time_and_offers_one_exact_permalink(person, monkeypatch):
    from maverick.audit import signing

    day, row = _write_expiry()
    url = f"/audit/entry/{day}/{row['hash']}"
    auditor = person("auditor")

    def no_implicit_check(*args, **kwargs):
        raise AssertionError("Loading Audit should not verify a signed day without a user's request.")

    with monkeypatch.context() as patch:
        patch.setattr(signing, "verify_chain", no_implicit_check)
        listing = auditor.get("/audit", params={"group": "agents", "agent": AGENT, "start": day, "end": day})
        opened = auditor.get(url)
        copilot = _lookup(auditor, day, row["hash"])
    assert listing.status_code == 200 and listing.headers["Cache-Control"] == "private, no-store"
    body = listing.text.split("<tbody>", 1)[1].split("</tbody>", 1)[0]
    assert "Run expired after it stopped checking in." in body
    assert "2 Jan 2026, 03:04:05 UTC" in body
    assert "Task #123" in body and "Recorded" in body
    assert "Outside agents" in body and re.search(rf"<td>{AGENT}</td>", body)
    assert "Second Shift" in body and "external_agents" not in body
    assert EVENT_ID not in body and f'href="{url}"' in body and "Raw fields" not in body
    assert auditor.get("/audit", params={"person": "external_agents"}).text.count("Run expired") == 0
    assert auditor.get("/audit", params={"start": "2026-01-02", "end": "2026-01-02"}).text.count("Run expired") == 0
    assert day != "2026-01-02"
    assert opened.status_code == 200 and opened.headers["Cache-Control"] == "private, no-store"
    assert all(text in opened.text for text in ("Task #123", "Expired", "Recorded", "Not checked yet", f'{url}?verify=1'))
    assert EVENT_ID not in opened.text and "Raw fields" not in opened.text
    assert copilot.status_code == 200 and copilot.headers["Cache-Control"] == "private, no-store"
    assert copilot.json() == {"label": "Run expired", "agent": AGENT, "when": "2026-01-02 03:04:05 UTC", "href": url}
    assert "Entry verified" in auditor.get(url, params={"verify": 1}).text
    check = auditor.get("/audit/integrity")
    assert check.status_code == 200 and check.json()["state"] == "intact"


def test_expiry_respects_existing_audit_roles_and_the_current_workspace(person, monkeypatch):
    monkeypatch.setenv("MAVERICK_TENANT", "audit-expiry-first")
    day, row = _write_expiry()
    row_hash = row["hash"]
    url = f"/audit/entry/{day}/{row_hash}"
    auditor, viewer = person("auditor"), person("viewer")
    assert AGENT in auditor.get("/audit").text
    assert (refused := viewer.get("/audit")).status_code == 403 and AGENT not in refused.text
    assert viewer.get(url).status_code == 403 and _lookup(viewer, day, row_hash).status_code == 403
    monkeypatch.setenv("MAVERICK_TENANT", "audit-expiry-second")
    other = auditor.get("/audit")
    assert other.status_code == 200 and AGENT not in other.text
    assert auditor.get(url).status_code == 404 and _lookup(auditor, day, row_hash).status_code == 404


def test_same_outside_agent_expiries_open_two_different_tasks(person):
    day, first = _write_expiry()
    log = default_audit_log()
    assert log.record(AuditEvent(ts=time.time(), kind=KIND, agent="external_agents", goal_id=TASK + 1,
                                 payload={"external_agent": AGENT, "occurred_at": EXPIRY + 40,
                                          "live_expiry_event_id": "a2" * 32}))
    latest = json.loads((log.audit_dir / f"{day}.ndjson").read_text().splitlines()[-1])
    auditor = person("auditor")
    html = auditor.get("/audit", params={"agent": AGENT}).text
    for row, task, other in ((first, TASK, TASK + 1), (latest, TASK + 1, TASK)):
        url = f"/audit/entry/{day}/{row['hash']}"
        assert f'href="{url}"' in html
        detail = auditor.get(url)
        assert detail.status_code == 200 and f"Task #{task}" in detail.text and f"Task #{other}" not in detail.text
        assert _lookup(auditor, day, row["hash"]).json()["href"] == url


@pytest.mark.parametrize(("damage", "status"), [("signature", 409), ("duplicate", 409), ("key", 503)])
def test_untrusted_or_ambiguous_expiry_cannot_open_or_be_linked(person, monkeypatch, damage, status):
    from maverick.audit import signing

    day, row = _write_expiry()
    path = default_audit_log().audit_dir / f"{day}.ndjson"
    row_hash = row["hash"]
    url = f"/audit/entry/{day}/{row_hash}"
    original = path.read_text()
    if damage == "signature":
        row["sig"] = "0" * 128
        path.write_text(json.dumps(row) + "\n", encoding="utf-8")
    elif damage == "duplicate":
        path.write_text(original + original, encoding="utf-8")
    else:
        monkeypatch.setattr(signing, "trusted_audit_public_keys", dict)
    auditor = person("auditor")
    table = auditor.get("/audit", params={"agent": AGENT})
    assert table.status_code == 200 and url not in table.text
    for reply in (auditor.get(url), auditor.get(url, params={"verify": 1}), _lookup(auditor, day, row_hash)):
        assert reply.status_code == status and "Task #123" not in reply.text and EVENT_ID not in reply.text
    if damage != "key":
        path.write_text(original, encoding="utf-8")
        assert _lookup(auditor, day, row_hash).status_code == 200


def test_explicit_chain_failure_withholds_signed_expiry_but_can_be_retried(person, monkeypatch):
    from maverick.audit import signing

    day, row = _write_expiry()
    url = f"/audit/entry/{day}/{row['hash']}"
    auditor = person("auditor")
    assert auditor.get(url).status_code == 200

    def unavailable(*args, **kwargs):
        raise RuntimeError("private verification diagnostic")

    with monkeypatch.context() as patch:
        patch.setattr(signing, "verify_chain", unavailable)
        refused = auditor.get(url, params={"verify": 1})
    assert refused.status_code == 503 and "Task #123" not in refused.text and "private verification" not in refused.text
    assert "Entry verified" in auditor.get(url, params={"verify": 1}).text


@pytest.mark.parametrize(("policy", "expected"), [('{"/audit":{"auditor":false}}', 403), ("unreadable policy", 503)])
def test_expiry_locator_obeys_current_strict_page_visibility_before_any_read(person, monkeypatch, policy, expected):
    from maverick import record_documents
    from maverick_dashboard import audit_page, ui_visibility

    day, row = _write_expiry()
    url = f"/audit/entry/{day}/{row['hash']}"
    auditor = person("auditor")
    assert _lookup(auditor, day, row["hash"]).status_code == 200
    record_documents.at(ui_visibility.store_path()).write_text(policy)

    def no_read():
        pytest.fail("The caller lacks current authority for the exact entry.")

    monkeypatch.setattr(audit_page, "audit_dir", no_read)
    for reply in (auditor.get(url), _lookup(auditor, day, row["hash"])):
        assert reply.status_code == expected and AGENT not in reply.text


def test_unsigned_and_duplicate_field_expiry_rows_never_offer_a_locator(person):
    day, row = _write_expiry()
    path = default_audit_log().audit_dir / f"{day}.ndjson"
    url = f"/audit/entry/{day}/{row['hash']}"
    original = path.read_text()
    auditor = person("auditor")
    for changed, expected in [
        (json.dumps({key: value for key, value in row.items() if key != "sig"}) + "\n", 404),
        ('{"goal_id":999,' + original[1:], 503),
    ]:
        path.write_text(changed, encoding="utf-8")
        assert url not in auditor.get("/audit").text
        assert auditor.get(url).status_code == expected
        assert _lookup(auditor, day, row["hash"]).status_code == expected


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
