"""Printable card text and control characters retain their existing treatment."""
import pytest

from maverick import approval_cards
from maverick.approval_cards import ApprovalCardError, _display_text, _label, _sha256


@pytest.mark.parametrize(("value", "label", "command"), [
    ("  Écrire  東京  ", "Écrire 東京", "  Écrire  東京  "),
    ("run\tcheck\nnext", "run check next", "run\tcheck\nnext"),
    ("show\u202e\u200b settings\x00\x7f", "show settings", "show settings"),
    ("first\u2028second", "first second", "firstsecond"),
])
def test_approval_text_keeps_visible_content_and_filters_controls(value, label, command):
    assert _label(value, "label") == label
    assert _display_text(value, "command") == command


@pytest.mark.parametrize("value", ["f" * 63, "f" * 65, "F" * 64, "０" * 64, "0" * 63 + "\n", 17])
def test_approval_commitments_reject_invalid_hashes(value):
    with pytest.raises(ApprovalCardError, match="lowercase SHA-256 digest"):
        _sha256(value, "commitment")
    digest = "0123456789abcdef" * 4
    assert _sha256(digest, "commitment") == digest


def test_approval_detail_decode_hashes_only_the_complete_binding(monkeypatch):
    card = approval_cards.build_approval_card(
        action="notifications.enable",
        summary="Enable notifications",
        target_label="Workspace notifications",
        target={"workspace": "test"},
        parameters={"enabled": True},
        parameter_summary=["Enable workspace notifications."],
        actor="user:reviewer",
        workspace="test",
        role="operator",
        authority_versions={"membership": "current"},
        input_versions={"request": "reviewed"},
        credential_versions={"connection": "verified"},
        budget={"maximum": 0},
        expires_at=200.0,
        known_effects=["Turns notifications on."],
        unresolved_assumptions=[],
        before="Notifications are off.",
        after="Notifications are on.",
        irreversible=False,
    )
    saved = approval_cards.encode_approval_detail(card)
    original_digest = approval_cards.digest
    commitments = []

    def digest(value):
        commitments.append(original_digest(value))
        return commitments[-1]

    monkeypatch.setattr(approval_cards, "digest", digest)
    assert approval_cards.decode_approval_detail(saved) == card
    assert commitments == [card["binding_sha256"]]
