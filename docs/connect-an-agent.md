# Connect an agent

Second Shift governs agents that run on other platforms. This note covers the
guided path on the Outside agents page, what each platform needs, and the
starter rules offered when you add an agent. The page writes the same steps in
plain words next to each agent.

## The three levels

Every agent on the Outside agents page is at one of three levels:

- **Watched**: a platform check found it on its platform and nobody added it
  to Second Shift. It works outside your rules. Press **Add this agent**; the
  add form opens with its name, platform and platform record filled in.
- **Added**: added here, but Second Shift has not heard from it yet (no
  screening call and no run report).
- **Connected**: it has called Second Shift at least once. The roster shows when
  it was last heard from and whether that was a screening call or a run report.

The time is written at most once a minute per agent, so it can be up to a
minute behind the agent's latest call. Use the filters above the list to show
one level or one platform; the counts at the top always cover everyone.

## The guided path

In **Outside agents**, choose where the agent runs. Search for it in the list of
agents Second Shift found there, or enter its details manually. Choosing a
discovery fills in its name and the platform record, plus the description and
owner address when the platform supplies them. Review those details, choose a
starter rule set or set your own limits, then check the owner and department.
Review the agent ID and selected approval threshold before confirming with
**Add agent**.

To open the same review from Copilot, select **Platform discovery** and
enter the platform record shown on the watched agent's row. Select
**Open enrollment review** to start with that exact record. Agents with
the same name have separate platform records. When an agent ID is already
in use, the wizard proposes an available one.
If the cached discovery or its proposed ID changes, refresh Outside agents
and review the record again before adding it.

To edit an agent you already enrolled, enter its exact agent ID and continue
to **Review changes**. Check the current and proposed platform and record
before selecting **Update agent**. Leaving the platform record blank keeps
the current link. If the enrollment changes during review, refresh Outside
agents and review the current record before saving.

For Foundry, Second Shift uses the latest agent version's description and
reads the optional owner email from a metadata entry named `owner_email`.
[Foundry agent versions](https://ai.azure.com/api-reference/llm/agents/list-agents.md)

Administrators can choose **Add all found agents**, review the displayed list,
and apply one starter rule set. The review lists the proposed agent ID and
exact platform record for each discovery. The batch pauses at the first
unconfirmed enrollment and shows how many were added.

If the reply is interrupted or the enrollment is still saving its records, select
**Check enrollment** for that exact agent. This works for a new manually entered
agent and for a discovered agent. Keep the same tab to check after a refresh.
If the enrollment is still pending when you reopen Outside agents with the same
account and workspace, use **Enrollment to check** to select the saved attempt.
After the check confirms it, you can open its connection guide or review and
confirm the rest of the batch. If the page finds no matching result, refresh
Outside agents and review the current record before trying again.

After you add an agent (or press **Connect it** on its row) the page opens
three steps without leaving the page. You can also enter an enrolled agent's
exact ID in Copilot and choose **Open connection guide**.

1. **Create the access key.** It is shown once. Paste it where your platform
   keeps secrets, never into the agent's instructions. Creating another key
   replaces the first at once.
2. **Put the connection in your platform** (below).
3. **Waiting to hear from the agent.** The page asks every few seconds whether
   the agent has called. Run the agent once. When it calls, the page turns to
   **Connected** with the time and what was received. After about four minutes
   it stops and says so; press **Check again** to start over.

The question the page asks needs the view permission and returns only the
agent's level, when it was last heard from and what that call was.

Only an administrator can create an access key. If the installation requires
approval for this action, choose **Open approval** with the request number.
It opens just that request for review. An eligible approver must decide it.
Return to the same tab to check the decision, then review
the agent ID, the connection type and the effect on the old key before
confirming. Refreshing the page checks the request without issuing a key.

If issuance is interrupted, select **Check key result** in the same tab to
look up that issuance and finish recording its audit entry. A committed
rotation replaces the old key at once. Second Shift displays the new key
once, in the original response after its audit entry is confirmed. If that
response was lost or the audit was pending, complete the audit and confirm
a new rotation for a replacement.

Request a fresh approval for a key request opened before this version, so
the decision identifies the current enrollment.

## What to do on each platform

None of the steps below has been tested in a real tenant. They follow each
platform's documentation and Second Shift's own connection file. If a step does
not match what you see, the platform's screen has probably changed; the
connection file and the access key are the same in every case.

### Microsoft Foundry and custom agents

The agent calls the connection API over HTTPS with the access key as a bearer
key.

1. Download the connection file from the Outside agents page (an OpenAPI
   description, `second-shift-connection.json`).
2. Foundry: add it to the agent as an OpenAPI tool, with the key stored as a
   connection secret. Custom agents: call the two addresses from your own code.
3. Make the agent ask first. Before an action that changes something it calls
   the screening address and waits for an answer; when a task ends it reports
   the run.

The client kits wrap the same screening and run APIs for custom agents.
Foundry setup still needs verification in a real project.
[TypeScript kit](../kits/typescript/README.md) · [.NET kit](../kits/dotnet/README.md)

#### Live runs and check-ins

Wait for HTTP 201 before treating a run as active. Second Shift confirms the
start in its Audit trail before returning a run ID. If the reply is lost or
the server returns HTTP 503, the run may still be waiting for confirmation.
Do not treat that response as permission to begin work.

To recover safely, generate a unique non-secret `idempotency_key` for each
new live run and keep it with the original request. Use 1 to 128 letters,
numbers, dots, underscores, hyphens or tildes. On an uncertain reply, retry
the same request with that same key. An exact retry can return the original
run if it is still active. HTTP 409 means the request no longer matches an
available live run. Do not send a new key for the same work. Requests without
a key still work, but a lost reply for one cannot be recovered this way.

When an agent opens a live run, keep sending heartbeats at the interval in
the reply, even while waiting for a decision or doing a long step. If a
heartbeat says to stop, cancel running work where possible. The agent's
runtime handles cancellation. Second Shift does not cancel work on another
platform. Screening is still required before each action.

The default idle window is 60 seconds. Set `SECOND_SHIFT_ORPHAN_RECLAIM_SECONDS`
or `[world_model] orphan_reclaim_seconds` to choose a different window.
Zero turns off idle expiry, not containment or other stop decisions. Leave
room for network delays and the per-agent limit of 240 check-ins per minute
across all of its live runs. An unreadable window never authorizes a check-in.

When a run misses its deadline, the next check-in or first finish is refused.
The dashboard also saves overdue stops even if the agent never calls again.
In **Outside agents**, open the exact agent and look under **Live run status**.
Expired runs are not counted as completed tasks or charged as completed
runs. A previously recorded finish can still return its original result.

The saved stop takes effect before delivery to **Audit**. If audit storage
is temporarily unavailable, the run remains stopped and Second Shift retries
the same audit record. An auditor sees when the run expired separately from
when the record was written. Turning off idle expiry stops new expiry checks
but does not cancel delivery of stops already saved.

To try the flow locally, open a disposable live run with a sample agent and
leave it idle without taking any actions. After the check-in window, find
that agent in **Outside agents** or Copilot and check **Live run status**.
An auditor can filter **Audit** to the same agent under **Outside agents**.
Open **Exact entry** on the signed **Run expired** result to see its task,
expiry time and recording time. Save the address or paste it into Copilot's
**Audit entry** lookup from the same workspace. The exact entry is available
only to people who can open Audit. [Audit trail](home-and-audit-trail.md#audit-trail)

Finish in-flight runs before upgrading from a version that did not mark
live runs. An older run without a saved live-run mark is not assumed to
be live and is not changed by the idle timer. Check its Operating Record
before reporting work separately.

### Microsoft Copilot Studio

If an administrator has turned on the Copilot Studio gate for the agent's
environment (`[copilot_studio_gate] environments` in the settings file, which
names the environments the gate covers), there is nothing to do for each
agent: the page says so and no access key is needed. A missing, empty or
unreadable setting counts as "no gate". If the agent has no platform record
the page cannot tell which environment it is in; it says so and shows the
per-agent steps as well.

Without the gate, per agent: create the access key, then in Copilot Studio add
a tool from an OpenAPI file with the connection file and bearer-key sign-in,
and tell the agent in its instructions to use the screening tool before any
action that changes something. Not tested in a real Copilot Studio
environment, and the gate itself is described in its own notes.

### ServiceNow, Workday and other platforms

These use the connection API as above: call the screening address before each
risky action and the run address when a task ends, from a Flow Designer action
or REST message (ServiceNow), an integration or extend app (Workday), or the
platform's own way to call an HTTPS API. Keep the key in the platform's secret
store. Not tested in a real ServiceNow instance or Workday tenant.

## Starter rules

When you add an agent you can start from one of three sets of rules. They fill
the limits on the form and you can change any of them before saving; the
agent's record keeps which starter you began from. They are starting points
chosen by the developers of Second Shift, not policy: an administrator should
review them against your own rules.

| Starter | Riskiest action | A person approves | Monthly spending limit | Access keys last |
| --- | --- | --- | --- | --- |
| Customer-facing | Low | Medium or higher | $25 | 30 days |
| Internal helper | Medium | High | $100 | 90 days |
| Finance or HR data | Medium | Medium or higher | $25 | 30 days |

"A person approves" is a setting on the agent. Your organisation-wide setting
(`[actions] require_approval_at`) still applies and the stricter of the two
wins, so an agent's own setting can only ask for more approvals, never fewer.
