"""Pydantic request/response models for the dashboard REST API.

Extracted verbatim from api.py to keep that module focused on routing.
Importing here changes no behavior: these are pure data schemas.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class TrustRevokeIn(BaseModel):
    """Revoke (or restore) a managed external agent without deleting it."""
    revoked: bool = True


class ExternalAgentIn(BaseModel):
    """Enroll (or re-enroll) a bring-your-own agent: one call writes the trust
    entry (inbound, with ceilings + expiry), the fleet-memory roster, and the
    platform/ownership metadata the /external-agents console shows."""
    id: str = Field(..., min_length=1, max_length=64)
    platform: str = Field(..., min_length=1, max_length=32)
    description: str = Field(default="", max_length=500)
    owner: str = Field(default="", max_length=200)
    # The owner's Entra object id, when they were chosen in the people picker.
    owner_object_id: str = Field(default="", pattern=r"^([0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12})?$")
    department: str = Field(default="", max_length=100)
    allow_tools: list[str] = Field(default_factory=list, max_length=128)
    deny_tools: list[str] = Field(default_factory=list, max_length=128)
    max_risk: str | None = Field(default=None, pattern="^(low|medium|high)$")
    max_dollars: float | None = Field(default=None, ge=0)
    max_wall_seconds: float | None = Field(default=None, ge=0)
    data_scopes: list[str] = Field(default_factory=list, max_length=64)
    expires_days: float | None = Field(default=None, gt=0, le=3650)
    # "monthly" resets the spend meter each calendar month (UTC); "total"
    # is a lifetime cap. allow_tools entries may carry the operator's risk
    # rating as "name:risk", which floors whatever the agent declares.
    # None keeps the agent's current period on re-enrollment ("monthly" for a new one).
    budget_period: str | None = Field(default=None, pattern="^(monthly|total)$")
    # The agent's record on its home platform, "<platform check>:<id>". None keeps
    # the stored link on re-enrollment and "" removes it.
    external_ref: str | None = Field(default=None, max_length=300)
    discovery_revision: str | None = Field(default=None, strict=True, min_length=64, max_length=64, pattern=r"^[0-9a-f]{64}$")
    enrollment_id: str | None = Field(default=None, strict=True, min_length=32, max_length=32, pattern=r"^[0-9a-f]{32}$")
    enrollment_mode: Literal["manual"] | None = None
    enrollment_edit_revision: str | None = Field(
        default=None, strict=True, min_length=64, max_length=64, pattern=r"^[0-9a-f]{64}$",
    )
    # The risk rating from which a person must approve this agent's actions ("" removes
    # it), and which starter rule set the form began from.
    approval_at: str | None = Field(default=None, pattern="^(low|medium|high|)$")
    starter: str | None = Field(default=None, max_length=32)


class ExternalEnrollmentRecoveryIn(BaseModel):
    """Resume one reviewed outside-agent enrollment."""

    enrollment_id: str = Field(strict=True, min_length=32, max_length=32, pattern=r"^[0-9a-f]{32}$")


class ExternalCredentialRecoveryIn(BaseModel):
    """Read back an access key issuance and finish its audit delivery."""

    surface: str = Field(default="rest", pattern="^(rest|a2a|grpc|mcp)$")
    issuance_id: str = Field(strict=True, min_length=32, max_length=32, pattern=r"^[0-9a-f]{32}$")


class ExternalCredentialIn(BaseModel):
    """Mint (or rotate) one per-surface bearer for an enrolled external agent.
    The response carries the token exactly once; it is never readable again.
    ``approval_id`` replays a step-up mint approval when ``[external_agents]
    mint_approval`` gates the mint (one approval mints exactly one token)."""
    surface: str = Field(default="rest", pattern="^(rest|a2a|grpc|mcp)$")
    approval_id: int | None = Field(default=None, strict=True, ge=1, le=2_147_483_647)
    issuance_id: str | None = Field(default=None, strict=True, min_length=32, max_length=32, pattern=r"^[0-9a-f]{32}$")


class HaltIn(BaseModel):
    reason: str = Field("manual via dashboard", max_length=200)
