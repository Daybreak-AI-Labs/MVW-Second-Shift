"""Fleet group choices must not depend on the visible roster page."""
from __future__ import annotations

import re

from maverick import agent_trust, external_agents, revocation, world_model
from maverick_dashboard import agent_control_plane_page
from tests.new import test_workspace_copilot as copilot_tests

person = copilot_tests.person
signing_key = copilot_tests.signing_key

_PAGE = "/agent-control-plane"
_API = "/api/v1/agent-control-plane"
_PROPOSAL = {"platform": "foundry", "verb": "suspend", "reason": "Review the overnight activity"}


def _group_options(html: str) -> dict[str, str]:
    group = html.split('id="acp-fleet-scope">', 1)[1].split("</select>", 1)[0]
    return dict(re.findall(r'<option value="([^"]*)">([^<]*)</option>', group))


def test_platform_review_from_first_page_finds_exact_off_page_agent(person):
    responder = person("responder")
    # Agent controls lists active native owners before enrolled outside agents.
    # Put every outside agent on page two, including a same-name Custom agent.
    world = world_model.open_world()
    for index in range(100):
        goal_id = world.create_goal("Fleet pagination fixture", owner=f"user:fleet-{index:03d}")
        world.set_goal_status(goal_id, "active")
    external_agents.enroll("helpdesk-foundry", "foundry", description="Help desk")
    before = copilot_tests.control_rows()

    for offset, present in ((0, False), (100, True)):
        response = responder.get(f"{_API}/snapshot", params={"offset": offset, "limit": 100})
        assert response.status_code == 200
        roster = response.json()["agents"]
        assert roster["offset"] == offset
        assert ("agent:helpdesk-foundry" in {row["principal"] for row in roster["items"]}) is present

    page = responder.get(_PAGE)
    assert page.status_code == 200
    assert _group_options(page.text) == {
        "": "Choose…",
        "workspace": "Everyone in this workspace",
        **{f"platform:{slug}": label for slug, label in external_agents.PLATFORMS.items()},
    }
    empty = responder.post(f"{_API}/bulk/select", json={**_PROPOSAL, "platform": "workday"})
    assert empty.status_code == 404
    assert empty.json()["detail"] == "No active agents or people match this group."
    review = responder.post(f"{_API}/bulk/select", json=_PROPOSAL)
    assert review.status_code == 200
    selection = review.json()
    assert selection["platform"] == "foundry"
    assert selection["principals"] == ["agent:helpdesk-foundry"]
    assert revocation.shared().revoked() == {}
    assert copilot_tests.control_rows() == before

    apply = responder.post(f"{_API}/bulk/actions", json={
        "verb": "suspend", "reason": _PROPOSAL["reason"], "selection": selection,
    })
    assert apply.status_code == 200
    assert apply.json()["audit_written"] is True
    assert tuple(revocation.shared().revoked()) == ("agent:helpdesk-foundry",)
    assert agent_trust.lookup("helpdesk").is_active()[0]
    assert agent_trust.lookup("helpdesk-staging").is_active()[0]
    leaf, = [row for row in copilot_tests.control_rows()[len(before):] if row["verb"] == "suspend"]
    assert leaf["principal"] == "agent:helpdesk-foundry" and leaf["sig"]


def test_fleet_group_options_unavailable_without_role_or_workspace(person, monkeypatch):
    viewer = person("viewer")
    response = viewer.get(_PAGE)
    assert response.status_code == 200
    assert _group_options(response.text) == {"": "Group actions unavailable"}
    assert 'id="acp-fleet-controls" disabled aria-disabled="true" data-role-disabled="true"' in response.text
    assert viewer.post(f"{_API}/bulk/select", json=_PROPOSAL).status_code == 403

    monkeypatch.setattr(agent_control_plane_page, "_workspace_scope", lambda: (False, ""))
    responder = person("responder")
    response = responder.get(_PAGE)
    assert response.status_code == 200
    assert _group_options(response.text) == {"": "Workspace unavailable"}
    assert 'id="acp-fleet-controls" disabled aria-disabled="true"' in response.text
