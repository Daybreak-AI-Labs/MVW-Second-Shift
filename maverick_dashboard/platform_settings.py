"""Read models and setup instructions for the platform cards in administrator Settings.

Only connection metadata, fixed instructions, and counts reach the page. Test connection reads
a sample from the configured destination without changing the platform or discovery records.
"""
from __future__ import annotations

from datetime import UTC, datetime

from maverick import agent_watch, editable_settings, external_agents

_SETUP = {
    "entra_agent_id": (
        ("Grant AgentIdentity.Read.All to the Second Shift managed identity, or run the Azure registration "
         "script with --read-agent-identities and grant tenant administrator consent.",
         "https://learn.microsoft.com/en-us/graph/api/agentidentity-list?view=graph-rest-1.0"),
        ("For managed identity, assign the Microsoft Graph application role to the identity's service principal.",
         "https://learn.microsoft.com/en-us/entra/identity/managed-identities-azure-resources/how-to-assign-app-role-managed-identity-powershell"),
    ),
    "foundry": (
        ("Grant the Second Shift managed identity or app registration the Foundry User role at each project.",
         "https://learn.microsoft.com/en-us/azure/foundry/concepts/authentication-authorization-foundry"),
        ("Add the project endpoints to endpoints under [agent_watch.foundry] in your deployment file.",
         "https://learn.microsoft.com/en-us/azure/foundry/agents/quickstarts/prompt-agent"),
    ),
    "copilot_studio": (
        ("Create a Microsoft Entra app registration, or use the one created by the Azure registration script.",
         "https://learn.microsoft.com/en-us/power-apps/developer/data-platform/authenticate-oauth"),
        ("Add it as an application user with organization-wide read access to the Agent table in each environment.",
         "https://learn.microsoft.com/en-us/power-platform/admin/manage-application-users"),
        ("Add the Dataverse addresses to environments under [agent_watch.copilot_studio] in your deployment file.",
         "https://learn.microsoft.com/en-us/power-apps/developer/data-platform/reference/entities/bot"),
    ),
    "servicenow": (
        ("Create an OAuth client credentials integration and give its integration user read access to the "
         "AI Agent Studio tables, starting with the AI agent viewer role.",
         "https://www.servicenow.com/docs/r/platform-security/authentication/configure-an-oauth-client-credential-grant.html"),
        ("Add the original instance addresses to instances under [agent_watch.servicenow] in your deployment file.",
         "https://www.servicenow.com/docs/r/api-reference/rest-apis/c_TableAPI.html"),
    ),
    "workday": (
        ("Create an integration system user that can view the Setup: Agents domain. Register an API client "
         "with the Agent System of Record scope and generate a refresh token for that user.",
         "https://doc.workday.com/admin-guide/en-us/workday-ai/agents/external-agents/connect-custom-agents-to-external-agents-using-a2a.html"),
        ("Set region and tenant under [agent_watch.workday] in your deployment file.",
         "https://doc.workday.com/admin-guide/en-us/workday-ai/agents/workday-agent-gateway-for-partner-agents.html"),
    ),
}
_CONFIG_DETAILS = {
    "entra_agent_id": "Check the Entra sign-in settings in your deployment file.",
    "foundry": "Check the Foundry project endpoints and sign-in settings in your deployment file.",
    "copilot_studio": "Check the Dataverse environment addresses and sign-in settings in your deployment file.",
    "servicenow": "Check the ServiceNow instance addresses and sign-in settings in your deployment file.",
    "workday": "Check the Workday region, tenant alias and sign-in settings in your deployment file.",
}
_SHORT_NAMES = {"entra_agent_id": "Entra", "foundry": "Foundry", "copilot_studio": "Copilot Studio",
                "servicenow": "ServiceNow", "workday": "Workday"}
_FAILED = "The platform could not be read. Check the credentials, permissions and addresses, then test again."
_GOVERNANCE_OFF = "Outside-agent governance must be on before platform checks can run."
_HISTORY_UNREADABLE = "The last check could not be read. Check the records storage and try again."
_SETTINGS_UNREADABLE = "The saved settings could not be read. Check the settings storage and try again."


def _connection_setup(name: str) -> tuple[bool, str]:
    """Return whether anything is configured, and any instructions before a read can work."""
    try:
        table, explicit = agent_watch.platform_settings(name)
    except agent_watch.WatchConfigError:
        return True, _CONFIG_DETAILS[name]
    # Shared Microsoft credentials may be in use for another integration. An
    # address-based Microsoft platform needs its own deployment table first.
    shared_credentials = name in ("foundry", "copilot_studio")
    if table.get("use_managed_identity") is True and name in agent_watch.MANAGED_IDENTITY_PLATFORMS:
        from maverick.agent_watch_microsoft import managed_identity_ready

        if not managed_identity_ready():
            return True, "Attach the Second Shift managed identity in Azure Container Apps."
    else:
        missing = []
        present = False
        for key in agent_watch.CREDENTIAL_VARIABLES[name]:
            try:
                variable = agent_watch.env_name(table, key, name)
            except agent_watch.WatchConfigError:
                return True, f"Check the variable name for the {editable_settings._CREDENTIAL_WORDS[key]}."
            if editable_settings._variable_is_set(variable):
                present = True
            else:
                missing.append(editable_settings._CREDENTIAL_WORDS[key])
        if missing:
            who = _SHORT_NAMES[name]
            fields = ", ".join(f"the {who} {word}" for word in missing)
            configured = explicit or (present and not shared_credentials)
            return configured, f"Set {fields} in Key Vault or the deployment environment."
    try:
        agent_watch._build(name)
    except agent_watch.WatchError:
        return explicit or not shared_credentials, _CONFIG_DETAILS[name]
    return True, ""


def cards(settings: list[dict] | None = None, *, only: str | None = None) -> list[dict]:
    """Render the built-in cards with the effective settings, locks and safe check history."""
    if settings is None:
        section = next(section for section in editable_settings.describe()["sections"]
                       if section["id"] == "platform_checks")
        settings = section["settings"]
    by_key = {setting["key"]: setting for setting in settings}
    cfg = agent_watch.settings()
    global_setting = by_key["agent_watch.enable"]
    list_setting = by_key["agent_watch.platforms"]
    governance = external_agents.enabled()
    try:
        history = agent_watch._load_store()["platforms"]
    except agent_watch.AgentWatchStoreError:
        history = None

    settings_unreadable = bool(editable_settings.layer_problem())
    out = []
    for name, (title, keys) in editable_settings._PLATFORMS.items():
        if only is not None and name != only:
            continue
        prefix = f"agent_watch.{name}."
        listed = name in cfg["platforms"]
        active = governance and cfg["enable"] and listed
        configured, problem = _connection_setup(name)
        checked = None
        count = 0
        if settings_unreadable:
            status, reason = "Missing something", _SETTINGS_UNREADABLE
        elif history is None:
            status, reason = "Missing something", _HISTORY_UNREADABLE
        elif problem and (configured or listed):
            status, reason = "Missing something", problem
        elif problem:
            status, reason = "Not set up", "Open Set up for the credentials and permissions this platform needs."
        else:
            prior = agent_watch._dict(history.get(name))
            checked = agent_watch._stamp(prior.get("last_success_at"))
            if checked is not None and not 0 < checked < 253402300799:
                checked = None
            count = agent_watch._count(prior.get("listed"))
            if prior.get("last_error"):
                status, reason = "Missing something", _FAILED
            elif checked is not None:
                status = "Working"
                reason = ""
            else:
                status, reason = "Not set up", "Credentials are available. Test the connection to check permissions."

        lock = ""
        if not cfg["platforms_readable"] or cfg["problems"]:
            lock = "Check the platform list in the deployment file."
        elif list_setting["locked"]:
            lock = "The deployment controls which platforms are checked."
        elif not cfg["enable"] and global_setting["locked"] and not listed:
            lock = "The deployment has paused all platform checks."
        credentials = [{**by_key[prefix + key], "field": key,
                        "display": by_key[prefix + key]["value"] or agent_watch.CREDENTIAL_VARIABLES[name][key],
                        "word": editable_settings._CREDENTIAL_WORDS[key]}
                       for key in keys]
        out.append({
            "id": name, "title": title, "enabled": listed, "scheduled": active,
            "paused": listed and not active, "governance": governance, "checks_enabled": cfg["enable"], "lock": lock, "status": status, "reason": reason,
            "last_check": datetime.fromtimestamp(checked, UTC).strftime("%d %b %Y, %H:%M UTC") if checked else "",
            "agent_count": count, "steps": _SETUP[name], "credentials": credentials,
            "managed_identity": by_key.get(prefix + "use_managed_identity"),
            "switch_off": by_key.get(prefix + "allow_switch_off"),
            "test_available": governance and history is not None and not settings_unreadable,
            "test_unavailable": (_SETTINGS_UNREADABLE if settings_unreadable
                                 else _GOVERNANCE_OFF if not governance else _HISTORY_UNREADABLE),
        })
    return out


def test_result(name: str) -> dict:
    """Return a plain outcome for the selected platform, without provider replies or tokens."""
    if editable_settings.layer_problem():
        return {"ok": False, "message": _SETTINGS_UNREADABLE}
    _configured, problem = _connection_setup(name)
    if problem:
        return {"ok": False, "message": problem}
    try:
        agent_watch.test_connection(name)
    except agent_watch.AgentWatchStoreError:
        return {"ok": False, "message": _HISTORY_UNREADABLE}
    except agent_watch.WatchConfigError:
        return {"ok": False, "message": _CONFIG_DETAILS[name]}
    except agent_watch.WatchError as exc:
        return {"ok": False, "message": agent_watch._BUSY_REASON if str(exc) == agent_watch._BUSY_REASON else _FAILED}
    except Exception:  # provider failures can contain credentials or response details
        return {"ok": False, "message": _FAILED}
    return {"ok": True, "message": "Connected. Second Shift could read the agent list for the first configured location."}
