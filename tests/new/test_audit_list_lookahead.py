"""The Audit index only formats the requested prefix, not its whole read tail."""
from __future__ import annotations

import json

import pytest

from maverick.audit import default_audit_log
from maverick.audit.events import AuditEvent
from maverick_dashboard import audit_page
from tests.new import test_audit_isolation_presentation as isolation
from tests.new import test_audit_live_expiry_presentation as expiry
from tests.new import test_audit_page as audit_tests

signing_key = audit_tests.signing_key
installation = audit_tests.installation


def _track_projection(monkeypatch):
    described = []
    original = audit_page.describe

    def track(row, **kwargs):
        described.append(row)
        return original(row, **kwargs)

    monkeypatch.setattr(audit_page, "describe", track)
    return described


@pytest.mark.parametrize(("page", "projections"), [(1, 3), (2, 5)])
def test_page_stops_projecting_at_lookahead_and_leaves_nonpage_read_unchanged(tmp_path, monkeypatch, page, projections):
    day = "2026-01-02"
    rows = [audit_tests._row("halt", day, minute) for minute in range(8)]
    audit_tests._write_day(tmp_path, day, rows)
    monkeypatch.setattr(audit_page, "audit_dir", lambda: tmp_path / "audit")
    monkeypatch.setattr(audit_page, "PAGE_SIZE", 2)
    monkeypatch.setattr(audit_page, "DAY_ROWS", len(rows))
    filters = audit_page.Filters(page=page)
    described = _track_projection(monkeypatch)
    baseline = audit_page.read(filters, want=page * 2)
    assert len(described) == len(rows)
    described.clear()

    result = audit_page.page_of(filters)
    assert len(described) == projections
    assert [entry["row"] for entry in result.entries] == [entry["row"] for entry in baseline.entries[(page - 1) * 2:page * 2]]
    assert result.has_next and baseline.has_next and result.truncated and baseline.truncated
    assert result.unreadable_days == baseline.unreadable_days == []


def test_rare_filter_still_finds_required_matches_across_days(tmp_path, monkeypatch):
    for day, matching in (("2026-01-01", {3, 7}), ("2026-01-02", {1})):
        rows = [audit_tests._row("external_action_screened", day, minute,
                                 external_agent="wanted" if minute in matching else "other") for minute in range(8)]
        audit_tests._write_day(tmp_path, day, rows)
    monkeypatch.setattr(audit_page, "audit_dir", lambda: tmp_path / "audit")
    monkeypatch.setattr(audit_page, "PAGE_SIZE", 2)
    filters = audit_page.Filters(group="agents", agent="wanted")
    baseline = audit_page.read(filters, want=2)
    described = _track_projection(monkeypatch)

    result = audit_page.page_of(filters)
    assert len(described) == 8 + 5
    assert [entry["row"] for entry in result.entries] == [entry["row"] for entry in baseline.entries[:2]]
    assert [entry["day"] for entry in result.entries] == ["2026-01-02", "2026-01-01"]
    assert result.has_next and not result.truncated and result.unreadable_days == []


@pytest.mark.parametrize("prefix", ["clean", "duplicate", "unreadable"])
@pytest.mark.parametrize("kind", ["isolation", "expiry"])
def test_formatting_cutoff_never_skips_signed_collisions_or_invalid_tail_rows(installation, monkeypatch, prefix, kind):
    path, _ = isolation._append(verb="release", isolation_mode=None)
    if kind == "isolation":
        path, newest = isolation._append()
    else:
        assert default_audit_log().record(AuditEvent(
            ts=audit_tests._ts("2026-01-02"), kind=expiry.KIND, agent="external_agents", goal_id=expiry.TASK,
            payload={"external_agent": expiry.AGENT, "occurred_at": expiry.EXPIRY,
                     "live_expiry_event_id": expiry.EVENT_ID},
        ))
        newest = json.loads(path.read_text(encoding="utf-8").splitlines()[-1])
    saved = path.read_text(encoding="utf-8")
    if prefix == "duplicate":
        path.write_text(json.dumps(newest) + "\n" + saved, encoding="utf-8")
    elif prefix == "unreadable":
        path.write_text("not a JSON row\n" + saved, encoding="utf-8")
    monkeypatch.setattr(audit_page, "PAGE_SIZE", 1)
    described = _track_projection(monkeypatch)

    result = audit_page.page_of(audit_page.Filters(), exact_access=lambda: None)
    assert len(described) == 2 and result.has_next
    entry, = result.entries
    assert entry["row"] == newest
    assert entry["entry_href"] == (audit_tests._entry_url(path, newest) if prefix == "clean" else None)
    assert result.unreadable_days == ([path.stem] if prefix == "unreadable" else [])
