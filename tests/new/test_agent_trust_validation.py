"""Credential fields in trust entries have one ASCII control boundary."""
from __future__ import annotations

import pytest

from maverick.agent_trust import _agent_from_entry


@pytest.mark.parametrize("codepoint", [*range(0x20), 0x7F], ids=lambda codepoint: f"U+{codepoint:04X}")
def test_credential_rejects_every_ascii_control_in_the_middle(codepoint):
    assert _agent_from_entry({"id": "vega", "rest_token": f"before{chr(codepoint)}after"}) is None


@pytest.mark.parametrize("field", [
    "a2a_token", "grpc_token", "mcp_token", "rest_token", "jwt_issuer", "jwt_audience", "jwks_file", "hmac_secret_ref",
])
def test_all_credential_fields_keep_valid_unicode_and_refuse_controls(field):
    value = "start ~ \x80\x85\x9f\u00a0\u2028\u200fλ🧭 end"
    agent = _agent_from_entry({"id": "vega", field: value})
    assert agent is not None and getattr(agent, field) == value
    assert _agent_from_entry({"id": "vega", field: "before\x7fafter"}) is None


@pytest.mark.parametrize(
    "value",
    [None, False, 1, b"text", " text", "text ", "\u00a0text", "text\u0085", "λ" * 4097],
    ids=["null", "boolean", "integer", "bytes", "leading-space", "trailing-space",
         "leading-unicode-space", "trailing-unicode-space", "too-many-codepoints"],
)
def test_credential_keeps_type_edge_whitespace_and_length_rules(value):
    assert _agent_from_entry({"id": "vega", "rest_token": value}) is None


def test_credential_allows_empty_and_exactly_4096_unicode_codepoints():
    for value in ("", "λ" * 4096):
        agent = _agent_from_entry({"id": "vega", "rest_token": value})
        assert agent is not None and agent.rest_token == value
