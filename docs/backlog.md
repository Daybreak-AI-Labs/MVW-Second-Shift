# Second Shift workflow backlog

This is the working backlog for the Second Shift project. The shipped product,
repository tests, and prior handoffs are the starting specification. A separate
reference product has not been named. Keep the shared glass design and give each
screen a clear primary action. The Copilot panel should stay compact on the right
and use the same permissions, inputs and validation as the manual workflow.

Exact enrolled-agent lookup and confirmed pause and resume are verified.
Exact lookup and in-panel decisions are available for screened outside-agent
requests. Continue with role-based governance verification and coverage for
other approval types. Ekko remains in the backlog at lower priority.
External access, deployments and material scope decisions
require authorization. Evaluate a separate AI asset inventory as a scope
decision before adding functionality beyond the existing roster and model register.

## Evidence and status

Every item needs three kinds of evidence before it can be marked verified.

1. Run relevant automated tests and cover the failure and retry paths.
2. Walk the workflow in the local browser with the roles that use it. Record
   manual and applicable Copilot results separately.
3. Check a clean startup or release build and confirm persisted data and
   completed actions survive a restart where applicable.

For each check, record the version tested, the role or backend, and the result.
Store links or exact test commands in this backlog. Prior PRs and reports
establish a baseline. They do not establish coverage for the current build.
Priority goes from P0 for the first workflow to P3 for deferred work.
An access-gated item stays open until an authorized environment is available.

## Current slice

### SS-01 · P0 · Find the exact enrolled agent

- **Outcome** — An authorized user can find the intended agent when display
  names overlap and open its detail page.
- **Acceptance** — Manual navigation and Copilot match the stable enrolled
  identifier, present the display label and identifier, and link to the exact
  authorized record. An unknown or inaccessible identifier cannot produce a
  record or an action. Recover cleanly after a failed request.
- **Manual coverage** — Verified. Outside agents and its detail page expose
  the stable identifier even for an agent with no description.
- **Copilot coverage** — Verified for exact enrolled-agent IDs. The browser
  opened the matching scorecard when two agents had the same description.
  A missing record, a read failure and a hidden route could not produce
  actions. A new find request recovered after a simulated read failure.
- **Evidence** — [Lookup and authorization tests](../tests/new/test_workspace_copilot.py).
  The signed viewer browser session and saved agent records survived process
  restart. The sample app also passed desktop and mobile lookup and focus
  checks.

### SS-02 · P0 · Pause or resume an enrolled agent

- **Outcome** — A responder can pause the intended agent and resume its work
  without changing a different record.
- **Acceptance** — Show the exact enrolled identifier, current state and
  proposed change before a write. Cancel leaves the record unchanged. Confirm
  uses the existing validation, role checks and audit. A stale, denied or
  failed request gives a clear result and cannot silently repeat the write.
  The resulting state is visible on reload and after restart.
- **Manual coverage** — Verified as a responder through Agent controls with
  the native pause and resume endpoints.
- **Copilot coverage** — Verified. A missing reason, cancellation and a
  changed enrollment during review sent no write. The native endpoint
  also refused a stale revision sent after confirmation. An interrupted
  write required a fresh lookup before retry.
- **Evidence** — [Native action and role tests](../tests/new/test_workspace_copilot.py)
  covered concurrent removal, same-ID replacement, a previously applied
  confirmation after a full pause and resume cycle, and an unavailable
  generation write on SQLite and PostgreSQL. In Chromium a signed
  responder received the native stale-review refusal, retried with a fresh
  record, and verified the pause and resume states after restart. Copilot
  requires the native audit receipt before showing a confirmed result.

### SS-03 · P0 · Verify permissions through both entry points

- **Outcome** — A person can see and act on exactly the records allowed by
  their assigned role.
- **Acceptance** — An administrator can manage the workspace, a responder can
  act on agents, an approver can decide eligible requests and a viewer can
  read the permitted pages without write actions. A restricted lookup or
  action fails closed. A revoked permission applies even when a confirmation
  panel is already open. Exercise failure handling and the backend-specific
  emergency-stop permissions.
- **Manual coverage** — A signed auditor could open agent history and Audit.
  The operator could control agents and decide approvals. The governance
  lead could do both. The three roles were checked against the same enrolled
  agent and two-person approval.
- **Copilot coverage** — A signed viewer could read an allowed agent and
  received 403 when calling native pause directly. Hiding Outside agents
  denied both exact detail and Copilot lookup. A signed responder could
  use the native and Copilot controls. Demoting a signed operator to auditor
  while confirmation dialogs were open blocked both actions and produced no
  receipt or state change. Restoring the role allowed a fresh review.
- **Evidence** — [Roles guide](sign-in-roles.md) ·
  [Copilot role and refusal tests](../tests/new/test_workspace_copilot.py) ·
  [Approval review tests](../tests/new/test_workspace_copilot_approve.py).
  Signed Chromium completed the two-person approval through the native
  page and Copilot. The same agent was paused and resumed through those
  two entry points. Restart preserved the sessions, approval and control
  state, and the matching audit entries.
  [Home and Models visibility](#one-hundred-and-eighty-ninth-local-verification-pass)
  also matched across native Home and Copilot after a cold restart.
- **Emergency stop** — In signed Chromium on shared PostgreSQL, the
  responder could pause and resume the enrolled agent and received 403 for
  both cluster stop and restore. The administrator completed both cluster
  actions through the native dialogs. Replacement workers read the correct
  stopped and restored states after separate restarts. On local SQLite, a
  signed responder stopped and restored work through the native dialogs,
  with the correct state after each restart. All four signed audit entries
  verified. See the
  [automated role matrix](../tests/new/test_narrow_roles.py) and the
  [header and banner proof](#sixty-third-local-verification-pass).
- **Copilot emergency stop** — Authorized readers can check current local
  or shared status and open the exact Agent controls section. The panel
  never writes, and the native permissions and confirmations still apply.
  See the [signed browser and database evidence](#one-hundred-and-sixteenth-local-verification-pass).

### SS-04 · P0 · Start and resume a testable local preview

- **Outcome** — A user can open a working local app with sample agents and
  requests and repeat the same workflow after restart.
- **Acceptance** — A clean startup becomes ready and loads clearly
  identified sample data. Saved records and completed
  test actions remain visible after restart. Trial instructions identify the
  roles and sample records needed for each path.
- **Manual coverage** — Preview started and basic navigation was exercised.
- **Copilot coverage** — Verified against the saved sample records after
  restarting the preview.
- **Evidence** — Both health endpoints returned 200 from a clean sample
  startup. The preview loaded six demo agents and four approval requests.
  Manual navigation, approval cancellation and responsive Settings worked.
  Separate signed-role starts also preserved completed pause and resume
  actions and approval decisions. The Cloud workspace keeps the sample app
  on loopback port 3000.
  [Required-signer startup readiness](#one-hundred-and-sixty-seventh-local-verification-pass) is verified without writing Audit or creating keys.
  The [enrollment write guard](#one-hundred-and-sixty-sixth-local-verification-pass) is verified separately.

## Try the local preview

1. In the Cloud desktop browser, go to `http://127.0.0.1:3000/`.
2. Open **Copilot** in the bottom right. Enter `resort-concierge` and select
   **Find agent**. **Open agent** opens the same scorecard as Outside agents.
   **Open connection guide** opens that agent's exact setup and connection status.
3. Enter a reason and select **Pause agent**. First cancel the confirmation
   to see the unchanged state. Confirm if you want to try the write on the
   sample agent, then use **Resume agent** to restore it.
   To test the limit review, select **Review limits**, enter a tighter value,
   and request the review. The confirmation shows the exact agent and each
   before-and-after value. Use **Cancel** to keep the sample's saved limits.
4. In **Approvals**, note a **Request #** on a waiting card. In Copilot, choose
   **Approval**, enter that number, and select **Find approval**. Use **Open
   approval** to reach only that request's native review. The four sample
   requests support **Review approval** and **Reject request** in Copilot. Review
   the ID, target, effect and any required acknowledgement. You can enter an
   optional reason when rejecting. Use **Cancel** to leave the sample pending
   or confirm to record your decision. A request that needs another approver
   stays pending.
   **Check decision** reconciles an interrupted confirmation.
   You can also open a one-card review under **Waiting for your decision** on
   **Home**. Use **See all waiting approvals** to return to the whole queue.
5. In Copilot, choose **Platform discovery** and enter
   `foundry:demo/invoicing/invoice-helper` or
   `foundry:demo/invoicing-stage/invoice-helper`. Both are named **Demo invoice
   helper**. **Open enrollment review** opens the selected record's native
   wizard. Both entries are synthetic saved discoveries for the offline
   preview.
6. In **Outside agents**, choose **Something else** and enter a new sample
   agent. Review the ID and rules before selecting **Add agent**. If the
   confirmation is interrupted, use **Check enrollment** in the same tab.
   After confirmation, enter that ID in Copilot and open its connection guide.
7. In **Agent controls**, find the new sample agent and choose **Isolate**.
   Enter a reason and compare the confirmation with its exact `agent:` ID.
   Cancel to leave it unchanged, or confirm to block its next request. To
   restore work, choose **End isolation** and review the same ID. Both saved
   actions appear in the Audit trail. With audit signing configured, open the
   new isolation's **Exact entry** as an auditor. It remains a record of the
   original event after **End isolation**. Copy its address into **Audit
   entry** in Copilot to find that saved event without changing the agent.
   To change the agent's state in Copilot, use the separate **Agent** card.
   Its controls are available to administrators who can open both
   **Outside agents** and **Agent controls**.
8. In **Agent controls**, choose **Check scheduled releases** to open the
   schedule list. It shows the exact agent, when its isolation is eligible to
   end, and its current status. Administrators can review **Run due releases**
   and cancel to leave every schedule unchanged. A deadline does not itself
   lift the isolation.
9. With a temporary sample agent isolated, choose **End isolation** in the
   group action form and select its group. Choose **Review group** to see the
   protected targets. Use **Cancel** to leave them unchanged, or confirm if
   those are the targets you want to release. The result lists each target
   separately.
10. Pause a temporary sample agent, then choose **Resume** in the group action
    form and select its group. **Review group** lists agents with ordinary
    pauses the app can verify. Cancel to leave them unchanged, or confirm to
    resume the listed pauses. The separate roster Pause, Resume and Undo
    buttons still apply to the selected records individually.
11. To try Fleet **Pause**, choose a sample group and enter a reason before
    selecting **Review group**. A platform such as **Microsoft Foundry** can
    be selected even when its agents are not on the current roster page.
    Confirm only the displayed IDs and reason, or cancel without changing
    the group. Editing the group or reason requires a new review. If there
    are no eligible targets, choose a different group. The result shows
    each target separately.
12. As an administrator, choose **Settings** in Copilot. Pick a named section
    or platform card, choose **Find in Settings**, then **Open Settings**.
    The panel opens at that exact heading. Any edit still uses the native
    confirmation and save controls.
13. Choose **Model** in Copilot, enter the exact name shown in Models and
    select **Find model**, then **Open model**. The original sample has no
    models, so use the [two-model walkthrough](model-drift.md#find-a-model-with-copilot)
    in a disposable local copy or an existing record in your workspace.
14. As an installation administrator, choose **Settings** in Copilot, then
    find **Access keys** and select **Review warning days**. Enter a proposed
    number from 0 to 365. The review shows the current and proposed warning
    windows and that the change applies across the installation. Cancel to
    keep the sample unchanged. The native **Access keys** row uses the same
    reviewed save. Neither path changes when a key expires or rotates a key.
15. When a disposable live run has expired and its signed audit row has
    arrived, open **Exact entry** on that result in Audit as an auditor.
    Check the agent, task, expiry time and recording time. To reopen the
    same result from elsewhere, paste its address into **Audit entry** in
    Copilot. The sample's viewer scorecard has no Audit link. [Live run
    walkthrough](connect-an-agent.md#live-runs-and-check-ins).
16. In **Approvals**, choose **Approve** on a sample card and check the
    action, request number and target in the confirmation. Cancel to keep
    the request waiting. If the count ever cannot be read after recording
    a vote, reopen Approvals for the current status. [Approval
    walkthrough](home-and-audit-trail.md#review-a-request).
17. Choose **Emergency stop** in the header to check which work would stop.
    Choose **Cancel** to leave the sample unchanged. When a disposable
    installation is already stopped, **Resume work** in the banner opens
    a separate confirmation. If the stop status changes during review,
    check the current status and open a new review. In **Agent controls**,
    **Last action** reports the current stop state separately from whether
    Audit recorded the request in the installation-wide trail.

The loopback preview uses synthetic data. The separate browser role check
uses signed administrator, approver, viewer and responder test sessions.

## Core governance verification

| Item and priority | User outcome and acceptance | Manual coverage | Copilot coverage | Evidence and status |
| --- | --- | --- | --- | --- |
| **SS-05 · P1 · Enroll and connect** | An administrator enrolls the intended agent from discovery or manual entry, reviews the starter rules, and connects the exact record. Cancel creates no agent. Handle duplicates, mismatched or revoked keys, bounded retries, and a live run that screens, waits for an approval if needed, sends a heartbeat and finishes. Verify records after restart. | Verified manual and discovered review, cancellation, saved settings, partial bulk retry, the native guide, REST connection, administrator rotation with a different approver, and live run and report persistence. New manual enrollment and discovery use exact recovery after an interruption. Editing a removed or replaced enrollment requires fresh review. Guarded enrollment review keeps the saved risk ceiling, approval threshold, owner pair and department unless the administrator explicitly changes them. | Verified exact discovery lookup as an administrator and exact guide navigation as viewer and administrator, including same-name records. Copilot can open a completed manual enrollment's exact guide. The native wizard handles review, confirmation and recovery. | [Connect an agent](connect-an-agent.md) · [Discovery API tests](../tests/new/test_workspace_copilot_discovery.py) · [Department review](#one-hundred-and-twenty-fifth-local-verification-pass) · [Owner review](#one-hundred-and-twenty-third-local-verification-pass) · [Risk ceiling review](#one-hundred-and-twenty-second-local-verification-pass) · [Approval threshold review](#one-hundred-and-twenty-first-local-verification-pass) · [Enrollment recovery and edit tests](../tests/new/test_discovery_enrollment_recovery.py) · [Credential approval tests](../tests/new/test_external_agent_credential_resume.py) · [Access-key Audit recovery](#one-hundred-and-eighty-first-local-verification-pass) · [Requester's Check approval proof](#one-hundred-and-eighty-third-local-verification-pass). Signed Chromium verified stale and colliding reviews, partial bulk completion, exact resume, and startup persistence. The [P0 enrollment Audit refusal fix](#one-hundred-and-sixty-sixth-local-verification-pass) prevents publication after Audit refuses. Signed SQLite and PostgreSQL verified the retry after signer recovery. |
| **SS-06 · P1 · Decide an approval** | An eligible approver opens the exact request, reviews its binding, and approves or rejects it. Cancel writes nothing. Check expiry, separate-approver rules, required acknowledgement, concurrent decisions and retry behavior. Verify the decision and its audit entry after restart. | Verified exact-card navigation, confirmation, cancellation, refusal and retry as signed approver and administrator. The full queue and exact cards for Factory and screened outside-agent requests explain when an accepted final decision is waiting for Audit. Unvoted and partial requests remain actionable. The full queue and exact access-key review both explain a saved vote waiting for Audit. A fresh key request keeps its native controls. | Verified exact lookup, native navigation, and in-panel approval and rejection of screened outside-agent requests. Exact Factory and screened outside-agent lookup show the same read-only pending-Audit status. Exact access-key lookup also shows the read-only Audit notice and links to native review. The panel shows the vote count while additional approvers are required. Optional rejection reasons survived interrupted delivery, retries and restart. Additional request types are open. | [Full queue access-key Audit proof](#one-hundred-and-eighty-second-local-verification-pass) · [Exact access-key Audit proof](#one-hundred-and-eighty-first-local-verification-pass) · [Stock queue, exact and Copilot proof](#one-hundred-and-eightieth-local-verification-pass) · [Exact review reuse proof](#one-hundred-and-seventy-sixth-local-verification-pass) · [Full-queue Audit notice proof](#one-hundred-and-sixty-first-local-verification-pass) · [Exact screened decision status](#one-hundred-and-fifty-first-local-verification-pass) · [Exact Factory decision status](#one-hundred-and-forty-third-local-verification-pass) · [Lookup tests](../tests/new/test_workspace_copilot_approvals.py) · [Approval tests](../tests/new/test_workspace_copilot_approve.py) · [Rejection tests](../tests/new/test_workspace_copilot_reject.py) · [Receipt and upgrade tests](../tests/core/test_approval_audit_outbox.py). Signed Chromium covered exact-record decisions, authorization, cancellation, quorum, audit delays, interrupted submission and restart. [Teams decision pass](#thirty-seventh-local-verification-pass) · [Locked review pass](#thirty-eighth-local-verification-pass). |
| **SS-07 · P1 · Control and audit activity** | Authorized responders or administrators limit, contain, release or stop work according to the existing policy. An auditor can find the exact state change and verify its audit record. Check denial, audit unavailability, active-run stop and restart. | Native **Limit**, **Isolate**, **End isolation**, confirmed checks for due releases, all four Fleet actions, and exact Audit navigation for signed Limit, run expiry, ordinary isolation, individually reviewed isolation release and reviewed outside-agent Pause and Resume receipts. Individual Pause and Resume are tracked in SS-02. Emergency stop role and restart checks are in SS-03. An automatic release runner remains open. | Exact per-agent Limit, Isolate and End isolation verified for review, confirmation, stale state and uncertain results. Exact signed Limit, run expiry, ordinary isolation, ended isolation and reviewed Pause and Resume lookups open their exact native records. Copilot can check the emergency stop and open the exact native section. Bulk actions and direct stop or resume in the panel remain open. | [Copilot Pause receipt proof](#one-hundred-and-thirty-fourth-local-verification-pass) · [Reviewed Pause receipt proof](#one-hundred-and-thirty-third-local-verification-pass) · [Native reviewed Resume receipt proof](#one-hundred-and-fifty-eighth-local-verification-pass) · [Copilot reviewed Resume receipt proof](#one-hundred-and-fifty-ninth-local-verification-pass) · [Isolation-ended receipt proof](#one-hundred-and-eighteenth-local-verification-pass) · [Copilot isolation proof](#sixty-second-local-verification-pass) · [Exact isolation evidence](#fifty-ninth-local-verification-pass) · [Exact expiry tests](../tests/new/test_audit_live_expiry_presentation.py) · [Native pass](#twenty-seventh-local-verification-pass) · [Audit lookup pass](#twenty-eighth-local-verification-pass) · [Limit pass](#twenty-ninth-local-verification-pass) · [Native isolation pass](#thirtieth-local-verification-pass) · [Copilot isolation pass](#thirty-first-local-verification-pass) · [Scheduled release pass](#thirty-second-local-verification-pass) · [Fleet release pass](#thirty-third-local-verification-pass) · [Fleet Resume pass](#thirty-fourth-local-verification-pass) · [Fleet Pause pass](#thirty-fifth-local-verification-pass) · [Fleet Isolate pass](#thirty-sixth-local-verification-pass) · [Roles guide](sign-in-roles.md). |
| **SS-08 · P1 · Set up platform checks and alerts** | An administrator finds the right Settings section, sees why an integration is unavailable, tests one read-only connection and saves allowed changes. Locked values, disabled platforms, failed requests and secret handling remain correct across reload and restart. | Signed desktop and mobile navigation and a native save across restart verified. Ordinary Save and Reset require reload and readback after an unconfirmed write. Installation administrators can review and save the access-key warning window without overwriting a newer save. The combined candidate confirms every affected platform before a paused schedule resumes. Per-platform test actions use the existing checks. | Exact section and platform navigation verified. Access-key warning days uses the same exact, confirmed edit as the native row. Other in-panel edits remain open. | [Platform schedule review](#one-hundred-and-twentieth-local-verification-pass) · [Settings draft recovery](#one-hundred-and-seventy-seventh-local-verification-pass) · [Unconfirmed Settings write proof](#one-hundred-and-sixtieth-local-verification-pass) · [Warning-days tests](../tests/new/test_reviewed_warning_days.py) · [Exact Settings and restart evidence](#fiftieth-local-verification-pass) · [Mock-provider baseline](https://github.com/Daybreak-AI-Labs/MVW-Second-Shift/pull/30). Live platform verification is separate. |
| **SS-09 · P2 · Track ownership, spend, drift and models** | Operators and owners can open the relevant agent, spend period, finding or model. Confirm baseline and acknowledgement changes under the proper role. Check month-end UTC accounting, missing data, retries and persistence. | Signed viewer access to Models and native My agents cards verified, including ownership after reassignment and restart. Ordinary Entra browser sign-in distinguishes linked owners who share an email. Owner notes, spend and drift are implemented. | Exact read-only Model and owned-agent lookups and native navigation verified, including linked ownership under the ordinary browser cookie. A signed Viewer can open the exact native Drift section from the Agent result. Dedicated finding lookup, spend paths, ownership edits and applicable confirmed actions remain open. | [Exact Drift link proof](#one-hundred-and-seventy-eighth-local-verification-pass) · [Browser sign-in proof](#one-hundred-and-twenty-fourth-local-verification-pass) · [Owned-agent proof](#seventy-fifth-local-verification-pass) · [Model lookup tests](../tests/new/test_workspace_copilot_models.py) · [Agent owners](agent-owners.md) · [Model drift](model-drift.md). [PR #31](https://github.com/Daybreak-AI-Labs/MVW-Second-Shift/pull/31) verified UTC month boundaries. |
| **SS-10 · P2 · Build, review and release an agent locally** | An administrator drafts, tests and submits an agent. The proper approver decides on the exact version. The released agent can be exported. Check failed tests, refusal, retry and restart persistence. Exercise the export page and build the generated packages locally where tools permit. | Signed browser proof covers editing, testing, submitting, direct navigation from a waiting tip to its exact approval, and refusal. Ordinary signed settlement, retention of a timely vote through delayed Audit, and no-key local Azure download are verified. Stronger branch-specific writer guards and live provider checks are separate. | Verified lookup and navigation to the exact native release card. In-panel release is open. | [Timely vote retention](#one-hundred-and-forty-second-local-verification-pass) · [Signed local release and export](#one-hundred-and-fortieth-local-verification-pass) · [Direct Factory approval link](#one-hundred-and-thirty-ninth-local-verification-pass) · [Signed Factory review](#fifty-sixth-local-verification-pass) · [Agent factory](agent-factory.md#what-was-not-tested) documents local package and stand-in tests. Live export is tracked separately. |
| **SS-11 · P3 · Verify private Ekko workflows** | An eligible user can manage consent, preview their own suggestions, stop or erase activity, and confirm another user cannot access it. Exercise withdrawal, retry and restart. | Ekko page and recorder hand-over are implemented. | Pending scope review for private work records. Keep the same ownership boundaries if included. | [Ekko](ekko.md#8-limits) and the [recorder checks](../recorder/README.md#what-was-run-and-what-was-not) document Linux fixtures. Real devices and load are separate items. |

The review binds the pending card, actor, decision round, confirmation
requirements and quorum state inside the native vote transaction. When
required, the acknowledgement is saved with the accepted vote and appears
in its signed audit record. **Check decision** reads the matching receipt
and may finish its audit delivery. An interrupted submission with no
recorded vote requires a fresh review and confirmation.

For SS-06, the optional rejection reason is saved with the accepted vote.
Native Approvals and Copilot ask for it during exact-request confirmation.
Cancellation sends no vote. A retry must preserve the first accepted reason,
and an auditor can read it in the decision entry after delivery. The external
status and Copilot receipt give the result without the reason. Additional
request types stay open. [Native rejection form](../maverick_dashboard/static/second-shift-approvals.js) ·
[Audit trail](home-and-audit-trail.md).

For SS-05, the access key flow checks the same approval after a refresh.
A viewer can open the guide and connection status. An administrator
confirms the exact agent and REST key change. A trust-change audit entry is
required before saving the new hash and issuance receipt together. **Check
key result** can finish delivering the credential-issued event after an
outage or restart. The original response provides the only copy of the
new key after audit delivery. If that response is lost, a fresh, reviewed
rotation supplies a replacement. [Credential issuance tests](../tests/new/test_external_agent_credential_audit_receipt.py) ·
[Storage tests](../tests/new/test_agent_trust_records.py).

For SS-05, the reviewing administrator can use **Check enrollment** to
finish a new manual entry or a platform discovery after an interrupted save
or a lost reply. The saved review reserves the agent ID and any exact
platform reference. Until enrollment completes, the agent stays off the roster,
is unavailable in Copilot, and cannot connect or receive a key. The same browser
tab can check a lost reply after refresh. The original administrator can reopen
a server-side pending attempt in a fresh tab after restart. Older trust records
created without a saved review still require separate reconciliation. The
native edit review shows the current platform and record and requires fresh
review if the linked enrollment was removed, replaced or changed before the
update.
[Trust staging tests](../tests/new/test_discovery_trust_stage.py) ·
[Enrollment recovery tests](../tests/new/test_discovery_enrollment_recovery.py).

For SS-05 and SS-07, **P1 · Recover an interrupted live-run completion**.
New finishes recover after a lost reply, spend or audit failure, or restart.
The same authorized enrollment repeats the same goal ID and exact result
without adding an episode, charge, or audit row. The live goal, steps,
episode and prepared receipt commit together. Spend is saved alongside its
acknowledgment, and the audit writer verifies the saved event before the reply
is confirmed. Another agent cannot recover the finish. The native scorecard
and Copilot navigation use the saved outcome. Copilot does not submit the
agent-protocol retry. No new approval or client key is needed.

Still open are old pending receipts without enough delivery evidence and
receipts whose goal was edited, reopened, or reassigned. Keep those refused
unless an authorized operator can reconcile the exact result without
repeating a charge or audit event. Run the .NET kit's retry tests when the
SDK is available. Do not infer an unconfirmed finish from report-only tests.
[Pending delivery verification](#forty-fifth-local-verification-pass) ·
[TypeScript retry guidance](../kits/typescript/README.md) ·
[.NET retry guidance](../kits/dotnet/README.md) ·
[Live-run tests](../tests/new/test_run_reports_and_links.py).

For SS-05 and SS-07, **P1 · Safely retry an interrupted live-run start**.
An enrolled agent must not receive an active run if its admission audit
could not be confirmed. The original path committed the live goal before
the audit write and ignored a false result. This local release uses a
durable admission receipt and an optional exact retry key.

- **Acceptance** — Keep the prepared run inactive until required audit is
  durably confirmed. A failed or uncertain response must not return a goal
  ID, and heartbeat and finish must not accept the prepared
  run. After a failed or lost acknowledgment, an exact keyed retry in the
  same enrollment resumes one run with one audit entry, including after
  restart and across a day boundary. Changed inputs and other enrollments
  cannot recover it. Recheck current containment and stop state at activation.
- **Manual coverage** — Verified on SQLite and encrypted PostgreSQL. The
  scorecard marks the run active only after confirmation. The original
  keyless request shape still works. A lost keyless response has no exact
  recovery, so clients should not blindly repeat it.
- **Copilot coverage** — A viewer can open the exact native scorecard and
  see the saved state. Copilot does not start agent-protocol runs.
- **Evidence** — [Start implementation](../maverick/external_agents.py) ·
  [Protocol tests](../tests/new/test_run_reports_and_links.py) ·
  [Restart evidence](#fiftieth-local-verification-pass). The TypeScript kit's
  retry tests passed. Executing the .NET kit tests remains open. Keep this
  distinct from finish retry.

For SS-05 and SS-07, **P1 · Expire live runs that stop checking in**. A
forgotten run should stop authorizing work when its heartbeat window elapses,
and its owner should see the resulting state. The baseline accepted a late
heartbeat after more than two seconds idle with a one-second window. The
new path accepts check-ins only for explicitly marked live runs and checks
the exact deadline before updating a heartbeat or completing a first finish.
The dashboard's timer persists the stop without an incoming request. The
scorecard shows the saved state and last check-in, also reachable through the
same exact agent lookup in Copilot. Other work with the same owner is not
inferred to be live, including work started before this marker existed.
Keep unmarked rows out of automatic expiry. Delivery to signed Audit is
separate from the Operating Record. The stop saves a pending audit receipt,
and a bounded worker retries it without making the expired run eligible
for work. Lost acknowledgment and restart recovery are verified, including
when no new run expires. No episodes, spend or historic events are inferred.
[Startup and timers](../maverick_dashboard/app.py) ·
[Outside agent lifecycle](../maverick/external_agents.py) ·
[Idle-run behavior](connect-an-agent.md#live-runs-and-check-ins) ·
[Expiry status verification](#forty-sixth-local-verification-pass) ·
[Audit delivery verification](#fifty-first-local-verification-pass).

For SS-08, exact Copilot navigation is separate from editing. A signed
administrator can open one Settings section or supported platform card
directly, with that panel displayed and focus at the selected heading.
Unknown cards and users without Settings access do not get a link. Fixed
section and platform IDs keep the lookup independent of credentials and
providers. Section lookup itself remains read-only. The Access keys card
offers one separate reviewed warning-days change to installation
administrators, with the same current-value check as the native save.
Other in-panel confirmations and live-provider checks remain open.
[Native Settings navigation](../maverick_dashboard/static/second-shift-settings.js) ·
[Settings tests](../tests/new/test_settings_page.py).

For SS-08, **P1 · Review the full effect of turning on a platform**.
Enabling a new platform while scheduled checks are paused can resume the
global schedule, but the prior confirmation named only the selected
platform. Show the effect on every enabled platform before the administrator
confirms. If another save changes that effect during review, refuse the
stale save and let the administrator review again. Cancel must change
nothing. Preserve existing permissions, locks and audit requirements.
Verify enabled and paused schedules, simultaneous edits, denied roles,
audit failure and retry. In a signed browser, test the native card and
Copilot's existing exact link across desktop, mobile and restart. No new
in-panel write or real provider is required. The combined local candidate
verified the exact scope. [Verification](#one-hundred-and-twentieth-local-verification-pass)
· [Platform editor](../maverick/editable_settings.py).

For SS-08 and SS-12, **P1 · Size the cost of saving a platform**. The
reviewed save from Paused builds the full Settings view to check each of
two affected settings, then again to return one card. Count that work on
a signed, offline fixture before changing it. If material, compare a
single-row projection against the current code with the same audit,
locks, result and clean restart. Time the complete response in both run
orders. The trial reduced work under the lock but did not improve
response time reliably, so it stayed off the preview. The existing
Round 4 browser benchmarks do not cover this route.
[Trial evidence](#one-hundred-and-eleventh-local-verification-pass).

For SS-05 and SS-10, **P1 · Keep a Factory release bound to its own
enrollment**. A Factory approver needs assurance that a first release
creates its own enrollment rather than changing an independent one with the
same ID. Review of the current code found a mismatch between the Factory
release preview and its shared enrollment write. This is not yet verified
in a local release fixture. Refuse an independent same-ID enrollment before
changing its settings, trust or key state. Verify this under the existing
enrollment lock, including when an independent enrollment is already present
at the point of settlement. Preserve retry after a partial save using exact
Factory ownership evidence, and allow later versions to update only their
original enrollment. Plan a private receipt for the exact approved version
and saved enrollment generation. Stage trust and the roster before activation,
checkpoint that same generation in Factory, and resume only the matching
step after an interruption. A later update must match the saved generation
in both stores and preserve existing keys, meters, and containment. A simple
collision refusal without a durable receipt would strand an interrupted first
release. A legacy pending enrollment without that evidence needs
reconciliation, not automatic adoption. Verify that same-ID and distinct-ID
settlements finish or refuse without deadlocking a small PostgreSQL pool.
If the required locks cannot be obtained, refuse before staging trust.
Native Factory release is the path to verify first. Check that a rollback
build cannot treat a private staged receipt as active trust or expose it
through ordinary enrollment recovery.
Before a writer can stage either record, administrator and responder
actions to restore access, reset spending, or remove an enrollment must
leave private reservations untouched, even when only one of the records
was saved. Confirm the refusal before any trust, gateway, revocation,
quarantine, or audit change, and confirm those actions still work on an
ordinary enrollment with the right permissions.
Retirement and export-time key creation also need that ownership check
before changing an enrollment. Verify those separately. In-panel release
remains open.
[Factory settlement](../maverick/factory/release.py) ·
[Existing enrollment writer](../maverick/external_agents.py).

For SS-06 and SS-10, **P1 · Show the existing Factory reviewer limits**.
The native release card and its status explain when the last editor or
submitter cannot approve, even if the installation permits self-approval
for other request types. Verify both ineligible roles and an unrelated
approver, with legitimate rejection and the existing server restrictions
unchanged. The browser and automated evidence is in the
[fifty-sixth verification pass](#fifty-sixth-local-verification-pass).
[Approval display policy](../maverick_dashboard/approval_decisions.py) ·
[Factory role tests](../tests/new/test_agent_factory.py).

For SS-09, **P2 · Open the exact owned agent in My agents**. An eligible owner
should be able to find the stable ID in Copilot and open its current native
card with attention, spend and status. The lookup is read-only. Reuse the
native page's verified identity, workspace, visibility and strict roster
checks. Copilot should expose only the record ID, label and local link, and
the page must filter again if ownership changed. Verify same-name records,
nonowners, unreadable trust, and a saved record after restart. This is separate
from the general agent scorecard, spend and drift navigation.
[Native page](../maverick_dashboard/templates/my_agents.html) ·
[Owner checks](../tests/new/test_my_agents_page.py) ·
[Verified local release](#seventy-fifth-local-verification-pass).

## Release, load and external verification

| Item and priority | User outcome and acceptance | Coverage | Evidence and status |
| --- | --- | --- | --- |
| **SS-12 · P1 · Match the browser and agent speed gates** | An operator can rely on the Round 4 limits on target hardware. At the documented CPU and memory, every serial page and agent call takes under 200 ms. With 500 active people and 100 agents, 95% of pages take under one second and there are no failed page or Teams requests. With 100 simultaneous arrivals, 95% take under two seconds. Repeat and report mixed live traffic and 500 simultaneous arrivals separately. | Manual browser and agent workloads have benchmark coverage. Copilot exact navigation is covered in signed browser checks. Its latency under load is pending. | Three prior hosted runs passed the gates. The dashboard has an opt-in for per-worker listeners. In matched local trials it lowered 500-arrival mixed p95 from 11.25–11.70 s to 8.11–8.37 s and steady page p95 from 126 to 85 ms. A later serial fix cut Teams p95 from 500 to 172 ms. Every ordinary serial call met 200 ms in one run, and the instrumented repeat still had misses. The signed-page snapshot comparisons cut the 500-arrival slowest page p95 to 7.51–8.08 s. The combined cookie read reduced observed session leases from two to one. Shared-listener accept caps failed to improve the 500-arrival p95 reliably. Combining policy checks with rendering lowered the matched 500-arrival p95 by 125–609 ms. With four display slots per worker, per-worker listeners lowered the slowest page p95 from 8.00 to 6.98 seconds and from 8.09 to 6.44 seconds. The narrower Teams status read was faster in four comparisons and kept both audit writes and the current card read. The locked review removed two PostgreSQL statements from each timed Teams vote. Demand loading removed one signed request and about 10 KB of transferred data from visits that leave Copilot closed, with mixed paint timings. The latency item and release verification under separate resource caps remain open. [Copilot startup measurements](mvw-performance.md#workspace-copilot-at-first-use) · [Locked vote measurements](mvw-performance.md#locked-vote-review-without-a-bound-tally) · [Teams measurements](mvw-performance.md#teams-vote-progress-and-current-card) · [Four-slot listener trials](mvw-performance.md#per-worker-listeners-with-four-display-slots) · [Shared TCP write trials](mvw-performance.md#tcp-write-delay-with-a-shared-listener) · [Policy check trials](mvw-performance.md#policy-checks-before-rendering) · [Shared listener trials](mvw-performance.md#connection-acceptance-on-the-shared-listener) · [Round 4 targets](../handoff/codex-round-4.md) · [Hosted load results](deploy-azure.md#local-load-check) · [Matched opt-in trial](mvw-performance.md#opt-in-listeners-on-the-dashboard-launcher) · [Serial Teams results](mvw-performance.md#serial-teams-decisions) · [Approval-state trials](mvw-performance.md#approval-state-after-a-teams-decision) · [Socket and text trial](mvw-performance.md#text-validation-and-worker-sockets) · [Signed-page trial](mvw-performance.md#signed-page-snapshots) · [Signed session trial](mvw-performance.md#signed-session-and-revocation-reads) · [Read-only key asset proof](#one-hundred-and-fifty-second-local-verification-pass) · [Read-only enrollment asset proof](#one-hundred-and-fifty-third-local-verification-pass). Each change removed a separate request per fresh read-only roster visit. [Retained approval history trial](#one-hundred-and-fifty-fourth-local-verification-pass) and [Undo lookup trial](#one-hundred-and-fifty-fifth-local-verification-pass) reduced dense exact SQLite HTTP medians on indexed disposable copies. [Upgrade and write trial](#one-hundred-and-fifty-sixth-local-verification-pass) verified SQLite backup and rollback and faster dense writes. [Shared Copilot preview proof](#one-hundred-and-fifty-seventh-local-verification-pass) removed one undo-round read and improved dense exact HTTP with the unchanged schema. [Full-queue terminal index trial](#one-hundred-and-sixty-second-local-verification-pass) improved dense SQLite reads but missed the sparse tail guard. The index was not shipped. The [restricted PostgreSQL trial](#one-hundred-and-sixty-third-local-verification-pass) verified a terminal index seek in both forced prepared modes and preserved workspace isolation. The [current PostgreSQL trial](#one-hundred-and-ninety-fourth-local-verification-pass) verified the mint-inclusive seek and 192 signed pages. It missed the dense full-page tail guard, so the index stayed out. The [stock page phase comparison](#one-hundred-and-ninety-fifth-local-verification-pass) matched all 96 signed pages but did not isolate a repeatable dominant phase. The [pending-card split](#one-hundred-and-ninety-sixth-local-verification-pass) matched 128 responses and found no qualified reason to change the transaction or decode. The [current 100-arrival baseline](#one-hundred-and-ninety-seventh-local-verification-pass) returned all 200 local originals in under two seconds across two fresh apps, with intact signed records. Hosted qualification remains open. The [stock shared-listener steady baseline](#one-hundred-and-ninety-eighth-local-verification-pass) met the local 500-user and 100-agent threshold with zero failed page or Teams requests and exact cold readback. The [current serial reference](#one-hundred-and-ninety-ninth-local-verification-pass) kept all 288 complete originals strictly under 200 ms with the stock shared listener. The [completed-report phase trace](#two-hundredth-local-verification-pass) verified 48 exact signed report Audit entries and found the extra locked ledger read too small for the proposed trial. The [stock shared-listener 100-arrival check](#two-hundred-and-first-local-verification-pass) completed all 200 original responses in under two seconds. The completed-report pipeline did not earn a change; real interruption, metering, same-key races and signed cold receipts matched. The [stock 500-arrival check](#two-hundred-and-second-local-verification-pass) completed every response with a 7.12–8.07 s overall p95. Its separate worker trace missed calibration and remains descriptive. The [exact pending Teams navigation](#two-hundred-and-fourth-local-verification-pass) verified signed browser navigation and native cold readback and saved 8.66–9.29 ms in the 26-card queue, while the sparse case was slower. The [exact Copilot read trial](#two-hundred-and-fifth-local-verification-pass) reduced the Admin result from two scoped reads to one in a detached candidate, but no complete-body gain was qualified. The [matched light worker check](#two-hundred-and-third-local-verification-pass) kept all 2,000 originals but did not reproduce the heavier skew or qualify timing in both orders. The [reduced signed mixed-workload baseline](#one-hundred-and-sixty-fourth-local-verification-pass) completed all 505 logical operations and verified cold readback on historical `d6d01c0`. The [current-build matched workload](#one-hundred-and-sixty-fifth-local-verification-pass) completed the same 505 operations and verified cold readback. Local latency moved in both directions. The [100-arrival same-build diagnostic](#one-hundred-and-sixty-eighth-local-verification-pass) returned 100 valid pages strictly under two seconds in both fresh local arms. The [500-person and 100-agent steady diagnostic](#one-hundred-and-sixty-ninth-local-verification-pass) returned all 2,000 pages strictly under one second with no failed page or Teams requests. All 400 run reports and five signed Teams denials survived a cold app restart. The [same-build serial diagnostic](#one-hundred-and-seventieth-local-verification-pass) returned all 144 valid bodies strictly under 200 ms, including every call in the first four rounds. The [500-arrival diagnostic](#one-hundred-and-seventy-first-local-verification-pass) returned all 500 pages in both untouched runs, but the worst page p95 was 6.61–6.84 seconds. Paired measurements in a separate observer put most of the slow tail before display-slot acquisition. The [signed roster CPU profile](#one-hundred-and-seventy-second-local-verification-pass) found more CPU in Approvals card preparation and the Outside agents template than in roster decoding. Two strict JSON changes showed no material gain and were not shipped. The [approval preparation profile](#one-hundred-and-seventy-third-local-verification-pass) located most queue CPU in exact card decoding and validation. A scratch scan optimization saved about 1.46 ms per 26-card queue in process. The [stock scanner qualification](#one-hundred-and-eightieth-local-verification-pass) held the change because its scope included protected validation. The unchanged queue returned all 32 signed local reads at 28.27 ms p95. The [100-row Outside agents test](#one-hundred-and-seventy-fourth-local-verification-pass) measured 4.70 ms median CPU in the native row loop. An exact-output scratch patch removed 1.78–1.82 ms in isolated rendering. The [signed native comparison](#one-hundred-and-seventy-fifth-local-verification-pass) then found higher whole-worker CPU and slower p95 in both orders, so the patch was not promoted. Native and Copilot browser navigation passed after cold restart. The [exact review reuse pass](#one-hundred-and-seventy-sixth-local-verification-pass) removed one validation per screened exact read. Native local p95 improved in both orders. Copilot p95 was mixed. The [Administrator Home Trust read pass](#one-hundred-and-seventy-ninth-local-verification-pass) removed a standalone PostgreSQL read with identical signed output. Local CPU was lower in both orders and p95 was mixed. [Signed checkout matrix](#one-hundred-and-eighty-fourth-local-verification-pass) separated notice and signoff progress on physical PostgreSQL. Both were needed only for open or mixed authorized queues in the observed cases. The reads stayed separate. The [current 500-arrival slot-phase diagnostic](#one-hundred-and-eighty-fifth-local-verification-pass) completed every response in three arms. In the observed arm, slot wait dominated slow requests and almost all occupied slot time came before ASGI emission. The [Home worker-phase diagnostic](#one-hundred-and-eighty-sixth-local-verification-pass) joined every original and located more p95 elapsed time in Home data assembly than in dispatch, template rendering or gzip individually. Database, lock and scheduling causes inside that span remain open. The [Home database and lock trace](#one-hundred-and-eighty-seventh-local-verification-pass) matched all 167 Home requests. Models was a larger measured lead than revocation lock acquisition or pool checkout. The [Home Models pipeline trial](#one-hundred-and-eighty-eighth-local-verification-pass) kept the live checks but did not qualify as faster. The [current signed browser journey](#one-hundred-and-ninetieth-local-verification-pass) identified a repeatable post-response roster paint tail. [Separate paint traces](#one-hundred-and-ninety-first-local-verification-pass) matched the ordinary visits but did not reproduce that tail. The [full-journey selective capture](#one-hundred-and-ninety-second-local-verification-pass) caught two long windows around shared UI startup in one block, with no repeatable specific cause across both. The [quiet renderer-rate comparison](#one-hundred-and-ninety-third-local-verification-pass) observed one long normal-rate visit but the tail and p95 were not stable across repeats. The [exact-wheel listener comparison](#two-hundred-and-sixth-local-verification-pass) kept the shared default. All 2,000 originals succeeded, but opt-in tails were slower in both orders and one order missed the offer placement guard. The [exact Operating Record stock diagnostic](#two-hundred-and-seventh-local-verification-pass) found another full PostgreSQL read and strict decode before projecting history. The [paired candidate check](#two-hundred-and-eighth-local-verification-pass) removed one physical read, passed role-browser and cold parity, and missed the repeatable body-tail screen. The candidate stays on its local branch. The [native auxiliary panel trial](#two-hundred-and-ninth-local-verification-pass) verified five to three reads on the linked page and repeatable dense median gains. One Viewer p95 failed the tail screen, so the local candidate is held. The [linked Viewer phase diagnostic](#two-hundred-and-tenth-local-verification-pass) found one long handler gap and one different long core read. The joined clock guard missed, but the sealed server-relative analysis retained all within-app spans. The [inline display checks and off-loop trial](#two-hundred-and-eleventh-local-verification-pass) measured about 5 ms of event-loop wall time per dense scorecard. Moving the same fresh checks passed role-browser and cold parity but missed the same-worker timing screen. The [Drift read split](#two-hundred-and-twelfth-local-verification-pass) separated enrollment reads and strict decode from chart work. The historical Drift tail did not recur, and the Operating Record was the larger measured lead. The [Operating Record split](#two-hundred-and-thirteenth-local-verification-pass) found a high-CPU roster span and removed unused approval lookups on a local topic. Its held candidate passed signed Chromium and restart but missed the quiet paired performance screen. The [strict roster trace and scale study](#two-hundred-and-fourteenth-local-verification-pass) separated history-dependent parsing from a different slow pre-read interval. The [fresh-read decode trial](#two-hundred-and-fifteenth-local-verification-pass) saved strict parsing CPU and passed signed browser and restart verification. Ordinary 32-agent HTTP medians and tails regressed, so it remains held. The [pre-read settings trace](#two-hundred-and-sixteenth-local-verification-pass) retained all signed joins. The long pre-read interval did not recur and measured settings/backend overhead does not justify a config change. The [current signed arrival baseline](#two-hundred-and-seventeenth-local-verification-pass) verified all 1,200 originals. One 100-arrival run missed the two-second reference, and both short-arm cold starts failed. The 500-arrival route p95 reached 6.91–7.39 s locally. The [full-corpus cold and intermediate arrival checks](#two-hundred-and-eighteenth-local-verification-pass) had no repeat of the cold-only startup failure and verified all 500 new originals. The 250-arrival body p95 was 3.67–4.08 s before any product change. The [marked quiet and pressure-phase comparison](#two-hundred-and-nineteenth-local-verification-pass) verified 1,000 originals. Both traced tails spent about 95% of elapsed time waiting for a display slot, but Home missed calibration by narrow margins. No slot or release change. The [admitted-work and roster startup check](#two-hundred-and-twentieth-local-verification-pass) verified 288 signed serial bodies, missed reverse observer calibration, and removed two management downloads for signed Viewer and Operator rosters in Chromium, including after restart. Hosted speed gates were not remeasured. |
| **SS-13 · P2 · Complete the security review queue** | A reviewer can trace and check each queued change. Record a disposition and regression evidence for each PR. Keep the original seven remediated findings as history. | Review and verify manual and Copilot authority boundaries where applicable. | [PR #4](https://github.com/Daybreak-AI-Labs/MVW-Second-Shift/pull/4) closed the historical findings. The [later review queue](../handoff/claude-review-queue.md) remains open. |
| **SS-14 · P2 · First real Azure test deployment** | An administrator can deploy to an authorized test subscription, sign in, connect to PostgreSQL over private networking, use Key Vault and Azure Files, and run the post-deployment script. Verify monitoring and persistence after restart or redeployment. Keep the deployment log from the handoff. | Kit implemented and smoke-tested locally. Manual and applicable Copilot paths need confirmation on the deployed app. | Access-gated. Needs an authorized Azure subscription and Entra tenant. [Round 3 job 8](../handoff/codex-round-3.md) · [Local verification](deploy-azure.md#local-verification) |
| **SS-15 · P2 · Verify live sign-in, Teams, Microsoft 365 Copilot and mail** | Validate Entra assignment and directory lookups, Graph grants, Teams package installation and real approval delivery, Microsoft 365 Copilot upload, consent and signed invocation, and real email delivery. Exercise loss of access or delivery failure. | Microsoft 365 Copilot is a separate read-only integration. Record its evidence separately from the app panel. | Access-gated. Mock and package validation exist. [Entra](entra-directory.md) · [Teams](teams-approvals.md#what-was-not-confirmed) · [Microsoft 365 Copilot](m365-copilot.md#availability-and-licensing) · [Alerts](alerts.md) |
| **SS-16 · P2 · Verify live platform checks and incident delivery** | Verify discovery and setup in Entra Agent ID, Foundry, Copilot Studio, ServiceNow and Workday. Confirm the documented identity and credential modes and provider permission and response contracts. Verify Copilot Studio gate identity, bound decisions and timeout behavior. Confirm ServiceNow open, retry and resolve without duplicate incidents. | Mock provider tests exist. Track the actual provider workflow and panel coverage separately. | Access-gated. Requires authorized test projects, environments and vendor tenants. [Platform checks](platform-checks.md#limits) · [Copilot Studio gate](copilot-studio-gate.md#limits) · [ServiceNow incidents](servicenow-incidents.md#requests-and-verification) · [Agent connections](connect-an-agent.md#what-to-do-on-each-platform) |
| **SS-17 · P3 · Verify live factory exports and runtime** | Deploy and verify the generated Azure and AWS artifacts and the Foundry version and skills flow in authorized test environments. Exercise real model calls, Brave Search and guarded TLS fetches where configured. Record permissions, connectivity, allowed retries and provider errors. | Local browser export and build are in SS-10. Track any applicable Copilot display and navigation separately. | Access-gated. [Factory verification gaps](agent-factory.md#what-was-not-tested) · [Runtime verification gaps](../runtime/README.md#what-was-not-tested-against-real-services) |
| **SS-18 · P3 · Verify recorder devices and sustained load** | Prove consent and pause on authorized Windows and macOS test machines with native app detection, network failures, sleep and wake, restart and packaging. Re-run 2,000 recorders for one hour, reconcile scheduled polls and hand-overs, and report capacity refusals and successful delivery. | Local simulated recorder, privacy and failure tests exist. Copilot does not take part in recording. | Deferred. Earlier hour totals disagree with the configured poll cadence and the follow-up still showed capacity limits. [Load evidence](deploy-azure.md#local-load-check) · [Recorder verification gaps](../recorder/README.md#what-was-run-and-what-was-not) |
| **SS-19 · P3 · Confirm the separate AI asset inventory scope** | Determine whether users need a separate cross-platform inventory beyond Outside agents and Models. If included, define records, permissions and workflows before implementation. | The existing roster and model register cover their documented records. Copilot requirements depend on the scope decision. | Scope decision pending. The [pre-goal README](https://github.com/Daybreak-AI-Labs/MVW-Second-Shift/blob/7f048df796391f6dcf1882ea0daa484ac248968f/README.md#status) listed a future AI asset inventory. The current navigation taxonomy mentions an inventory path that the dashboard does not register. |

## First local verification pass

On `codex/workflow-coverage` from `7f048df`, both Python postures used
PostgreSQL 16 and each finished with 4,663 passed and 63 skipped. Ruff, the
JavaScript syntax check and `git diff --check` passed. The focused check
covering Copilot, narrow roles, served routes and the Agent controls page
passed 278 tests. Chromium checked the six-agent preview, and separate
signed-role fixtures exercised refusals, retries and process restarts.

## Second local verification pass

On `codex/workflow-coverage` after `6c9046d`, the default and secure
PostgreSQL 16 suites each finished with 4,685 passed and 63 skipped. Ruff,
both changed scripts' syntax checks and `git diff --check` passed. The signed
Chromium approval and agent-control checks covered denied roles, failed
lookup and write recovery, confirmation, stale revisions and fresh process
startup. The demo preview kept its six agents and four waiting requests
across restart.

## Third local verification pass

On `codex/workflow-coverage` after `72132c2`, both PostgreSQL 16 test
postures finished with 4,706 passed and 63 skipped. Ruff, the JavaScript
syntax check and `git diff --check` passed. Signed Chromium sessions
verified in-panel rejection with matching IDs and distinct request details
on same-title cards. Cancellation sent no vote. After a lost reply or an
audit delay, an approver could recover the same receipt. A lost request with
no recorded decision left the request pending. A competing native decision
refused the stale Copilot review. The SQLite and PostgreSQL v57 upgrades kept
existing votes and preserved new receipts across reopen. An offline wheel
build started with clean data and served the Copilot asset and both health
endpoints. The 390 px and 1440 px preview checks verified cancellation and
keyboard focus restoration.

The SQLite sample preview returned 60 serial exact-approval lookups with
a median of 18.5 ms and a p95 of 36.9 ms over a reused loopback connection
after five warm-ups. The Round 4 browser-load gates remain open under SS-12.

## Fourth local verification pass

On `codex/workflow-coverage` after `55c97c6`, both PostgreSQL 16 test
postures finished with 4,729 passed and 63 skipped. Ruff, the JavaScript
syntax check and `git diff --check` passed. Signed Chromium confirmed
that the exact screened request stayed pending after the first of two
distinct votes and that the agent saw the final decision with the original
binding. Cancellation wrote no vote and restored focus. An interrupted
confirmation recovered the same receipt, and pending audit delivery
preserved the acknowledgement until the event was signed. The high-risk
cases used the local screening API. Its risk options stop at High, so the
critical typed confirmation used a synthetic screening card. The combined
approval and rejection checks verified signed records after restart.

SQLite and PostgreSQL upgraded to schema v58 with existing votes and
receipts intact. An offline wheel build approved a local screening request
and recovered the same signed receipt after restarting. The sample preview
kept its four pending requests and passed 390 px and 1440 px cancellation
and keyboard focus checks. Its 60 serial approval lookups over a reused
loopback connection had an 8.0 ms median and 37.4 ms p95 after five warm-ups.

## Fifth local verification pass

On `codex/workflow-coverage` after `a1e36be`, both PostgreSQL 16 test
postures finished with 4,743 passed and 63 skipped. Ruff, both JavaScript
syntax checks and `git diff --check` passed. Signed Chromium verified
that exact Copilot lookup opens the right guide for two agents with the
same description. A viewer could read connection status. A signed
administrator reached approval, recovered the same request ID after refresh
and restart, and issued one key after a different approver's decision.
Cancellation wrote nothing. A dropped key response left the approval spent
and the raw key absent from browser storage, audit and logs. Replaced keys
were refused and other agents' credentials remained usable.

A local synthetic agent reached **Connected** after a real REST screening
call to the test app. A high-risk request waited for its bound decision.
The run started, continued through a heartbeat and finished. Completed
report retries returned the existing record. Connection status, both run
summaries, costs and the retry receipt survived a fresh process. An offline
wheel included the guide and key script and recovered its original pending
approval after restart. The main preview kept its sample data and passed
desktop and mobile exact-guide checks. Thirty serial requests per endpoint
after five warm-ups gave 37.8 ms p95 for Copilot lookup and 66.3 ms for the
native guide response on loopback.

## Sixth local verification pass

On `codex/workflow-coverage` after `ec25968`, both PostgreSQL 16 test
postures finished with 4,766 passed and 63 skipped. Ruff, both changed
scripts' syntax checks and `git diff --check` passed. Signed Chromium and
SQLite and PostgreSQL fixtures verified key rotation and durable audit
recovery with synthetic credentials. A refused trust-change audit left the
current key in place. A later signing failure kept one committed issuance
pending. A same-tab status check after restart delivered the same signed
event without another rotation. Recovery returned only receipt status.
Two concurrent requests with the same ID produced one key. Prior IDs stayed
refused after reenrollment. Tests covered a failure after the signed append
and before delivery marking, validation, exact scope and cache controls.

An offline wheel built and started with clean data. A fresh process recovered
the same issued result while the original key display remained one-time.
The sample preview on port 3000 stayed available for read-only guide checks.

The signed manual enrollment check found the selected approval threshold
missing from review and submission. The corrected wizard showed the
canonical agent ID and saved both starter High and custom Medium
thresholds across restart. Backing out of review wrote nothing. A viewer
received 403 on enrollment. [Starter rule tests](../tests/new/test_starter_rules.py).

## Seventh local verification pass

On `codex/workflow-coverage` after `565bdc0`, both PostgreSQL 16 test
postures finished with 4,786 passed and 63 skipped. Ruff, both JavaScript
syntax checks and `git diff --check` passed. Signed Chromium used a
saved synthetic Foundry snapshot. Native and Copilot entry points opened
the same exact records for two identical titles. The administrator could
review the platform record, proposed ID and rules. Viewer and operator
permissions were checked. The server refused stale reviews, ID collisions
and cross-origin writes. Backing out made zero writes. A bulk attempt
preserved its first success after the second item changed. A fresh review
after restart added only the remaining record. Exact references and saved
rules survived restart.

SQLite and PostgreSQL race tests returned one saved enrollment and one
conflict for the same proposed ID or platform record. An offline release
wheel refused a stale review, enrolled the exact record and preserved it
after restart. On the loopback sample preview, 30 warmed requests had
28.1 ms p95 for discovery lookup and 69.8 ms p95 for the native review page.

## Eighth local verification pass

Both full Python test configurations finished with 4,809 passed and 63
skipped against PostgreSQL 16. Ruff, JavaScript syntax checks and
`git diff --check` passed.

Signed Chromium exercised reviewed discovery enrollment as the original
administrator, another administrator, an operator and a viewer. A failed
roster save reserved the exact discovery, kept its trust inactive and
refused key creation. Copilot hid the reserved discovery. Refresh and
restart issued no new enrollment request. The original administrator
could check the exact attempt in a fresh tab and open its connection guide.
A lost reply after a successful roster write recovered the same row. The
roster, detail page, connection guide and Copilot waited for activation,
including after restart. Each completed enrollment had one signed audit
entry. An unrelated agent kept working throughout. The synthetic preview
restarted with both health checks returning 200 and retained its six agents
and two same-name discoveries. An offline-built and installed wheel passed
the same Chromium recovery through restart. The TypeScript kit also built
offline and passed all seven mock-server tests.

An initial SS-12 diagnostic showed that the
eight-page render limit also holds slots while a page waits to finish
sending. In a single-worker SQLite burst of 24 signed requests, queue, render,
and delivery p95 were 186, 133 and 4 ms. A controlled 100 ms delivery delay
raised queue p95 to 312 ms. Measure the same phases under PostgreSQL load.
The latest documented 100-arrival mixed run reached
1.90 s p95. A separate 500-arrival mixed run reached 6.14 s p95.
[Mixed workload results](mvw-performance.md#simultaneous-arrivals-after-reducing-request-overhead).

## Ninth local verification pass

The full default and secure-default suites each passed 4,814 tests with
63 skipped using PostgreSQL 16. Ruff and `git diff --check` passed.

PostgreSQL roster rows and summary counts now come from one read of the
trust and enrollment records. Approval cards share the caller's policy
answer for the approval button and the progress explanation. The API
checks access to the governance queue once and applies the existing
private access rule to each private approval. The focused tests verified
that a later request sees committed roster changes, invalid records fail
closed, and different callers see their own approval scope.

Signed Chromium with PostgreSQL row security verified active and revoked
agents, exact Copilot links, viewer refusals and a private request visible
only to its owner. A native decision survived restart, and the next
request saw a visibility change from a separate PostgreSQL process. An
offline-installed wheel passed both health checks on two clean starts.
The same roster, run, spend and pending approval survived, and retrying
the signed decision returned the same receipt with one audit entry.

The shared-workspace load comparison measured serial, steady, simultaneous
and mixed traffic. The steady workload reached page p95 of 133 ms with all
2,000 pages under one second. The 100-arrival burst still missed its
threshold, and serial Teams decisions exceeded 200 ms. The diagnostic
also showed uneven worker distribution. Four slots improved the 100-arrival
sample and raised the 500-arrival mixed tail. Compare fresh connections
and keepalive reuse once all four workers are ready before choosing a
production change.
[Workload comparison and phase timings](mvw-performance.md#shared-workspace-postgresql-diagnostics).

## Tenth local verification pass

Both full test configurations passed 4,817 tests with 63 skipped using
PostgreSQL 16. Ruff and whitespace checks passed. Corrected single-worker
and four-worker benchmark smoke runs each completed 46 signed requests
without failures.

The load driver now retains the native loopback TCP socket and starts
listening after app startup. The PostgreSQL diagnostic waited for all four
workers to respond to readiness and signed warmup requests. On the shared
listener, the busiest worker received up to 315 of 500 requests while
another worker received 14. Separate listeners brought the busiest worker
down to at most 140 in the paired keepalive runs. The lower p95 was still
above seven seconds at 500 arrivals. Each mixed run completed its 25 live
agent workflows and Teams decision.

Signed Chromium with two PostgreSQL-backed workers checked viewer and
approver roles and foreign-origin write refusals on both workers. The same
signed sessions worked on their replacements after supervisor restart. The
exact approval and its signed audit entry persisted, and the private
request stayed owner-only. The local preview retained its sample data.

The loopback prototype kept the old workers serving during replacement and
left the port closed on startup failure. The stock supervisor returned
exit code zero for that failure. Verify failure reporting, timer ownership,
deployment address and proxy handling before enabling the listener. Repeat
the complete workload with the deployment resource limits in effect.
[Per-worker and connection timing evidence](mvw-performance.md#worker-readiness-and-connection-distribution).

## Eleventh local verification pass

The dashboard supports an explicit per-worker listener trial on Linux with
IPv4, PostgreSQL and Uvicorn 0.54.x. The normal deployment lease, proxy
policy and Uvicorn supervisor apply. Workers verify the inherited socket
before accepting traffic on their own sockets. Fatal worker startup errors
are reported to the process that launched the dashboard.

In both local 500-arrival mixed comparisons, the actual opt-in launcher
lowered the slowest page p95 and reduced the busiest worker's queue. Both
listener modes finished 100 of 100 pages under two seconds in the smaller
burst and all 2,000 pages under one second during the steady run. Serial
Teams decisions exceeded 200 ms in both modes. The test host shares CPU
across the app, PostgreSQL and load driver. The Azure kit uses the shared
listener until the candidate is verified under the deployment resource
limits.
[Matched load results](mvw-performance.md#opt-in-listeners-on-the-dashboard-launcher).

The focused suite passed 58 tests. Each full PostgreSQL suite passed 4,858
tests and skipped 63, with the normal and secure configurations covered.
Ruff passed. Forced failures in event-loop allocation, app startup and opening
the worker listener each made the CLI exit with an error and released the
port without accepting a connection. An offline wheel installed into an
isolated environment passed both health probes before and after restart, with
two independent workers. PostgreSQL RLS retained the same completed run and
spend, pending approval and completed approval receipt. One delivered
approval outbox event matched one verified signed audit entry.

In Chromium with signed sessions, both workers returned the same approval
scope. Both refused viewer access and cross-origin decisions. A same-origin
decision updated the exact approval and produced one signed record. Killing
the test supervisor closed its port. The replacement workers kept the signed
sessions, the completed decision and the exact records visible in native
navigation and Copilot. The test used a separate PostgreSQL database.

## Twelfth local verification pass

Teams rejection p95 fell from 500 to 172 ms in the ordinary serial run. All
144 measured calls finished in under 200 ms. The instrumented repeat cut
Teams rejection p95 from 520 to 228 ms and still had two Teams decisions
and one run report over 200 ms. A release pass on the deployment's resource
limits remains open. [Serial Teams results](mvw-performance.md#serial-teams-decisions).

After a signed decision, the factory callback now makes a fresh exact read
on the open storage model. It still settles a matching factory release with
the original checks. Approval audit details use one fresh row. The exact and
locked PostgreSQL reads use one key resolution for each encrypted row.
Focused tests cover ordinary and factory decisions, the fallback for missing
audit details, and stale card binding. No approval or authority is cached
between requests.
[Audit regressions](../tests/new/test_approval_audit_reads.py) ·
[Locked read regressions](../tests/new/test_approvals_queue.py).
Both full PostgreSQL test runs passed 4,867 tests and skipped 63, covering
the normal and secure configurations. Ruff passed.

An isolated offline wheel accepted signed Teams Approve and Reject actions
against PostgreSQL RLS. After a clean restart it returned the same result
for each repeated click. Exactly two delivered receipts matched two signed
decision entries. The approved, denied and waiting records stayed encrypted
and kept their original card bindings and review identities. The saved run
and spend also survived restart.

Signed Chromium checked exact native and Copilot records, viewer denial,
private request visibility and browser origin checks across two workers.
The Teams test connector refused unsigned, unpermitted, private and stale
actions. The correct signed decision appeared in the native queue and
removed the exact pending Copilot result. A separate browser run approved
the exact request from the native queue and showed the updated count.
Both runs kept one matching signed decision after worker replacement.

## Thirteenth local verification pass

At 500 simultaneous arrivals, trying 12 or 16 page slots per worker increased
the slowest page p95. Keep eight. Two repeats with the socket and validation
changes moved in opposite directions, so the 500-arrival latency item is
still open. In the updated shared-host runs, all 72 serial calls finished
under 200 ms, all 100 pages in the separate burst finished under two seconds,
and all 2,000 steady-load pages finished under one second. The steady load
had no page or Teams failures. Release verification still needs the target
resource limits. [Admission trials](mvw-performance.md#page-admission-under-a-500-person-burst) ·
[Socket, text and load evidence](mvw-performance.md#text-validation-and-worker-sockets).

The opt-in worker sockets enable TCP_NODELAY on accepted connections. A
real-socket test verifies it while the supervisor's anchor stays unlistened.
Tests for approval labels and trust credentials cover printable Unicode,
controls, whitespace and malformed commitments without changing what a
reviewer approves. [Listener regression](../tests/new/test_worker_listener.py) ·
[Approval text tests](../tests/new/test_approval_card_text.py) ·
[Trust text tests](../tests/new/test_agent_trust_validation.py).
Both full PostgreSQL suites passed 4,929 tests and skipped 63. Ruff passed.

The offline wheel matched the frozen source. Across two launches, each of
the four observed workers accepted TCP connections with TCP_NODELAY enabled.
PostgreSQL retained the exact encrypted review records through restart.
Replayed Teams Approve and Reject returned the saved results, with two
delivered receipts and two matching signed audit entries.

Signed Chromium checked both workers for live role and visibility rules,
private approval scope and same-origin writes. Native and Copilot views
kept the exact Unicode and punctuation while escaping it as text. A native
Approve changed the exact request, and replacement workers retained its
final state and one signed decision.

The local preview on port 3000 now uses a detached container with an
automatic restart policy. The container uses the same sample data folder.
Both probes, the sample record counts, exact Copilot lookup and SQLite
and audit history checks passed after container restart.

## Fourteenth local verification pass

Home, Outside agents and Approvals share one fresh PostgreSQL read for
role records, their presence markers and page visibility. Home reuses the
same enrollment read for labels and drift generation checks. The strict
visibility check still reads the latest record independently. Unreadable
trust still leaves drift with the exact agent ID when its own record can
be read. A batch resolves the data folder once and still rejects paths
that resolve outside it. [Display policy tests](../tests/new/test_display_policy_reads.py) ·
[Home tests](../tests/new/test_home_page.py) · [Record tests](../tests/new/test_record_documents.py).
Both full PostgreSQL suites passed 4,941 tests and skipped 63. Ruff passed.

Both local 500-arrival comparisons improved, from 7.99 to 7.51 seconds and
from 8.48 to 8.08 seconds at the slowest page p95. The 500-arrival item
remains open. All 72 serial calls finished under 200 ms, and all 100 pages
in the separate burst finished within two seconds. All 2,000 pages under
steady load finished within one second, with a slowest page p95 of 78 ms
and zero page or Teams errors. The host shares CPU across the app,
PostgreSQL and load driver. Release verification still needs the target
resource limits. [Signed-page evidence](mvw-performance.md#signed-page-snapshots).

In Chromium, the same signed cookie saw role and visibility changes made
by a separate process on both PostgreSQL-backed workers. Workspace approval
and deployment controls kept their own permission checks. Hiding a page
removed native access and the Copilot route. The native decision and its
signed audit entry persisted, and the completed request disappeared from
the pending Copilot lookup after restart.

The offline wheel made one five-key policy read on each signed page before
and after restart. It kept the encrypted review records and signed Teams
receipts. Repeated Teams clicks returned their saved results and kept the
same two outbox receipts and signed audit entries.

## Fifteenth local verification pass

Each of 39 sampled signed pages used one PostgreSQL checkout for the
session and its revocation epoch, down from two. Both reads stay current on
each request. Focused tests cover exact session, subject and installation
scope under forced row security, individual and principal revocation, and
the legacy migration. The migration releases the first checkout before
reading or importing records, then verifies both authorities again. An
unreadable revocation record denies admission. The PostgreSQL fixture
starts with its own pool state even when an earlier test has shut down
pool admission. A focused test run started from that closed state and
passed all five cases.
[Cookie tests](../tests/new/test_cookie_session_point_read.py) ·
[PostgreSQL session tests](../tests/new/test_postgres_signed_session_admission.py).
Both full PostgreSQL suites passed 4,964 tests and skipped 63 after the
fixture fix. Ruff and the diff check passed.

All 72 serial calls took less than 200 ms, all 100 pages in the separate
burst took under two seconds, and all 2,000 pages in the steady run took
under one second. There were no page or Teams failures. In two comparisons
with 500 simultaneous arrivals, the updated page p95 was 7.92 and 8.01
seconds and the direction differed between runs. The 500-arrival item is
still open. Measure response compression and worker thread wait within the
page render before tuning either. A 12-page smoke run at each of gzip
levels 1 and 6 verified the compression measurements. The release gates
need the documented app and database resource caps. The previously
reported 5.19-second p95 came from the hosted 500-arrival mixed HTTP
workload. Repeat that workload on comparable resources and measure
full Chromium navigation separately.
[Signed session benchmark](mvw-performance.md#signed-session-and-revocation-reads).

Signed Chromium checked both PostgreSQL-backed workers with native
navigation and exact Copilot lookup. Ending one session blocked that
session on the next request and left a second session for the same
person active. A principal revocation blocked both of another person's
sessions. Fresh test sessions worked through replacement workers. The
exact approval and its single signed vote survived restart.

The offline wheel used one combined cookie read and one five-key display
policy read on Home, Outside agents and Approvals before and after a clean
two-worker restart. Exact encrypted approval records survived. Replayed
Teams decisions returned their saved results with the same two delivered
receipts and matching signed audit entries.

## Sixteenth local verification pass

The 500-arrival mixed workload showed no repeatable page p95 improvement
at gzip level 1. It sent about 18% more compressed data, so the dashboard
keeps level 6. The worker trace showed the longest wait before admitting a
display page, with a full-run p95 of 7.07 seconds. Only two of 195 sampled
worker submissions observed all thread tokens in use. PostgreSQL checkout
took 0.11 ms at the median and 18.46 ms at p95.
[Compression trial](mvw-performance.md#compression-on-signed-pages) ·
[Worker timing](mvw-performance.md#display-worker-timing).

Home, Outside agents and Approvals now check workspace policy and page
visibility in one worker call, after tenant pinning. All sampled pages
used four worker calls instead of five. Median dispatch and return for the
two checks fell from 39 to 21 ms. The 500-arrival p95 moved in both
directions across three comparisons. All 72 serial calls took under
200 ms. All 100 burst pages took under two seconds and all 2,000 pages
under steady load took under one second, with zero page or Teams failures.
[Load and worker evidence](mvw-performance.md#combined-workspace-and-visibility-checks) ·
[Pinned-workspace tests](../tests/new/test_display_page_access.py).

The default and secure-default PostgreSQL suites each passed 4,970 tests
with 63 skipped. Ruff and the diff check passed.

The installed wheel used one worker call for both checks on all three
signed pages before and after a clean two-worker restart. It preserved the
workspace pin, the encrypted approval records, and the signed Teams
decisions and receipts.

Signed Chromium on the updated build saw live role and visibility changes
in native pages and Copilot. Ending a session and revoking a subject's
sessions both took effect on the next request. The approval and its signed
vote survived restart. The replacement workers still refused the revoked
sessions and accepted the new sessions.

The six-context Chromium run completed all 144 HTTP and browser observations.
The slowest HTTP document p95 was 140 ms. Chromium load p95 reached 1.07
seconds and first contentful paint reached 1.81 seconds at p95. The browser,
database and app shared the Cloud CPU budget.
[Signed Chromium navigation](mvw-performance.md#signed-chromium-navigation).

## Seventeenth local verification pass

Home combines the managed trust, enrollment and drift reads in one current
PostgreSQL statement. The traced comparison used three named-record leases
per Home request, down from four. Focused tests cover later committed
changes, independent fallback and corrupt and missing records.
[Home tests](../tests/new/test_home_page.py).

Opening a pending approval still checks the full card binding and scans
each version and budget section. Removing unused section hashes reduced
median process CPU by 0.13–0.29 ms per 26-card review. In the mixed workload,
median Home render fell by 8–10 ms and slowest page p95 was 100–120 ms
higher in the two paired runs. The 500-arrival latency item remains open.
[Render and load evidence](mvw-performance.md#home-record-reads-and-approval-card-validation) ·
[Card validation tests](../tests/new/test_approval_card_text.py).

The dashboard now uses four display slots per worker. In matched
per-worker-listener tests, the 500-arrival slowest page p95 fell by about
310 ms in both orders, to 6.73–6.78 seconds. Shared-listener runs also
improved in both comparisons, with larger differences in worker
distribution. All burst agent and Teams fixture actions completed.
[Display admission evidence](mvw-performance.md#four-display-slots-per-worker).

The next shared-listener check is worker distribution. One worker
handled up to 306 of 500 arrivals with all four workers ready.

The release source completed all 100 pages under two seconds in both
listener modes and all 2,000 steady-load pages under one second. Every
serial call finished under 200 ms. These checks shared the Cloud CPU
quota. The deployment resource limits and the earlier 5.19-second
hosted mark still need a comparable run.

The installed wheel verified the four-slot limit and a single Home
batch before and after a clean two-worker restart. PostgreSQL row
security remained active. The exact approval binding, encrypted records,
and two signed Teams receipts survived the restart and duplicate replay.

Signed Chromium confirmed the latest Home enrollment on both workers.
Home stopped showing the older finding after the enrollment changed.
An unreadable drift record showed an error in that section while the
agent roster, platform status and pending approvals rendered. The
restored finding and a native approval with one signed audit vote
survived replacement workers.

The admission test confirms four active requests and completion of all 24
queued requests. After updating its previous eight-slot expectation, both
full PostgreSQL suites passed 4,975 tests and skipped 63. Ruff and the
diff check passed.
[Admission test](../tests/new/test_session_expiry.py).

## Eighteenth local verification pass

For SS-12, four ready workers using the shared listener still received
uneven loads in the 500-arrival stress test. The busiest stock worker
served 212–229 pages in the two matched controls. Capping accepts at 16
briefly lowered slowest page p95 to 7.77 seconds and raised it to 10.17
seconds in the repeat. A cap of four reached 8.51 seconds. Page queue
p95 exceeded seven seconds in every run. All pages, live-agent workflows
and the Teams fixture decisions completed.
[Shared listener evidence](mvw-performance.md#connection-acceptance-on-the-shared-listener).

The default launcher uses the stock accept behavior. The next latency
check will measure whether Home, Outside agents and Approvals can do the
workspace, MFA and visibility checks in the same worker call as rendering.
The checks must use a fresh policy read, the same verified identity and
the pinned workspace before reading page data. The hosted 5.19-second
comparison and the release resource limits remain open.

The focused display policy and proxy tests passed 33 checks in each
posture, with one skipped in each. Ruff and the diff check passed.
[Display access tests](../tests/new/test_display_page_access.py) ·
[Display policy tests](../tests/new/test_display_policy_reads.py) ·
[Proxy tests](../tests/dashboard/test_proxy_auth_gate.py).

Signed Chromium opened the stock launcher with two workers, then restarted
it against the same PostgreSQL fixture. Each generation shared one listening
socket and enforced the configured proxy peer. Viewer, approver and origin
checks passed. Both generations refused another tenant's approval in the
native and Copilot paths and kept it pending. The same-origin native decision
survived restart with one signed audit vote. Sampled responses, logs and audit
records contained no raw fixture credential.

## Nineteenth local verification pass

For SS-12, Home, Outside agents and Approvals run the current workspace,
MFA and visibility checks before reading page data, in the same worker call
as rendering. The focused checks verify the pinned workspace, rejection before
data reads, identical filter selection, and the policy order on mounted pages,
ordinary reads and writes. Every traced signed page used three worker calls
and one policy database checkout.
[Display access tests](../tests/new/test_display_page_access.py).

In two 500-arrival comparisons with per-worker listeners, the slowest page p95
fell from 7.00 to 6.39 seconds and from 6.22 to 6.09 seconds. Every page, agent
workflow and Teams fixture decision completed. The earlier 5.19-second hosted
comparison and the resource-capped release check remain open.
[Policy and render measurements](mvw-performance.md#policy-checks-before-rendering).

The default shared listener completed all 100 arrival pages within 1.01 seconds
and all 2,000 steady-load pages within one second. It completed 71 of 72 serial
calls under 200 ms in the first run and 72 of 72 in the repeat. The baseline
matched to the repeat completed 70 of 72 under 200 ms. Every serial call over
the limit was a local Teams decision.

Signed Chromium verified that workspace and visibility checks preceded data
reads on both native workers and after replacement. Viewer and hidden-page
denials read no page data. A newly required second factor stopped a session
that lacked MFA before the visibility check. Restoring the policy restored
access. The four Outside agents query cases and exact Copilot lookup passed
before and after restart. A native same-origin approval survived restart as
one signed audit vote.

The installed wheel passed clean SQLite startup, readiness and the three
guarded displays. The full PostgreSQL suites each passed 4,978 tests and
skipped 63. Ruff and the diff check passed.

## Twentieth local verification pass

For SS-12, the PostgreSQL approval-state read uses one statement for the
approval, ordered votes and pending audit count. The regression test verifies
one transaction, partial and final quorum, exact audit tenant filtering,
legacy and strict approval scopes, and encrypted data handling.
[Approval state test](../tests/new/test_approvals_queue.py).

The Teams traces measured 17 world-model transactions per decision, down
from 19. Median approval-state reads fell from 6.95–7.84 ms to 3.80–3.82 ms
across the two matched pairs. Each build completed 46 of 48 Teams calls
under 200 ms at the client. The initial traces found at least 44 ms outside
ASGI on the slowest call in each run. The next timing check will match each
client call with the server trace and test TCP_NODELAY on a disposable shared
listener. The serial target and the release comparison under separate resource
limits remain open.
[Teams approval-state measurements](mvw-performance.md#approval-state-after-a-teams-decision).

The default shared listener completed all 100 arrival pages under two seconds,
all 2,000 steady-load pages under one second, and all 72 calls in the separate
serial run under 200 ms. The timed checks shared the Cloud CPU quota.

Signed Chromium exercised the production launcher with forced PostgreSQL row
security on approvals, votes and the audit outbox. An exact signed Teams
approval recorded one signed vote and one delivered audit entry. Replaying the
decision on either side of a clean restart preserved that result. The other
workspace's two-person request stayed pending, with one vote and one undelivered
audit entry visible only in its own workspace.

Both full PostgreSQL suites passed 4,979 tests and skipped 63. Ruff and
the diff check passed.

## Twenty-first local verification pass

For SS-12, the native shared-listener tests matched individual signed Teams
calls to server writes. TCP_NODELAY lowered the post-write p95 from 44–45 ms
to 0.85–2.12 ms across two controlled pairs. The updated Linux multi-worker
launcher enables the option before handling each accepted TCP connection
through Uvicorn's HTTP protocol API.

Two matched production comparisons reproduced the shorter post-write wait.
Median Home, Outside agents and Approvals latency fell by 43–48 ms, and
median Teams latency fell by 41–51 ms. Every operation completed with zero
errors. The three updated Teams calls over 200 ms spent more than 300 ms
before headers, with database and audit-file delays among the traced causes.
The all-call serial target and resource-capped release comparison remain open.
[Shared transport measurements](mvw-performance.md#tcp-write-delay-with-a-shared-listener) ·
[HTTP protocol tests](../tests/new/test_shared_http.py) ·
[Launcher and peer-policy tests](../tests/new/test_worker_coordination.py).

All 100 simultaneous pages finished within 1.04 seconds, all 2,000 steady-load
pages finished under one second, and all 72 calls in the separate serial run
finished under 200 ms. In the 500-arrival mixed bursts, page p95 moved from
8.03 to 11.01 seconds in the first pair and from 8.82 to 8.45 seconds in the
second. The busiest worker and queue time shifted between the runs. All four
runs completed the 25 agent workflows and Teams decision without errors.

Signed Chromium verified one shared listener per generation and TCP_NODELAY
on accepted traffic in both workers before and after restart. The trusted
proxy check used the real peer address. Workspace and Origin checks passed,
and the signed Teams decision survived replay and restart with one audit vote
under forced PostgreSQL row security. The native one-worker CLI served both
health probes on IPv4 and IPv6 with clean SQLite homes. The installed Uvicorn
0.52.1 compatibility check loaded and serialized the HTTP protocol class.

Both full PostgreSQL suites passed 4,988 tests and skipped 63. Ruff and
the diff check passed.

## Twenty-second local verification pass

For SS-05, **Check enrollment** can finish a reviewed first-time manual
enrollment. The original administrator can check the exact receipt after
a refresh or restart. Second Shift reserves the agent ID and any platform
reference during the save. The roster, Copilot and access key creation
become available after the reviewed settings and signed audit entry are
recorded. The browser saves only the receipt ID, agent ID, platform and
enrollment mode. [Connect an agent](connect-an-agent.md#the-guided-path).

The 54 focused tests passed with SQLite and PostgreSQL. They cover failed
roster or audit writes, lost audit acknowledgements, changed submissions,
role and Origin checks, a competing discovery claim, a superseded link and
retired-creation replay while the audit record remains retained. An audit
history outage refuses a new manual attempt before writing data.
[Enrollment recovery tests](../tests/new/test_discovery_enrollment_recovery.py).

Signed Chromium used a clean installation of the release wheel. Back from
review issued no writes. The browser recovered an interrupted roster save,
a dropped pending reply and a dropped success reply after the enrollment
had completed. Checking after reload or restart sent no repeat enrollment.
The browser verified another administrator, viewer, operator and
foreign-Origin refusals, then opened the exact native and Copilot guides.
The three enrollments survived restart with one signed event each and zero
keys. The unrelated roster entry was preserved. Fresh SQLite starts from
the installed wheel returned 200 on both health probes over IPv4 and IPv6.

Both full PostgreSQL suites passed 4,997 tests and skipped 63. Ruff, the
browser script syntax check and the diff check passed.

For SS-12, a prior Teams trace shows a 315 ms call with 235 ms across two
audit syncs and 16 ms in authoritative vote audit delivery. Time the signed
vote write and the separate channel Activity note independently. Split
PostgreSQL timing into checkout, workspace binding, encryption posture,
query and commit for the exact approval reads. Compare browser service time
at similar per-worker arrival counts. The Round 4 gates still require a
release run with independent resource limits.
[Channel decision](../maverick_dashboard/approval_decisions.py#L398) ·
[Encryption posture check](../maverick/world_model_backends/postgres.py#L1622).

## Twenty-third local verification pass

For SS-12, the PostgreSQL exact approval read now returns the scoped approval
and its workspace's unknown encryption migration marker in one statement.
A missing or foreign approval still returns the workspace marker. A later
negative observation cannot erase a known positive marker. Pooled, unpooled
and nested reads preserve the correct encryption policy, including when an
independent connection commits the marker between reads.
[Approval regression tests](../tests/new/test_approvals_queue.py).

Alternating 128 pairs on the same connection saved a median of 0.29 ms per
read on loopback and 4.39 ms with 1.5 ms of added delay per direction. In a
matched native run, cumulative exact read time per Teams decision fell from
23.46 to 20.21 ms. Teams client p95 moved from 220 to 115 ms and all 144
updated serial requests finished under 200 ms. All baseline and updated
requests succeeded. The original signed approval and the Teams Activity
entry each retained its own audit sync.
[Serial and database measurements](mvw-performance.md#exact-approval-reads-and-encryption-posture).

The updated 100-arrival run completed every page under two seconds. Under
steady load with 500 people and 100 agents, all 2,000 pages finished within
one second and every page and Teams request succeeded. In the mixed 500-arrival
run, the slowest page p95 moved from 9.11 to 9.23 seconds. The busiest worker
accepted 280 of the 500 pages, up from 249 in the baseline. Both mixed runs
completed every page, agent workflow and Teams decision. The hosted comparison
still needs a release run with separate application and database resource
limits.

In a separate 500-arrival trace, busy workers still had pages queued while
peers had free display slots for 11.40 of the 13.37 seconds after the final
page entered the queue. The slowest page p95 reached 13.02 seconds. Test
sharing unused capacity without increasing the 16-slot replica limit.
[Browser burst and display-slot measurements](mvw-performance.md#exact-approval-reads-and-encryption-posture).

Signed Chromium checked exact native and Copilot approval views using
encrypted records and a PostgreSQL login subject to forced row security.
It exercised viewer, private requester, administrator, approver and other
workspace access, and the browser Origin check. After restarting the native
workers, exact state and the signed outcome persisted, replay returned the
same decision and the other workspace's approval stayed pending. A clean
stock CLI startup returned 200 on both health probes over IPv4 and IPv6.

Both full PostgreSQL suites passed 4,999 tests and skipped 63. Ruff and the
diff check passed.

## Twenty-fourth local verification pass

For SS-12, a shared-slot prototype kept the 16-slot replica limit and reduced
unused capacity while pages queued. In two paired runs with identical
500-page worker and route assignments, the slowest page p95 moved from
7.27 to 7.92 seconds and from 7.94 to 7.92 seconds. The app keeps four
display slots per worker. The hosted browser tail comparison remains open
under separate app and database resource limits.
[Display-slot trials](mvw-performance.md#sharing-display-slots-between-workers).

For SS-05, the native wizard's **Review changes** binds the update to the
administrator, workspace and exact saved enrollment. It shows the current
and proposed platform and record before confirming. A removed, replaced or
repointed enrollment requires a fresh review of the current record before any
write. The regression checks include a replacement with the same ID, display
name, link and timestamp on SQLite and PostgreSQL. Unreadable settings
produced a generic no-store refusal in both test postures.
[Enrollment edit tests](../tests/new/test_discovery_enrollment_recovery.py) ·
[Connect an agent](connect-an-agent.md#the-guided-path).

Signed Chromium verified the installed release wheel with two administrators.
One reviewed an edit while the other removed the enrollment and added a
replacement with the same ID and link. The stale confirmation returned 409
with the replacement values preserved and zero writes to the enrollment audit
or access keys. The edit refused review and submission requests by viewers,
operators, approvers and responders. It also refused the wrong Origin and a
revision reused by another administrator.
A fresh review saved one signed update and the viewer's exact Copilot
connection guide still resolved after restart. Both stock CLI health probes
returned 200 on IPv4 and IPv6.

Both full PostgreSQL suites passed 5,009 tests and skipped 63. The additional
unreadable-settings check passed separately in each posture. Ruff, the
browser script syntax check and the diff check passed.

## Twenty-fifth local verification pass

For SS-12, two matched 500-arrival trials on the current four-worker release
compared the shared listener with the existing per-worker option. The
slowest browser page p95 moved from 8.00 to 6.98 seconds and from 8.09 to
6.44 seconds. The busiest worker received 134 or 135 pages in per-worker
mode, compared with 204 or 260 in shared mode. All pages, live agent
workflows and Teams decisions succeeded. Keep the opt-in until separately
capped release and ingress comparisons qualify the deployment.
[Listener comparison](mvw-performance.md#per-worker-listeners-with-four-display-slots).

Signed Chromium verified distinct per-worker listeners through a worker
replacement and full restart. The survivor kept its socket. The new worker
started a separate one. Native and Copilot approval views, the real proxy
peer, role and workspace boundaries, same-origin checks, and Teams replay
passed. The approved request retained one signed decision across restart.
Stock one-worker startup served both health probes over IPv4 and IPv6.

The load driver now accepts `--listener native-shared` and
`--listener native-per-worker`. Each option invokes the native launcher with
synthetic fixtures and verifies a successful readiness response from each
configured worker before timing. The result records the listener and observed
worker count. The existing fixture and release target checks remain available.
Local smoke runs in both modes observed all four configured workers and
completed 16 signed pages, four live-agent workflows and one Teams decision.
[Benchmark commands](deploy-azure.md#try-the-per-worker-listener-on-a-local-deployment).

Each full PostgreSQL suite passed 5,036 tests with 63 skips. Ruff and the
diff check passed.

## Twenty-sixth local verification pass

For SS-06, native Approvals and Copilot verified optional rejection reasons
against the installed wheel in signed Chromium. Both cancellation paths
sent zero decisions. Both forms accepted a blank reason. Same-title cards
showed the exact request and target, and changing context cleared the draft.
Viewer, responder and cross-origin submissions were refused.

The same browser run restarted the server with a lost reply and a saved
rejection awaiting audit delivery. Copilot's **Check decision** recovered
both results. Retries preserved the original reasons and produced one signed
entry per vote. A check for a submission that never arrived created no vote.
The auditor opened the reason as escaped text and verified the signed trail.
An approver without audit permission was refused.

The clean wheel served both probes on SQLite and migrated a sample store
from schema 58 to 59 with its saved records intact. The focused outbox and
schema checks passed in default and secure PostgreSQL runs, including a key
failure during audit delivery and a retry after restoring access.
[Native tests](../tests/new/test_approvals_queue.py) ·
[Copilot tests](../tests/new/test_workspace_copilot_reject.py) ·
[Durability tests](../tests/core/test_approval_audit_outbox.py).

Each full PostgreSQL suite passed 5,061 tests with 63 skips. Ruff, the
browser script syntax checks and the diff check passed.

## Twenty-seventh local verification pass

For SS-07, Audit trail now offers **Open exact entry** for a signed,
successful **Limit** change. The address selects one retained record by the
day file and its signed hash. The detail shows the person, agent and recorded
limits. **Check this entry** reads and verifies the selected day on request.
Ordinary navigation checks the selected record's content hash. A changed
record, unknown link or incomplete read receives a distinct response.
[Audit trail guide](home-and-audit-trail.md#audit-trail).

Tests covered same-agent records, hidden and unreadable page rules,
workspace isolation, changed contents, an incomplete day, and retry after
verification was unavailable. Reader tests also covered both sealed formats,
duplicate matches, concurrent file changes, missing signing keys, and
limits on the scan. The installed wheel passed clean SQLite startup.
[Audit page tests](../tests/new/test_audit_page.py) ·
[Exact reader tests](../tests/new/test_audit_exact_event_reader.py).

Signed Chromium exercised the installed wheel. An operator and responder
each tightened the same agent's limits. The auditor opened and checked each
distinct record, reopened the earlier one after the second change, and
reopened both after restart. The limits persisted on the agent. A copied
link from another workspace was unavailable. The auditor could retry an
unavailable signature check, and the control-only roles could not open the
entries. Cancel sent no control change.

Each full PostgreSQL suite passed 5,099 tests with 63 skips. Ruff and the
diff check passed.

## Twenty-eighth local verification pass

For SS-07, Copilot accepts a copied **Audit entry** link for a signed Limit
change. Its preview shows the agent and UTC time. **Open audit entry** opens
the exact native record, where the auditor can review the limits and run the
integrity check. The lookup uses the native workspace and Audit permissions,
and auditors can use the panel when Audit is their only available record type.
[Audit trail guide](home-and-audit-trail.md#audit-trail).

The packaged app started cleanly on SQLite. Focused tests covered two Limit
changes on one agent, strict page visibility, workspace isolation, malformed
selectors, a changed row, and failure and retry without implicit signature
verification. A local in-process timing check on a 10,000-row synthetic day
measured 128 ms median for the Copilot lookup and 122 ms for the native entry
read, with six warmed requests per route while the full suites were running.
[Audit and Copilot lookup tests](../tests/new/test_audit_page.py).

Signed Chromium exercised the installed wheel. The auditor found both
same-day Limit entries from relative and absolute copies and reopened them
after restart. The copied verification address opened the ordinary entry
page. Only the explicit native check ran the verifier. A foreign or invalid
paste sent no request. A mismatched response and an unavailable lookup
cleared stale results before retry. The Audit-only panel worked, a previous
agent or approval result left no actions on the Audit card, and the same
link was unavailable in another workspace.

Each full PostgreSQL suite passed 5,114 tests with 63 skips. Ruff, Node syntax
validation and the diff check passed.

## Twenty-ninth local verification pass

For SS-07, eligible responders can review and apply stricter limits on the
exact enrolled agent from Copilot. Review uses the same rules as native
**Limit**. Confirmation binds the person, workspace, enrollment and trust
identity, budget period, current limits and proposed changes. A competing
change requires a fresh review. A confirmed apply reports success after the
saved limits match the review and the audit write succeeds. If confirmation
is unavailable, Copilot directs the operator to recheck Agent controls and
Audit trail before proceeding.

Automated checks cover review without a control or audit write, a same-name
agent, replacement with the same enrollment timestamp, a replaced trust
identity, changed spending period, native competing limits, authorization
and origin, narrowing validation, concurrent confirmation, audit refusal and
repeat submission. The installed wheel passed clean SQLite startup.
[Limit workflow tests](../tests/new/test_workspace_copilot.py) ·
[Native limit projection tests](../tests/new/test_agent_limit_projection.py).

Signed Chromium exercised the installed wheel. A responder canceled both
the draft and confirmation, then reviewed the exact agent and before-and-after
values. Viewer, auditor and cross-origin requests were refused. A competing
native limit invalidated a still-tighter proposal. A lost successful response
and an audit failure after saving both required an explicit refresh, with one
apply each. After restart, the saved tool and risk ceilings still enforced
the expected decisions and the run report flagged time and spending overruns.
An auditor verified the two signed entries from the audited changes. At a
390-pixel mobile width, the comparison and both confirmation buttons fit,
and cancel left the saved limits intact.

With an eight-connection PostgreSQL pool, eight distinct concurrent applies
previously produced one timeout and a slowest response of 5.77 seconds. The
revised path queues reviewed Limit requests before borrowing a database
connection. In the repeated local trial all eight writes persisted and
produced signed events, with a slowest response of 0.89 seconds. This trial
used synthetic records and the deployment's configured pool size.

Each full PostgreSQL suite passed 5,144 tests with 63 skips. Ruff, Node syntax
validation and the diff check passed.

The sample preview loaded the reviewed Limit build and returned the exact
draft change for `resort-concierge`. Its original limits, saved records and
audit history were preserved.

## Thirtieth local verification pass

For SS-07, **Isolate** and **End isolation** in Agent controls now confirm an
enrolled outside agent by exact principal, including agents with matching
display names. Isolate also shows the proposed reason. A review never changes
the record. End isolation can lift only the protected generation that was
reviewed, even if an ancestor's containment changes it between the HTTP review
and the storage update. An ordinary pause still uses **Resume**. An enrolled
agent blocked at the gateway without protected isolation is shown as **Blocked**.
An administrator can establish protected isolation before reviewing a release.
An active outside agent has one roster row with its live count. Trust-only
agents retain their controls, with a check that the ID was not enrolled since
the roster loaded.

The confirmation captures the actor, tenant, exact enrollment and proposal.
Changed records or repeated confirmations are refused without an additional
write. Isolation and release advance the saved control generation so a
confirmation cannot be reused after a full cycle. If the outcome is uncertain,
Agent controls directs the administrator to check the current state and Audit
trail, without sending the write again.

The SQLite and PostgreSQL tests cover read-only review, exact targeting, a
concurrent subtree write, ordinary pauses, replaced enrollments and isolation
generations, denied roles and origins, and post-write audit refusal.
[Reviewed isolation API tests](../tests/new/test_reviewed_isolation_api.py) ·
[Revocation race tests](../tests/new/test_reviewed_isolation.py).

The wheel built from `a25f821` started on clean SQLite. In signed Chromium an
administrator canceled without submitting an apply, then isolated the exact
agent with a live run. Its heartbeat and action screening were denied, including
after the app restarted. A second administrator isolated it again while an old
release dialog was open. The old release kept the newer isolation in force.
A fresh confirmation restored screening without bypassing the agent's tool
rules. A responder and viewer could not review or apply. An auditor verified
the three attributable signed actions and the audit chain. An audit failure
after a separate saved change produced an uncertain result and refreshing did
not submit it again. The same browser run verified gateway-block recovery and
guarded trust-only controls. A third startup used the same saved data with the
Outside agents gateway disabled. Ingestion stayed off while the original
signed administrator could still review, isolate and release an enrolled
agent through Agent controls.

Both full PostgreSQL suites passed 5,175 tests with 63 skips, covering
default and secure postures. Ruff, Node syntax validation, the frontend
regressions and the diff checks passed.

The sample preview restarted without changing its SQLite rows, settings or
eight audit history files. Thirty-two sequential read-only reviews of
`resort-concierge` had a 27.7 ms p95 and made no changes. This was a loopback
SQLite check, not a hosted load test.

Exact-record isolation and release in Copilot are tracked in the
[next pass](#thirty-first-local-verification-pass). Bulk operations, automatic
end of isolation and emergency stop remain separate checks.

For SS-12, the next serial speed experiment is to measure the read after the
Teams audit write and the separate card read that follows it. Compare signed
decisions with zero and 1.5 ms of added database delay in each direction,
using the same relay and alternating run order. Keep both audit syncs and
report the maximum and the count under 200 ms. Only reuse the fresh
post-vote snapshot if the trace supports it and the failure path still returns
current state or an explicit unknown result.
[Last matched serial run](mvw-performance.md#exact-approval-reads-and-encryption-posture).

## Thirty-first local verification pass

For SS-07, an administrator can isolate or release the exact enrolled agent
from its Copilot card. The card binds the actor, workspace, enrollment, action
and current protection. Both pages must remain accessible when the action is
reviewed and confirmed. A replacement enrollment with the same ID or a newer
protected isolation requires a fresh review. The confirmation shows the exact
ID, the proposed effect, and the reason for isolation. Cancel submits no
change. If a response is missing or the audit cannot be confirmed, Copilot
does not assume success or retry. It directs the administrator to Agent
controls and the Audit trail.

The SQLite and PostgreSQL tests cover exact targeting, role and page checks,
same-origin requests, changed enrollments and protected generations, and
refusal to reuse a Copilot confirmation as an unbound manual one.
[Copilot isolation tests](../tests/new/test_copilot_isolation.py) ·
[Native isolation tests](../tests/new/test_reviewed_isolation_api.py).

The installed `6d22842` wheel started on clean SQLite. Signed Chromium
verified both the native and Copilot paths for isolation and release. An
administrator canceled the reason form and confirmation without applying,
then isolated an agent with active work. Its screening and heartbeat were
denied across restart. The browser refused a same-ID replacement before
confirmation and a newer isolation at apply, with a safe read-only refresh
in each case. A fresh release restored only policy-allowed work. An accepted
but lost response applied once, and an audit failure after saving did not
report success or retry. An auditor verified the signed actions after
restart. The confirmation fit at 390 pixels, and the previous page markup
kept Audit, Limit and Approval lookup when served the updated script.

Both full PostgreSQL suites passed 5,191 tests with 63 skips. Ruff, Node
syntax validation, the frontend regressions and the diff checks passed.

The sample preview restarted with its saved rows, settings and eight audit
history files intact. The Copilot isolation review for `resort-concierge`
identified the exact sample record without changing it. The sample's old
lookup path measured 20.7 ms p95, and repeated new lookups measured 29.2–31.6
ms p95 over 40 sequential requests each. These were loopback SQLite checks,
not a hosted load comparison. The new lookup makes additional authority
reads. If they matter under the target workload, measure sharing the
read-only snapshot with Pause and Resume while keeping apply-time checks
independent.

Scheduled isolation release is tracked in the
[next pass](#thirty-second-local-verification-pass). Keep fleet changes and the
deployment-wide emergency stop out of the exact-record Copilot controls until
their own review requirements are met.

## Thirty-second local verification pass

For SS-07, a scheduled release can only end its original protected isolation.
A newer isolation is left in place, and other due entries still run. The
schedule cannot replace an isolation that landed while it was being saved.
A retry of an interrupted save can recover its exact still-active isolation,
but it cannot put a released agent back into isolation.

Agent controls shows eligibility times and schedule status after an explicit
check. Auditors can read the list, and administrators confirm **Run due
releases** for the current workspace. The server decides which entries are
due. A missing audit receipt or unclear response directs the administrator to
check the schedule and the Audit trail without repeating the request. The UI
does not imply that a background runner is enabled.

[Schedule authority tests](../tests/new/test_timebox_isolation_binding.py) ·
[Schedule API tests](../tests/new/test_scheduled_isolation_api.py) ·
[Scheduled release authority](../maverick/agent_control_plane.py) ·
[Admin sweep API](../maverick_dashboard/agent_control_plane_api.py).

The wheel built from `c14384c` started on clean SQLite. In signed Chromium,
an auditor read the exact agent and UTC eligibility time but could not run
the release check. Loading Agent controls made no schedule requests. An
explicit check one second before a deadline did nothing. Crossing the deadline
and restarting did not release anything. After the administrator confirmed,
the original isolation ended once and the live heartbeat and allowed screening
resumed. A superseded schedule kept the newer protected generation intact. An
audit refusal after saving reported uncertainty and the browser did not retry.
An auditor verified the signed release and superseded status after restart.

Both full PostgreSQL suites passed 5,222 tests with 63 skips. Ruff, Node
syntax validation, the frontend regressions and the diff checks passed.

The sample preview restarted without changing its SQLite rows, settings or
eight audit history files. The new schedule list loaded without modifying any
saved state.

An automatic per-workspace runner remains open. It needs deliberate lifecycle
and worker ownership, restart and concurrent-worker verification, and a clear
way to tell administrators when it is active. Manual Fleet **End isolation**
is tracked in the [next pass](#thirty-third-local-verification-pass). Copilot
does not run release checks for a group.

## Thirty-third local verification pass

For SS-07, native Fleet **End isolation** reviews only exact, protected
targets in the selected workspace or platform. A regular pause or gateway
block is not eligible. The review binds the administrator, workspace, exact
enrollments and protected isolations. Invalid or older unbound reviews cannot
be applied. Before any release the app checks the reviewed group. It checks
each target again at the actual write so a newer isolation is left in place
even if the group began processing before it changed.

The confirmation shows the exact target IDs and explains that a target which
changes is left in place. A partial result identifies which targets were
released and which were left unchanged. If a required audit is missing, the
app doesn't report an unverified success or start more releases after learning
about the failure. The browser directs the administrator to Agent controls
and the Audit trail without repeating the request.

[Fleet binding tests](../tests/new/test_fleet_release_binding.py) ·
[Fleet API tests](../tests/new/test_fleet_end_isolation_api.py).

Fleet **Isolate**, **Pause** and **Resume**, and any group actions in Copilot
remain separate checks.

The wheel built from `9f53f09` started on clean SQLite. Signed Chromium
confirmed that an administrator saw the exact protected targets and could
cancel without applying. A responder, viewer and auditor could not review or
apply a release. A different administrator could not reuse the review, and
hidden-page and foreign-origin requests were denied. A newer isolation before
apply rejected the entire review. In a separate batch where one isolation
changed mid-run, the other two targets were released and the changed target
kept its newer protection. The results were signed and survived restart. A
batch audit refusal after an applied release reported uncertainty and the
browser did not submit it again. The exact-ID confirmation fit at 390 pixels.

Both full PostgreSQL suites passed 5,257 tests with 63 skips. Ruff, Node
syntax validation, the frontend regressions and the diff checks passed.

The sample preview restarted with its SQLite rows, settings and eight audit
history files intact. The release review correctly found no protected targets
in the saved sample workspace and left its agent states unchanged.

The next Fleet action to guard is **Resume**, which restores work after an
ordinary pause. It is tracked in the
[next pass](#thirty-fourth-local-verification-pass).

## Thirty-fourth local verification pass

For SS-07, Fleet **Resume** now reviews exact ordinary pauses, with the
existing responder permission. It does not lift a protected isolation, an
administrator's separate block, a deployment pin or a gateway block.
External agents need a verifiable pause from their current enrollment to
enter a group review. Older external pauses without that evidence can still
use the existing individual controls.

The review binds the responder, workspace, exact target IDs and pause
records. Each target is checked again by the writer. A newer pause stays
in place while other verified targets can resume, with a signed, separate
result for each. A required audit gap or other unresolved write stops
additional resumes. The browser does not replay it, and directs the
responder to Agent controls and the Audit trail. The roster's independent
Pause, Resume and Undo controls are unchanged.

[Fleet ordinary pause tests](../tests/new/test_fleet_resume_binding.py) ·
[Fleet Resume API tests](../tests/new/test_fleet_resume_api.py).

The wheel built from `be11779` started on clean SQLite. In signed Chromium,
a responder reviewed the exact ordinary pauses and could cancel without an
apply. Protected, pinned, gateway-blocked and separately admin-blocked agents
were excluded. A different responder could not reuse the review, and viewer,
auditor, hidden-page and foreign-origin requests were refused. A renewed pause
before apply required a fresh review. A separate renewal mid-batch left that
agent paused while the other two resumed within their existing tool policies.
A post-write audit failure did not cause another submission. Individual
roster Pause, Resume and Undo still called the original individual endpoints.
Signed outcomes survived restart.

Both full PostgreSQL suites passed 5,291 tests with 63 skips. Ruff, Node
syntax validation, the frontend regressions and the diff checks passed.

The sample preview restarted without changing its SQLite rows, settings or
eight audit history files. The Fleet Resume review found no eligible targets
in the saved sample and did not modify the roster.

Fleet **Pause** is tracked in the [next pass](#thirty-fifth-local-verification-pass).

## Thirty-fifth local verification pass

For SS-07, Fleet **Pause** shows the exact active targets and the reason before
the responder confirms. The reviewed reason, actor and workspace are bound to
the proposal. A changed reason or selection before apply requires a new
review. At the write, a changed enrollment, ordinary pause, administrator
block or protected isolation is left in place without preventing other
verified targets from being paused. A new, verified pause can be reviewed by
Fleet **Resume**. A previously blocked agent is not made eligible for Resume.

Each known result is reported separately. A missing audit or uncertain save
stops the batch and prompts a check of Agent controls and the Audit trail.
No release schedule is created. Individual roster Pause, Resume and Undo
still use their existing controls.

[Fleet Pause authority tests](../tests/new/test_fleet_pause_binding.py) ·
[Fleet Pause API tests](../tests/new/test_fleet_pause_api.py).

The wheel built from `6d5258a` started on clean SQLite. Signed Chromium
verified the exact IDs and reason, cancellation without applying, rejection
of a changed reason, and rejection of a stale group before any pause. An
administrator independently blocked one target mid-batch. The other two
were paused and became eligible for Fleet Resume, while the administrator's
block stayed in place. No release schedule was created. Signed outcomes
survived restart, and a failed post-write audit did not replay the action.
The roster's independent Pause, Resume and Undo still worked. SQLite and
PostgreSQL fault checks also confirmed that a failed revocation save leaves
the first agent blocked and ineligible for Fleet Resume, and stops before
touching the next target.

Both full PostgreSQL suites passed 5,316 tests with 63 skips. Ruff, Node
syntax validation, the frontend regressions and the diff checks passed.

The sample preview restarted with its SQLite rows, settings and eight audit
history files intact. The Pause review found five eligible sample targets
without changing their states.

Fleet **Isolate** is tracked in the [next pass](#thirty-sixth-local-verification-pass).

## Thirty-sixth local verification pass

For SS-07, Fleet **Isolate** confirms the exact active targets, reason, and
whether there is a scheduled release. The proposal binds the administrator,
workspace and reviewed targets. A timed proposal also binds its wait and
operation key. Already blocked agents or people are excluded. If a target
changes before the write, it keeps its current state while other verified
targets can continue. Immediate isolation creates no schedule.

A timed release becomes eligible only after both the isolation and schedule
audits are confirmed. It does not run automatically. The due check still
requires an administrator and cannot release a changed isolation, a changed
external control or a newer deployment block. If audit or the saved schedule
cannot be confirmed, the page asks the administrator to check current state
and the Audit trail. It never sends an automatic retry. Existing individual
isolation and scheduled release behavior is unchanged.

[Fleet Isolate authority and persistence tests](../tests/new/test_fleet_isolate_binding.py) ·
[Signed API and due-release tests](../tests/new/test_fleet_isolate_api.py).

The release wheel from `cd2c76c` started on clean SQLite. Signed Chromium
checked both modes, exact targets and timing, cancellation, role and page
restrictions, and refusal of a changed proposal before any write. When a
second administrator separately isolated a target in the middle of a timed
group action, only the other two got schedules. The timed audit records
matched the durable schedules. A restart past the deadline did not release
anything. The administrator then ran due releases and released just those two
agents once. Signed Audit records survived a second restart. A refused
post-write audit returned an uncertain result without retrying the action.
At 390 × 620, the exact details scrolled without horizontal overflow and
both confirmation buttons stayed reachable. Cancel left the sample intact.

Both full PostgreSQL suites on `cd2c76c` passed 5,349 tests with 63 skips.
The product files match that release. The updated unsupported-verb
regression also passed in both focused test postures. Ruff, Node syntax,
frontend behavior and whitespace checks passed.

The sample preview restarted with the original SQLite data, settings and
eight audit history files intact. Both modes reviewed the same five active
sample targets without changing the roster or schedule records.

The [next pass](#thirty-seventh-local-verification-pass) examines occasional
200 ms misses on serial Teams decisions. The browser concurrency gates
remain open.

## Thirty-seventh local verification pass

For SS-12 and SS-06, Teams now reads approval progress from PostgreSQL
without fetching approval text after the vote has been recorded. Both audit
writes and the fresh approval-card read remain in place. If another reviewer
finishes the request during the first reviewer's response, the Teams card
shows the saved outcome, reviewer and time. It does not mix a finished
heading with an earlier vote count.

The targeted PostgreSQL checks passed with and without enforced row security
in both test postures. They cover exact workspace scope, an unbound legacy
row, one- and multiple-reviewer counts, the same person spelled two ways,
and no access to sealed content. Signed Teams tests cover competing approval
and rejection, a read interruption and retry without duplicate audit entries,
and a vote that remains pending while its signed record is delivered.

With no added database delay, Teams response p95 was 191 to 102 ms in one
comparison and 157 to 146 ms in the reverse order. The targeted status read
was faster in all four comparisons, including with added delay. A paired test
of that read on one encrypted connection saved a median 1.96 ms without added
delay and 6.06 ms with it. All serial calls without added delay were under
200 ms. The shared Cloud host does not establish the hosted browser or release
gates. Native and Copilot approval review still use the full state reader.

[Timing and release limits](mvw-performance.md#teams-vote-progress-and-current-card) ·
[PostgreSQL approval tests](../tests/new/test_approvals_queue.py) ·
[Signed Teams tests](../tests/new/test_teams_approvals.py).

The `9a4ff21` wheel started on clean SQLite. Signed Chromium on encrypted
PostgreSQL showed the same exact card at one of two votes. The first reviewer
could see their recorded vote and could not vote again. A separate signed
administrator confirmed the second vote on the native page. The replayed Teams
request showed the final state both before and after restart, with two
attributed signed decisions and no extra vote. An out-of-workspace user and
a viewer could not open restricted records.

Both full PostgreSQL suites passed 5,356 tests with 63 skips each. Ruff and
the diff checks passed. All changed runtime files in the installed wheel
matched the frozen source.

The sample preview restarted with the same SQLite records, settings and
eight audit history files. The six enrolled agents and four waiting approvals
are still available for local testing.

The [next pass](#thirty-eighth-local-verification-pass) tests whether reviews
without a quorum snapshot can skip two reads inside the vote lock.

## Thirty-eighth local verification pass

For SS-12 and SS-06, native and Teams reviews without a bound tally skip two
PostgreSQL reads while holding the vote lock. The exact card, current owner,
claim and decision round are still checked. Copilot continues to read and
compare the tally and pending audit count when they were part of the review.
The actual vote, quorum, finalization and signed outbox checks are unchanged.

The focused tests cover no snapshot, an empty snapshot and a bound snapshot
in the locked verifier. PostgreSQL checks cover changed owner, claim, and
sealed card in a second transaction, without any vote or outbox write from
the stale review. A separate delayed-vote case confirms that a stale Copilot
snapshot cannot apply, the ordinary native review can still accept the next
distinct reviewer, and out-of-order audit delivery cannot finalize early.

The no-delay locked-review p95 fell from 5.63 to 3.54 ms and from 3.61 to
1.74 ms. All 288 revised serial calls were under 200 ms without added delay.
The base missed once, with a 218 ms Teams decision. End-to-end Teams p95
moved in opposite directions in the two no-delay comparisons. The two extra
statements were absent in every timed review, with both signed audits and
the owner lock verified. The hosted release gates remain open.

[Timing and release limits](mvw-performance.md#locked-vote-review-without-a-bound-tally) ·
[Locked review tests](../tests/new/test_postgres_locked_approval_review.py) ·
[Record change tests](../tests/new/test_postgres_locked_approval_drift.py).

The `1d238d7` wheel started on clean SQLite. Signed Chromium on encrypted
PostgreSQL confirmed a two-reviewer request via Teams and Native Approvals.
In a separate case, a native vote changed the tally after Copilot displayed
its review. The stale confirmation was refused without a vote. A fresh
review accepted the second vote and showed the exact receipt. The PostgreSQL
trace distinguished the three native or Teams locked reviews without a bound
tally from the Copilot review that bound one. Both decisions and their signed
records survived restart. Replaying the Teams activity and checking the
Copilot receipt did not add a vote.

Both full PostgreSQL suites passed 5,369 tests with 63 skips each. Ruff and
diff checks passed. The installed wheel's changed runtime files matched the
frozen source.

The sample preview restarted with the original SQLite data, configuration,
and eight audit history files. It still has six enrolled agents and four
waiting approvals for local testing.

The [next pass](#thirty-ninth-local-verification-pass) measures page startup
and first-open latency when Copilot's protected controller loads on demand.

## Thirty-ninth local verification pass

For SS-12, eligible pages still show the same glass Copilot launcher, but
they no longer fetch its controller until someone opens it. No on-load
record request or action was added. The versioned file still needs a signed
session and keeps its no-store policy. In-flight opens are discarded when
the page observes a context or session change. Failed loads wait for the
person to retry.

The signed markup and loader tests cover idle startup, protected asset
delivery, one first load, retries and late responses, and refused loads
when visibility or context changes. The native approval path has not
changed in this pass.

Two matched run orders showed zero controller requests across all 96 revised
navigations before first use. Closed pages transferred 9,355 fewer bytes cold
and 10,098 fewer on a same-session revisit. First opening was slower, with
the record field focused within 98 ms in the measured cases. Median first
paint was earlier on cold visits and slightly later on warm revisits. Tail
times were mixed. This reduces unused traffic but does not establish the
hosted browser-load target.

[Timing and tradeoff](mvw-performance.md#workspace-copilot-at-first-use) ·
[Signed shell and loader tests](../tests/new/test_workspace_copilot_loading.py).

Signed Chromium on encrypted PostgreSQL verified click, Enter and Space,
input focus, load failure and explicit retry, and no second download after
close and reopen in the same document. It also verified a hidden launcher,
exact lookup, Cancel without a write, and the accepted Copilot approval and
signed receipt after restart.

The first browser build treated a genuine sign-in refusal as a connection
failure. The corrected build `987e19d` uses the existing session check to
tell those cases apart. A confirmed refusal clears a pending Copilot open
even when previously authorized script bytes arrive later. A connection
failure alone retains the original session deadline. The signed browser
test confirmed the refusal without a stale request or write. Workspace
change events were also tested with a synthetic document signal.

Both full PostgreSQL suites passed 5,374 tests with 63 skips each. The
default posture passed in a separate clean retry after its first runner
stalled. Ruff, JavaScript syntax and diff checks passed. The changed
runtime files in the wheel matched the exact frozen source.

The offline wheel started on clean SQLite. The sample preview restarted with
its previous SQLite records, configuration, and eight audit history files.
Home, Outside agents, and Approvals still show the launcher without declaring
an eager controller script.

The [next pass](#fortieth-local-verification-pass) compares the same signed
page burst with and without live agent and Teams traffic.

## Fortieth local verification pass

For SS-12, four runs on `176443f` pinned 500 signed page requests to the same
worker and route distribution. Each run started with the same 26 pending
approvals. With no mixed traffic, the slowest document p95 was 5.344–5.512
seconds. With live agents and Teams, it was 7.512–8.179 seconds. All 2,000
documents, both sets of 25 agent workflows, and both signed Teams decisions
completed successfully.

The added wait was mostly in the server queue. Connection checkout stayed
cheap, and driver ingress and response delivery were much smaller than the
queue. Sampled database socket waits and shared CPU throttling both rose. No
runtime change shipped in this benchmark pass, and the 5.19-second hosted
comparison remains open. An isolated Home projection saved 0.856 ms per
read without changing private grant matching. It has not demonstrated a
mixed-burst gain. The sample preview stayed up and both health probes passed.
[Workload and timing evidence](mvw-performance.md#equal-worker-load-with-and-without-live-traffic).

The [next pass](#forty-first-local-verification-pass) attributes database
work on the signed Approvals page and live run start and finish on the same
mixed fixture.

## Forty-first local verification pass

For SS-05 and SS-12, a newly authorized outside agent's live run starts as
active in its first database commit. It no longer passes through a visible
pending state. SQLite and PostgreSQL keep the same owner, title, description,
department and encryption, and no existing goal, event binding, or approval
is claimed. The permission checks and signed audit records for start and
finish are unchanged. A refused insert returns no live run, and a retry
after the store recovers creates one active record.

Two matched run orders show two fewer PostgreSQL transactions per start.
Median database socket wait in the start request fell in both comparisons,
but live-start and slowest-page p95 moved in opposite directions in opposite
run orders. All 2,000 documents, 100 live workflows, and four Teams decisions
succeeded. These trials don't close the hosted speed target.
[Timing and trace limits](mvw-performance.md#fresh-outside-agent-runs-start-active) ·
[Regression tests](../tests/new/test_run_reports_and_links.py).

The installed `9bf9419` wheel started cleanly on SQLite and encrypted
PostgreSQL with enforced row-level security. Signed Chromium checked that a
native approver could cancel without a write and decide the exact card,
while an ordinary viewer and a wrong-origin write were refused.
The owner's outside credential could start, heartbeat and finish its run.
Another agent could not heartbeat or finish it, and a repeated finish was
refused. After restarting the installed app, the exact finished run still
had one episode with its reported cost and tokens, the tool and build
observations, and verified signatures on the start and finish audit entries.
PostgreSQL stored the goal title, description and result as ciphertext.
Copilot does not act as an outside agent. No Copilot behavior changed here.
Both complete PostgreSQL test suites passed 5,377 tests with 63 skips each.
Ruff and diff checks passed.

The loopback sample preview restarted from the updated checkout. Both
health probes passed. The original SQLite records, settings, and eight
audit history files stayed intact, with six agents and four pending
approvals available for local testing.

The [next pass](#forty-second-local-verification-pass) separates wait to enter
the spend-settlement authority fence from PostgreSQL row-lock setup and the
work done under the locks.

## Forty-second local verification pass

For SS-05, SS-07 and SS-12, live-run spend now refuses an unreadable initial
enrollment record rather than building a write from an empty snapshot.
After the store recovers, the spend update uses the saved values and keeps
other agents' records intact. PostgreSQL validates that saved snapshot once
under the existing row lock. The file-backed path keeps its additional
check before writing. The authority fence, permission checks and signed
audit call are unchanged. This protects the meter update, not recovery of a
full live completion after a lost reply.

The lock trace found 423–656 ms median to enter the baseline authority
fence, versus 26–32 ms to enter the record lock. In two matched run orders,
removing one locked PostgreSQL read lowered finish p95 from 2.321 to 1.784
seconds and from 1.738 to 1.553 seconds. Slowest-page p95 did not improve
consistently. All 2,000 documents, 100 agent workflows, and four Teams
decisions completed. This is not a new hosted result.
[Timing evidence](mvw-performance.md#live-run-finish-waits-at-the-authority-fence) ·
[Storage and retry tests](../tests/new/test_external_agents_records.py).

The exact `388dc42` wheel started cleanly on SQLite and encrypted PostgreSQL.
Signed Chromium followed the exact native approval and live run, refused
wrong-role and wrong-origin decisions and a different agent's finish, and
reopened the same completed run after restart. One episode, the reported
spend, token counts, and both verified audit entries survived. A separately
enrolled agent with the same display label retained its existing run,
credential status, and balance. PostgreSQL enforced row-level security on
the goals and episodes and stored the run text as ciphertext. No Copilot
behavior changed. Both PostgreSQL suites passed 5,381 tests with 63 skips
each. Ruff and diff checks passed.

The refreshed loopback sample preview passed both health probes and kept
the original settings, SQLite rows and eight audit history files. Six
agents and four pending approvals remain available for local testing.

The [next pass](#forty-third-local-verification-pass) makes the world-model
portion of live completion atomic under the exact owner and workspace check.

## Forty-third local verification pass

For SS-05 and SS-07, a live finish now rechecks the exact live goal and its
owner under a database write lock. A winning request commits its recorded
steps, one ended episode with cost and tokens, and the new goal status in
one transaction. It also revokes old goal signoffs. A concurrent submission
cannot complete the same goal twice. A blocked state committed first is not
overwritten. That test stands in for expiry and does not verify a scheduled
reclaim. SQLite uses the workspace's own database; PostgreSQL checks the
exact workspace in the locked query and the write.

The regression tests cover two connections reading the same live state,
refusal after ownership or scope does not match, and failures after episode
insertion or before the terminal update. A failure rolls back the steps,
episode, and status so the same agent can retry from the active state. The
old SQLite implementation failed four of these checks. All ten passed on
the revised SQLite and PostgreSQL backends.
[Atomic finish regression tests](../tests/new/test_live_finish_atomic.py).

Spend settlement and signed audit delivery still happen after the world
transaction. An accepted finish whose response is lost is not yet
recoverable. No finish receipt is stored that would tell a retry whether
those separate writes already happened.

For SS-12, two matched mixed run orders show two fewer PostgreSQL commits
on the goal and episode path. The finish median improved in both orders,
but finish p95 was slightly higher. Document p95 results were mixed. All
2,000 documents, 100 agent workflows, and four Teams decisions completed.
[Mixed load evidence](mvw-performance.md#atomic-live-run-finish-writes).

The installed `6c66365` wheel started cleanly on SQLite and encrypted
PostgreSQL. Two authenticated finishes reached the writer boundary with
different results and keys. Only one returned success. The same signed
browser sessions and agent credentials after restart confirmed only the
winner's step, episode, cost, token counts, and signed finish audit entry.
The foreign agent was refused, the separate agent's balance was unchanged,
and the signed native approval retained its original decision. PostgreSQL
enforced row-level security and stored the run text as ciphertext. No
Copilot workflow changed. Both full PostgreSQL suites passed 5,391 tests with
63 skips each. Ruff and diff checks passed.

The refreshed sample preview passed both health probes and preserved the
original SQLite rows, settings and eight audit files. Six agents and four
pending approvals remain available for local testing.

The [next pass](#forty-fourth-local-verification-pass) lets an exact retry
recover the original response after a confirmed finish.

## Forty-fourth local verification pass

For SS-05 and SS-07, the same authorized outside agent can repeat the same
finish after losing the reply and receive the original confirmed result,
including the budget and wall-time flags recorded on the first call. This
works with or without a client key. The stored receipt binds the workspace,
goal, enrollment, report, and unchanged terminal revision. It stores a
digest of the report and the response flags, not another copy of the run
text or credentials. Changed requests, foreign or replaced enrollments,
edited or reopened goals, and legacy terminal goals without a receipt do
not recover that result.

The winner saves a pending receipt in the same transaction as the goal and
episode. After spend settlement and audit acknowledgement, it saves the
confirmed response. An exact retry of an unconfirmed finish receives HTTP
503 and does not repeat spend, audit or drift observation. A different
request is refused. The connection kit instructions now distinguish a
confirmed reply from a finish that needs review in the Operating Record.
[Receipt regressions](../tests/new/test_live_finish_recovery.py) ·
[TypeScript kit](../kits/typescript/README.md) · [.NET kit](../kits/dotnet/README.md).

For SS-12, confirming a first finish adds one PostgreSQL commit. Local
mixed finish medians increased by 105–107 ms. Slowest document p95 was
nearly unchanged. All 2,000 documents, 100 agent workflows, and four Teams
decisions succeeded. These results do not close the hosted page target.
[First-finish timing evidence](mvw-performance.md#confirmed-live-finish-replies).

The installed `1e57d77` wheel started on SQLite and encrypted PostgreSQL.
A loopback relay discarded a successful finish reply. After restart, the
same authenticated agent received the exact original response on two
retries. A changed result, changed key, or different agent was refused.
A second restart preserved the one episode, one charge, original token
counts, and one verified signed finish entry. The native approval and the
unrelated agent's spend were unchanged. PostgreSQL enforced row-level
security and stored the run text as ciphertext. No Copilot workflow changed.
Both full PostgreSQL suites passed 5,411 tests with 63 skips each. Ruff and
diff checks passed.

The loopback sample preview restarted from the updated checkout and kept
the original settings, SQLite rows, and eight audit history files. Both
health probes passed. The six sample agents and four approvals remain.

The [next pass](#forty-fifth-local-verification-pass) makes each new pending
delivery phase safe to repeat with its own durable acknowledgment.

## Forty-fifth local verification pass

For SS-05 and SS-07, a new finish can resume when a charge or audit write
was interrupted. The prepared receipt stores cost, limits, outcome and
signing policy. Spend and its acknowledgment are saved together. A retry
checks the exact stored phase before treating a missing spend acknowledgment
as permission to charge. The audit event has a stable identity and time.
The writer verifies a retained signed event before acknowledging an exact
retry, including across a day boundary. Only after both writes are confirmed
does the API return the saved result.

Failures before and after spend and audit writes recover across a database
reopen without duplicate episodes, charges or audit events. A replaced
enrollment cannot resume an old receipt. Confirmed earlier receipts still
replay their response, and older pending receipts are never guessed at or
re-run. The focused tests also cover a cap change between attempts and a
spend reset after charging.
[Interrupted-delivery regressions](../tests/new/test_live_finish_delivery.py) ·
[Spend acknowledgment tests](../tests/new/test_live_finish_spend.py) ·
[Audit identity and rollover tests](../tests/new/test_live_finish_audit_writer.py).

The secure-default suite also found a false positive in the model-register
privacy check. An unrelated timestamp ended in the short sample marker.
The check still scans all files and database dumps for full samples. It now
requires a numeric token for a rounded sample, with cases for timestamps,
signatures, and exact and rounded samples.
[Model-register privacy check](../tests/new/test_model_register.py).
The full suites on frozen `e55be9e` passed against separate disposable
PostgreSQL instances in both the default and secure-default postures.
Each reported 5,464 passed and 63 skipped. This revision changed only the
privacy test relative to the measured and browser-tested `beb8966` runtime.

For SS-12, the initial restart-safe implementation pushed mixed finish p95
to 5.6 seconds in both run orders. Audit verification now reuses only exact
cryptographic evidence, and spend-marker cleanup shares a later charge's
write. The final build cut finish p95 to 3.465 seconds in its local pair,
still above the 2.041-second matched baseline. Signed document p95 did not
establish a hosted speed improvement. The mixed finish tail remains open.
[Recovery timing and regressions](mvw-performance.md#restart-safe-live-finish-delivery).

The installed `beb8966` wheel started on clean SQLite and encrypted
PostgreSQL. The SQLite test lost the acknowledgment after the spend write.
The PostgreSQL test lost it after the signed audit append. Each first
request returned HTTP 503. After restart, the exact authorized retry
returned HTTP 200. Modified requests and the other agent were refused. A
second restart preserved one episode, one charge, and one signed finish
entry. PostgreSQL retained the original audit hash, enforced row-level
security, and stored goal text as ciphertext. The sample neighbor's balance
did not change. In the local browser, the signed operator saw a single
succeeded episode on the exact scorecard after each restart. The approver
and auditor retained their respective approval and audit access and the
viewer could not open approval state. On the same installed SQLite build,
the signed viewer found the exact agent by ID in Copilot after the second
restart. Copilot opened its native scorecard with one succeeded task and
the same $0.37 charge seen by the operator. The same-description agent's
task did not appear. Management controls were hidden and the browser made
no write requests.

The refreshed loopback sample passed both health probes. Its original
SQLite rows, settings and eight audit history files stayed intact. Six
sample agents and four pending approvals remain available for testing.
In the Cloud desktop, open `http://127.0.0.1:3000/external-agents`, select
an agent, and inspect its run history and spend on the scorecard. To try
Copilot navigation, use the exact enrolled ID shown on the scorecard.
These are read-only checks. The interruption tests use disposable local
accounts and stores, not the sample agents.

The next pass stops overdue heartbeats from extending work. It keeps old
unknown finish receipts out of automatic replay. Reducing waits under the
spend fence and audit identity lock remains open.

## Forty-sixth local verification pass

For SS-05 and SS-07, a live start saves an exact agent-owned origin and the
initial heartbeat in one transaction. The first heartbeat starts after
storage admission, not while the start is waiting for a write lock. A late
heartbeat or first finish refuses to continue, saves one blocked result and
one evidence event in the Operating Record, and does not fabricate a
completed episode or billable charge. A successful earlier finish can still
return its original receipt. The leased timer checks only the deployment
workspace and saves a bounded batch without agent traffic.

The stop and its evidence event commit together. The tests cover SQLite and
PostgreSQL, including forced row-level security with a separate workspace,
zero and unreadable windows, the exact deadline, blocked and reopened runs,
fresh review state, failure rollback, a finish racing the timer, and
unrelated work sharing the same owner. The scorecard reports unavailable
status if an actual marked run has an unreadable last check-in. It does not
silently drop that run. A live stop is recorded in the Operating Record.
It does not yet have a separate signed Audit entry.
[Idle-run regressions](../tests/new/test_live_external_idle_expiry.py) ·
[Timer and leader tests](../tests/new/test_live_run_expiry_timer.py) ·
[Scorecard and Copilot role tests](../tests/new/test_external_agent_live_scorecard.py).
On frozen `e3c5845`, the complete default and secure-default suites each
reported 5,522 passed and 63 skipped against separate disposable PostgreSQL
instances. Ruff and whitespace checks passed.

The installed `e3c5845` wheel passed on SQLite and on encrypted PostgreSQL
with forced row-level security and two native dashboard workers. A read-only
database witness saw one expiry without another agent or browser request.
With the fixture window set to two seconds, it observed the stop after
2.192 seconds on SQLite and 2.950 seconds on PostgreSQL. The last check-in
did not change. A late heartbeat said to stop, the first late finish was
refused, and the run had no episode or charge. Another same-name agent's
$0.11 completed run and unrelated pending work with the same owner were
unchanged.

After clean restart, the signed operator and viewer could find the correct
scorecards. The viewer could use Copilot's exact ID lookup to open the same
one and see the saved expiry. Hiding Outside agents blocked native page and
Copilot navigation. The backing JSON still follows the existing view
permission and does not allow an unauthenticated request. The scorecard
adds no Copilot write or new permission.

For SS-12, the first expiry build reopened PostgreSQL on each timer tick,
and the signed scorecard repeated backend initialization on each read.
The follow-up reuses the dashboard store without reusing role decisions,
deadlines, or status. Routine ticks went from 79 driver statements to two.
The exact scorecard went from 104 statements before expiry to 29 with
expiry and store reuse. Its serial p95 fell from 226–228 to 94–164 ms in
the final matched local orders. The primed 500-arrival burst had no
repeatable slowest-page win. Live start and heartbeat still need work.
[Matched performance evidence](mvw-performance.md#live-run-expiry-and-scorecard-store-reuse).

The sample preview restarted on the same build, with both health probes
returning success. Its original SQLite rows, configuration and eight audit
history files were preserved. The six agents and four pending approvals
remain available on the loopback preview. To check the interface, open
**Outside agents** and select an exact agent ID. A connected agent with a
new live run shows **Live run status** above **Recent tasks**.

Next, make the durable expiry evidence deliver a signed Audit entry without
letting a pending audit reopen or repeat the stop. Keep unknown legacy runs
out of automatic expiry. Improve start and heartbeat latency measured at
each phase, and recheck the hosted speed gates on target resources.

## Forty-seventh local verification pass

For SS-05, SS-07, and SS-12, PostgreSQL start and heartbeat now read the
current trust and enrollment records in one scoped statement, after the
emergency-stop check. They do not carry a credential-time trust decision
forward from the gateway. Revoked and staged agents, contained agents,
wrong-workspace goals and unreadable records still cannot start work or
extend a run. SQLite keeps its existing reads. The deadline remains bound
to the exact live goal under the store lock.

The PostgreSQL live-start write no longer reads the migration marker for
legacy encrypted reads. It still binds the workspace and commits a sealed
goal and its origin together. A missing encryption key or a failed origin
write leaves no live goal. The three focused PostgreSQL checks cover
pooled and single-connection use. The broader focused run passed 232 tests
in each posture, including forced row-level security across two workspaces
with the same enrolled agent ID.
[Live authority snapshot tests](../tests/new/test_live_run_authority_snapshot.py) ·
[PostgreSQL live-start cost tests](../tests/new/test_live_start_postgres_cost.py).
The complete default and secure-default suites on frozen `9ce717d` each
reported 5,553 passed and 63 skipped with separate disposable PostgreSQL
instances. Ruff and whitespace checks passed.

The instrumented local comparison confirmed two fewer PostgreSQL statements
per live start and one fewer per heartbeat. The authority read was faster
at the median in both orders. End-to-end start and page p95 did not improve
in both orders, so no hosted or release gate is marked passed. The clearest
next latency target is the shared audit writer within each process. Waiting
for its local lock reached 508–818 ms p95 on live starts, compared with
16–25 ms p95 for the durable flush.
[Matched latency and worker-hop evidence](mvw-performance.md#live-run-authority-read-and-audit-lock-attribution).

The installed `9ce717d` wheel passed on SQLite and encrypted PostgreSQL
with two workers and forced row-level security. An independent read-only
witness saw one expiry after the two-second test window without any further
request to the app. A late heartbeat and a first late finish were refused
without an episode or charge. The audit chain verified before and after
restart, retaining the same single signed start for the exact goal and no
signed finish. Expiry still has its durable Operating Record event but no
separate signed Audit entry. The same exact scorecard and its Copilot link
remained readable with signed sessions after restart. Hidden routes and
unrelated records kept their existing isolation.

The local sample restarted on the same build with both health probes
passing. Its six agents, four pending approvals, original SQLite rows,
settings, and eight audit history files were preserved.

Next, let a live start proceed while a different run's finish is waiting
for the shared audit identity guard. A controlled concurrency test must
still show one verified chain, durable flushes, and one retained receipt
across a day boundary. Also exercise a failed live-start audit append.
The start path does not check a false append result, and the healthy
restart check does not cover that case. Keep signed expiry delivery and
the hosted speed gates open.

## Forty-eighth local verification pass

For SS-07 and SS-12, a strict live finish now selects its file and signer
under the local audit sink lock, then releases that lock before taking the
shared identity guard. An unrelated signed start can proceed while a finish
waits there. Signed appends take the day, signer and append locks in
the same order. Exact receipt checks, signed-chain verification and the
durable append still run under their existing file and identity guards.
Other strict audit kinds keep their existing sink-lock scope.

At a day boundary a live finish releases the identity guard before selecting
a new writer, then repeats exact retained-event verification under a fresh
guard. This matters when the first append is visible after a failed flush
or when an authorized retry wins the gap. The old code could append the
same finish to the next day's file. The new tests prove the original row is
re-flushed, not copied, and the chain still verifies. A same-day
unconfirmed append still gets no successful acknowledgment on that attempt.
[Writer lock and rollover regressions](../tests/new/test_live_finish_audit_lock_scope.py) ·
[Signer lock order and durability](../tests/new/test_audit_signer_lock_order.py).
The focused audit group passed 90 tests in both security postures. Its
baseline controls reproduced the held sink, the old signer lock order,
and the extra rollover row when a flush acknowledgment was lost.
The full PostgreSQL suites on frozen `a4289d3` each passed 5,565 tests with
63 skips in the default and secure-default postures. Ruff and whitespace
checks also passed.

In the matched signed local burst, finish p95 moved from 4.950 to 3.456
seconds and from 4.494 to 3.773 seconds. Starts and slowest-page p95 also
improved in both run orders. Finish wait on the local sink fell from
921–1,399 ms to under 0.01 ms p95, while wait on the shared identity guard
grew. The local comparison does not establish a hosted speed pass.
[Matched audit lock timings](mvw-performance.md#let-live-starts-pass-a-waiting-finish).

On the installed `a4289d3` wheel, a fixture withheld the acknowledgment
after a real signed finish append. The first request returned HTTP 503.
After restart the same authenticated request returned HTTP 200 twice.
A changed result, changed request key and another agent were refused.
SQLite and encrypted PostgreSQL each kept one original signed start, one
original signed finish, one episode and one $0.37 charge. The exact audit
rows and chain verified after both restarts. PostgreSQL kept row-level
security active and goal text encrypted, and the same-name neighbor's
$0.11 run was unchanged.

After the second restart the signed viewer could look up the exact agent
in Copilot and open its native scorecard to see the same single result as
the operator. No write or management control was offered to the viewer.
Approval access and wrong-origin refusal were also unchanged.

The same build restarted the loopback sample and passed both health
probes. The original SQLite rows, settings, eight audit history files,
six agents, and four pending approvals were preserved.

Next, measure the cost of each worker's first signed-chain verification
under the shared identity guard. Test whether warming an exact prefix
outside that guard can shorten the critical section. The authoritative
check must still reread current bytes and trusted keys under the existing
locks, verify the suffix or fall back to a full scan, and flush the signed row
before success. Keep failed live-start audit acknowledgment, signed expiry
delivery and the hosted page gates open.

## Forty-ninth local verification pass

For SS-07 and SS-12, a one-day baseline recorded a prefix miss on all four
workers' actual first live-finish proofs. The three misses inside the timed
burst rehashed 228–234 rows and held the shared identity guard for
792–828 ms. The other 22 timed finishes reused exact prefixes and
rehashed a median of two suffix rows. The baseline traced both untagged
priming and measured calls so a first timed request was not assumed cold.

The experimental `5907ec1` moves one bounded prefix verification per
local writer and audit day ahead of that shared guard. It reads at most
two MiB from a private descriptor and uses only complete rows. It neither
reads retained days speculatively nor adds a cloud unwrap for deployments
with a wrapped signing key. Other audit paths and rollover recovery are
unchanged.

The write or receipt acknowledgment still rereads current audit bytes,
resolves trusted keys, and checks the exact receipt under the existing
locks. It verifies any suffix or scans again when the proof does not match,
and durable flush is still required. Tests cover a valid appended suffix,
a same-size rewrite, changed trust, an exact receipt added while warming,
single-flight behavior alongside an ordinary start, and a speculative
read failure that falls back to normal proof. A delayed warmer cannot
replace a newer successful proof. The nine added tests are in
`tests/new/test_live_finish_proof_prewarm.py` on the experiment.
On frozen `5907ec1`, the full default and secure-default PostgreSQL suites
each passed 5,574 tests with 63 skips. Ruff and whitespace checks passed.

The offline installed wheel was verified on SQLite and encrypted PostgreSQL.
In each fresh restarted process, a new outside agent's first signed finish
verified the prefix speculatively, then the authoritative verifier matched
17 lines under the guard. Restart preserved the new run's one signed start,
one signed finish and $0.17 charge. It also preserved the separate original
run and its $0.37 charge after a lost audit acknowledgment and exact retry.
Wrong result, request key and agent could not recover the original receipt.
The signed viewer reached the same native scorecard through Copilot without
write access. PostgreSQL row-level security stayed enforced.

The two matched run orders cut shared-guard wait from 1,698 to 312 ms and
from 2,056 to 319 ms p95. But finish HTTP p95 improved by 566 ms in one pair
and regressed by 722 ms in the other. The slowest page improved by 317 ms
in one pair and regressed by 2,129 ms in the other. Retained audit behavior
and reduced lock time are not proof of a reliably faster product. The
candidate is preserved on `codex/experiment-live-proof-prewarm` and did
not replace the current runtime or the sample preview. The sample remained
healthy on loopback without restart. [Cold prefix timings](mvw-performance.md#verify-the-first-live-finish-prefix-before-the-shared-guard).

SS-12 remains open. Qualify changes against user-facing p95 under controlled
resources before promoting them. First separate proof work from document
admission and CPU contention in the comparison. SS-05 and SS-07 still need
failed live-start audit recovery and signed expiry delivery.

## Fiftieth local verification pass

For SS-12, the baseline page-only versus mixed comparison pinned four app
workers to two cores, PostgreSQL to a third, and the driver to a fourth.
Adding live workflows raised the slowest route's p95 from 7.343 to 8.164
seconds and from 6.205 to 7.770 seconds. That did not reach the predeclared
one-second penalty in both orders. Even without live traffic, the same
slowest requests spent at least 96% of their time waiting for page admission.
The next performance comparison should target time holding a page slot and
effective throughput. The hosted release gates still need a separate run.
[Controlled page-queue comparison](mvw-performance.md#isolate-live-traffic-from-the-signed-page-queue).

For SS-05 and SS-07, a real enrolled fixture reproduced HTTP 201 after a false
audit acknowledgment and HTTP 500 after a configured audit refusal. The new
flow reserves a blocked goal and an exact scoped receipt in one database
transaction. The prepared origin cannot run or accept heartbeat or finish.
It records the start request and verifies or re-flushes exact retained
evidence before a separate transaction starts the first heartbeat and
activates the goal. An app-owned authority fence covers the final fresh
trust and enrollment check and activation. The emergency stop is refreshed
there, after potentially waiting for audit. A signed audit entry says the
start request was recorded, not that the goal already started.

An exact retry key is optional. A same-enrollment, same-body retry can return
the same still-active goal without starting its heartbeat again. A changed
or unavailable start returns HTTP 409, and an unconfirmed start returns
HTTP 503 with no run ID. Keyed runs do not store a raw retry key. Older
keyless clients still work, but should not blindly repeat a lost start
response. Schema 60 adds a unique scoped-address index without changing old
run records. [Client behavior](connect-an-agent.md#live-runs-and-check-ins) ·
[Admission and retries](../tests/new/test_live_start_audit_admission.py) ·
[Storage and rollback](../tests/new/test_live_start_storage.py) ·
[Audit durability](../tests/new/test_live_start_admission_audit.py).

The installed `c71bc3c` wheel passed three-process restart checks on SQLite
and encrypted PostgreSQL. A real signed append followed by a withheld
acknowledgment returned 503 with no run ID or heartbeat interval. The goal
stayed blocked with no first heartbeat across restart. A changed request
returned 409. The exact retry returned 201, and a second replay returned
the same run without refreshing its heartbeat. A final restart retained
one active goal, one verified signed admission and no premature episode or
charge. The correct agent could check in and another agent could not.
PostgreSQL enforced row-level security, contained no corresponding rows
in a separate workspace, and kept the receipt and goal text encrypted.
The signed viewer reached the same scorecard through Copilot and could not
manage the agent. Both stores reported schema 60.
An offline rehearsal using the same wheel upgraded a backup of the original
loopback sample from schema 59 to 60. The partial start index was present
after the upgrade and every row across 39 existing data tables was unchanged.

The TypeScript kit compiled and all nine mock tests passed, including a
lost start reply and exact manual retry. The .NET kit supports the same
request field and has mock tests, but a local .NET SDK was unavailable to
run them. Neither kit automatically repeats an uncertain start.

For SS-08, the compact Copilot now lets an authorized administrator choose
one named Settings section or platform card and open it at its native
heading. It returns only the fixed title, ID and local link. It does not
load settings values, contact providers or write changes. The same native
locks, validation and confirmations apply once the administrator arrives.

Signed Chromium exercised keyboard navigation to Foundry, narrow-screen
navigation to Workday, same-destination focus, stale or unreadable results,
and denial for a viewer. No Copilot write or settings-value request fired.
A native cancel left the setting unchanged, and a confirmed native save
survived a clean SQLite restart. Existing native tests cover mocked providers.
In-panel edits and live provider verification remain open.
[Settings navigation tests](../tests/new/test_workspace_copilot_settings.py).

Both complete PostgreSQL test suites on frozen `5669a68` passed 5,631 tests
with 63 skips each. This uses the same runtime as the installed `c71bc3c`
wheel. The rerun exercised rollback on the new pending origin, and the
Ekko privacy test inspected its actual script rather than the unrelated
Settings navigation that follows it in the page. Ruff, whitespace and both
modified dashboard JavaScript syntax checks passed.

The loopback preview restarted on the verified runtime and reached schema
60. Both probes passed. The original SQLite rows, settings, eight audit
history files, six agents and four waiting approvals were retained. The
new private exact Foundry Settings link and live-start API description
returned successfully from the running preview.

## Fifty-first local verification pass

For SS-12, the exact vote-only experiment removed one SQL execute from
all 52 sampled Approvals traversals without changing protected card reads
or workspace visibility. Worst-route HTTP p95 changed from 5.917 to 6.428
seconds and from 6.662 to 6.056 seconds in the two orders. This did not pass
the requirement of at least 5% improvement in both orders. The experiment
stays off the default runtime. Measure the common work each admitted page
does before increasing the slot limit or making another small query change.
The hosted page gate remains open. [Matched vote-query timing](mvw-performance.md#measure-the-vote-only-query-change-under-page-load).

For SS-05 and SS-07, the original live-run stop now saves a pending receipt
in the same transaction as the exact Operating Record event. A separate
bounded task under the same elected timer delivers the event, so waiting
for Audit does not block later expiry sweeps. Each receipt is bound to the
original workspace, event, owner and business time. An unsigned intent
can be strengthened before delivery and cannot later be acknowledged with
unsigned evidence. Already written signed rows are verified and flushed
again on an exact retry. The drain keeps working when the check-in window
is zero or the outside agents gateway is off. It does not create an episode,
charge spend, or backfill historic and unmarked work.

The Operating Record and exact viewer scorecard remain authoritative for
whether the run stopped. The audit role can see separate expiry and recording
times after delivery. No direct audit link or write access was added to
Copilot or to views for other roles. [Bounded delivery and shutdown tests](../tests/new/test_live_expiry_delivery.py) ·
[Atomic storage, restart and RLS](../tests/new/test_live_expiry_audit_storage.py) ·
[Exact audit durability](../tests/new/test_live_expiry_audit_writer.py) ·
[Native Audit presentation](../tests/new/test_audit_live_expiry_presentation.py).

The installed `51dc424` wheel passed three-process signed browser and restart
checks on SQLite and encrypted PostgreSQL. An independent read saw the
blocked run and its pending receipt before a real signed append. The first
process then lost the append acknowledgment. A clean restart with idle
expiry off delivered that exact receipt and retained the original signed row.
A third process confirmed no duplicate, no completed episode or charge,
and an unchanged same-name neighbor. A late heartbeat and finish still
could not authorize work. PostgreSQL also proved workspace isolation under
forced row-level security and encryption of saved run and event text.

The signed viewer opened the exact expired scorecard from Copilot but was
denied Audit. The auditor saw the expiry evidence and separate recording
time but could not change agent controls. An offline rehearsal with the
same wheel upgraded a copy from schema 60 to 61, added the partial pending
index and preserved all rows across 39 existing tables.

Both complete PostgreSQL test suites on frozen `51dc424` passed 5,687 tests
with 63 skips each. Ruff and whitespace checks passed. The loopback preview
restarted on the verified runtime, reached schema 61 and passed both health
probes. The original SQLite rows, settings, eight audit history files, six
agents and four waiting approvals were retained. The native Audit page
returned successfully from the running preview.

## Fifty-second local verification pass

For SS-12, the signed page-slot trace accounted for the largest shared worker
costs in Jinja rendering, signed identity resolution and role lookup. The
largest route-specific costs were Home section assembly and Approvals card
preparation. Thirty-one to 36 config snapshot calls still performed only one
median global file read per sample. The slowest Home requests spent at least
96.7% of their own time waiting for a page slot.
[Admitted work trace](mvw-performance.md#attribute-work-inside-a-signed-page-slot).

The OIDC experiment halved config and secret-provider reads for each signed
cookie verification, keeping the live session check. The four matched runs
had 2,000 successful signed pages, but the worst route was 16.2% slower and
3.2% faster in the two orders. This misses the minimum improvement of 5%
in both orders. The experiment remains off the default runtime. The hosted
5.19-second result has not been requalified. Next, size the avoidable work
in rendering and page projections while keeping complete approvals and
current permissions.
[Matched OIDC timing](mvw-performance.md#test-one-oidc-configuration-per-signed-cookie-verification).

For SS-09, Copilot opens an exact saved Model by its displayed name. It
uses the native view floor, current workspace and page visibility before
reading one record. The response contains the display name, ID and local link
only. Copilot does not sync the register, contact providers, return monitoring
details, or change records. Owners, spend, drift and writes remain open for
Copilot. [Exact Model tests](../tests/new/test_workspace_copilot_models.py) ·
[Local Model walkthrough](model-drift.md#find-a-model-with-copilot).

The offline installed `ec6a447` wheel ran the native register and exact
Copilot link in signed Chromium on desktop and mobile. A wrong or late reply
could not offer a record, a neighboring name opened only its own model, an
outside workspace returned 404, and the viewer could not edit. A clean SQLite
restart kept both saved models. The delivered Copilot controller matched the
wheel bytes and made no write or sync requests.

On frozen `ec6a447`, both complete PostgreSQL test postures passed 5,703
tests with 63 skips each. Ruff, Copilot JavaScript syntax and whitespace
checks passed. The loopback preview restarted, passed both probes and
showed the new Model option. A missing name returned a private 404. It
retained the original SQLite rows, settings, eight audit history files,
six sample agents and four waiting approvals.

## Fifty-third local verification pass

For SS-12, timing the original row loops on the unchanged release found
2.537 ms of median Jinja row CPU for 26 Approvals and 1.657 ms for 25 Outside
agents. The byte checks passed. Two deeper scanner probes exceeded the
instrumentation limits, so neither was used to rank scanner costs. The
separate encrypted field experiment removed three structural parses per
bound field without removing the authenticated open. Across two local
orders, the worst-route p95 improved 7.0% and 0.02%. This did not pass the
5% requirement in both orders, so the parser experiment is not in the
default release. The hosted 5.19-second result remains open.
[Row timing](mvw-performance.md#measure-the-actual-signed-jinja-row-loops) ·
[Matched encrypted-field timing](mvw-performance.md#test-one-decode-of-a-bound-approval-text-envelope).

For SS-08, the installation-wide access-key warning window now uses a
reviewed save from the native Settings row or the compact Copilot. Both
show the exact current and proposed values before confirmation. A newer
save or reset invalidates an open review. The server checks the current
setting, layer revision, actor and workspace inside the settings write
lock, then uses the existing validation and audit writer. A cancel or
same-value review does not make a change. The deployment can still lock
the field. This does not extend to edits of other settings, provider checks,
actual key expiry or rotation. The existing native reset and legacy API
remain compatible.
[Server tests](../tests/new/test_reviewed_warning_days.py) ·
[Try the warning window](defaults.md#access-keys).

Signed Chromium ran the exact offline installed `9c80080` wheel with two
installation administrators and a viewer. The first administrator reviewed
14 to 21 days, and the second saved 28 while that review was open. The
stale apply returned 409, leaving the saved file and audit unchanged. A
fresh Copilot review saved 21 days. Cancel and same-value reviews made no
apply request. The viewer was denied, a copied review from the other actor
was refused, and invalid range and foreign-origin requests could not apply.
The saved value, both signed audit entries, and signed sessions survived
clean restart. Both focused suites passed 267 tests, and five standalone
client tests passed, including an uncertain reply with no automatic retry.

Both full PostgreSQL test postures passed 5,725 tests with 63 skips each
on frozen `9c80080`. Ruff, JavaScript syntax and whitespace checks passed.
The loopback preview restarted on that runtime. Both probes and the native
and Copilot controls responded, and the served warning controller matched
the verified checkout. The original settings, SQLite rows and eight audit
history files were retained, with six sample agents and four waiting approvals.

## Fifty-fourth local verification pass

For SS-07, an auditor can open a retained signed **Run expired** entry by
its exact address in Audit or Copilot. The native detail shows the agent
and task, and distinguishes the business expiry time from when Audit
recorded it. The address uses the recorded segment day, including when
delivery crosses midnight. Direct lookup checks the selected signature.
**Check this entry** verifies the bounded day chain. A failed explicit
check withholds the expiry detail. Limit links keep their existing behavior.
No detail link or audit access was added to a viewer's agent scorecard.
[Exact expiry tests](../tests/new/test_audit_live_expiry_presentation.py) ·
[Audit trail walkthrough](home-and-audit-trail.md#audit-trail).

The exact installed `cac91b3` wheel passed signed Chromium checks through
four native process generations on SQLite and encrypted PostgreSQL. The
real timer expiry survived a lost signed audit acknowledgement and restart.
A separately signed synthetic earlier-day expiry for another task of the
same agent proved that both links use the actual append day. The earlier-day
locator returned 404. A viewer received 403 and a signed auditor in another
workspace received 404 for a copied link. Ordinary opens did not check the
whole day. The explicit check verified it. The detail disclosed no raw
fields, and expiry made no completed episode or spend charge. PostgreSQL
verified encrypted saved content, forced row-level security and no foreign
rows. Both focused test postures passed 133 tests.

Both full PostgreSQL postures passed 5,733 tests with 63 skips each on
frozen `cac91b3`. Ruff, Copilot JavaScript syntax and whitespace checks
passed. The preview restarted from that runtime and passed both health
probes, native Audit and the private missing-entry check. The exact
Copilot controller matched the verified source. The original SQLite rows,
settings, eight audit history files, six sample agents and four pending
approvals were retained.

For SS-12, staged the separate-resource listener preflight with a fixed
warm upstream pool and natural worker assignment. This Cloud did not have
the independent app, PostgreSQL, proxy and driver budgets, so no target-like
timing or listener change was attempted.
[Listener preflight](mvw-performance.md#check-listener-test-capacity-before-traffic).
The separate offscreen Approval paint trial stopped on a card visibility
check and did not change the default styling or qualify browser latency.
[Offscreen rendering trial](mvw-performance.md#check-whether-offscreen-approval-cards-can-render-later).
A separate local two-core harness was prepared, not timed. It holds total
page slots and database pool capacity fixed while changing worker count.
Its live worker, pool, and workload checks remain unverified. It cannot
replace the independent-resource listener comparison.

## Fifty-fifth local verification pass

For SS-12, the previously staged two-core diagnostic verified live worker
count, slot caps, both pool families and identical route totals before
accepting a result. All 2,000 signed pages succeeded. Two workers with
eight slots each made the worst-route p95 25.2% and 13.6% slower than
four workers with four slots each. Keep the existing layout. The diagnostic
used frozen `6c426fc` on shared Cloud resources and did not run the hosted
or warm-proxy comparison. The 5.19-second hosted result stays open.
[Matched worker timing](mvw-performance.md#compare-two-and-four-workers-on-two-app-cores).

For SS-06, native low- and medium-risk approvals now confirm the exact
request number, target and action before applying a vote. High-risk and
critical acknowledgements remain. Cancel and an invalidated review send
no decision. Neither authority nor the existing binding changed.

Native and Copilot decision responses now include a tally only when it
was read successfully. An audited vote and an unavailable tally are two
different facts. The native page confirms the save without inventing a
count or saying how many more votes are needed. A save waiting for Audit
remains ineffective. An interrupted reply advises checking the saved
request before trying again. No automatic decision retries were added.
[Receipt tests](../tests/new/test_approval_receipt_tally.py) ·
[Native walkthrough](home-and-audit-trail.md#review-a-request).

The installed `67f0416` wheel passed signed Chromium checks on SQLite and
encrypted PostgreSQL with same-title, different-target requests. Native and
Copilot cancel sent no decision. The first native vote on the selected
two-person request
saved and delivered its exact audit receipt before a one-shot tally read
failure. The response omitted both tally headers and the page disabled
repeat approval without guessing. Reload and clean restart showed the real
one of two votes. A distinct approver confirmed the second vote and the next
restart retained both signed decisions exactly once. The viewer and responder
were denied. The neighboring request stayed pending and no agent execution,
episode or spend was recorded. PostgreSQL verified encrypted approval data,
forced row-level security and no foreign rows. The served approval script
matched the installed wheel. Both focused postures passed 137 tests and six
client protocol checks passed.

Both full PostgreSQL postures passed 5,745 tests with 63 skips each on
frozen `67f0416`. Ruff, JavaScript syntax, and whitespace checks passed.
The preview restarted and passed both probes and a read-only Approvals
check. It serves the verified receipt controller and retained the original
SQLite rows, settings, eight audit history files, six sample agents, and
four pending approvals.

## Fifty-sixth local verification pass

For SS-06 and SS-10, the exact native Factory release card and its status
response now use the existing Factory reviewer rule. The last editor and
the submitter each see why they cannot approve. This does not depend on
which one requested the release or whether other approvals allow a person
to vote on their own request. Reject remains available and an unrelated
eligible approver can review the same version. The vote and settlement rules
did not change. Copilot can still find the request and open its native
card, without an in-panel release decision.
[Exact role tests](../tests/new/test_agent_factory.py) ·
[Factory review walkthrough](agent-factory.md#building-an-agent).

The installed `4e410c7` wheel passed signed Chromium checks on SQLite. One
reviewer edited the Factory definition, a distinct reviewer submitted the
locally tested version, and neither could approve. Their exact-card notes
matched the scoped status response. A third, eligible reviewer could
approve, and a viewer received 403. Approve and Reject cancellations sent
no vote. Copilot opened the same native card, with no in-panel decision.
After a clean restart the exact version and binding were still pending
with zero votes. No agent was released, and no provider call was made.
Both focused test postures passed 278 tests with 7 skips each.

Both full PostgreSQL postures passed 5,746 tests with 63 skips each on
frozen `4e410c7`. Ruff and whitespace checks passed. The sample preview
restarted and passed `/livez`, `/readyz`, and the native Approvals read.
It retained the original SQLite rows, settings, eight audit history files,
six sample agents and four pending approvals.

For SS-12, sizing from 13 previous signed Approvals requests found a mean
9.5 ms of worker CPU in card preparation and row rendering, excluding
vote reads. Even optimistic equal-cost scaling left less than 0.4 ms for
23 compact summaries before missing the proposed 8 ms savings, before any
extra review request. This is an estimate, not a measured improvement.
Do not change the default queue on that evidence. Test a single fresh native
review next when the user already has an exact request ID, without replacing
existing links or changing who can read or decide the request. The isolated,
untimed prototype `8f543d1` has not been installed or tested. Require one
exact row lookup with no queue read, at least 8 ms lower mean worker CPU,
and at least 25% and 20 ms lower decision-ready p95 in both desktop and
mobile comparisons. Verify role, freshness, write, and restart parity
before changing an existing workflow. Check where an exact URL appears
in browser history, referrers and deployment access logs. Hosted latency
qualification remains open.

## Fifty-seventh local verification pass

For SS-12, the isolated `238fd4f` direct-review candidate checks the exact
current row with the existing page, workspace, role and content rules. It
reuses the native card and decision flow. The ordinary queue, counts and
fragment links are unchanged. Focused tests with both SQLite and PostgreSQL
verified the one-row path without a queue read, matching card content,
private and missing rows, revoked grants, ambiguous IDs, and decision
receipts. Both test postures passed 25 tests. Ruff and whitespace checks
also passed. The exact page suppresses the bookmark as a browser referrer
and the app redacts its query from the access log. Neither changes browser
history or ingress logging.

Signed Chromium on the installed candidate proved that the same card was
in view on desktop and mobile. Desktop Tab entered the reviewed card and
Cancel restored its trigger without a vote. A confirmed browser write sent
the real local origin without a referrer. One interrupted reply displayed
an uncertain outcome without retrying. A clean restart retained one signed
decision, left the neighboring request pending, and returned no card for
the completed request. The viewer and missing-record checks denied access.
The browser made no waiting-count request or external call.

In opposed local browser runs, the same known card was ready 29–34% sooner
on desktop and 39–43% sooner on mobile. The PostgreSQL one-card comparison
showed no consistent worker CPU gain. The 26-card PostgreSQL check verified
the expected reads and stopped before timing because the added observer
exceeded its overhead limits. The lean follow-up's untraced 26-card batches
used 8.86–11.19 ms less whole-worker CPU per document, but another observer
check still stopped both formal timing blocks. Do not substitute the
untraced result for the offloaded CPU target or an HTTP p95. Try a plain
client-timed comparison and verify the one existing Home link with the same
signed workflow. The candidate and workflow links remain outside the sample
preview. The hosted 5.19-second result and Round 4 qualification remain open.
[Matched direct-review measurements](mvw-performance.md#open-a-known-approval-without-loading-the-queue).

Isolated `d717ba0` connects only an already visible waiting item on Home
to the exact review and preserves the old fragment on that card. The main
Home Approvals links still open the full queue. Focused Home and exact-review
tests passed 53 in each posture, including PostgreSQL. Signed Chromium on the
installed build followed the actual Home link, reviewed the same stored card,
and verified Tab, Cancel, the full-queue link, Back, and the viewer and private
request refusals. No vote was sent. The full combined suites and rollout are
open. The sample preview still serves the previous build with its original
six agents and four pending approvals, and both probes passed.

## Fifty-eighth local verification pass

For SS-06 and SS-12, the native dashboard completed the direct-review
comparison without in-app timing hooks. All 1,024 signed PostgreSQL documents
passed. In the 26-card fixture, HTTP p95 fell from 46.85 to 28.30 ms in the
first order and from 53.82 to 37.57 ms in reverse. Mean whole-worker CPU
fell by 11.11 and 13.26 ms. Both latency and CPU gates passed. The one-card
case stayed within both nonregression limits. These results cover only
opening an already known request. The earlier offload measurement, mixed
traffic qualification, and hosted 5.19-second result stay open.
[Uninstrumented signed comparison](mvw-performance.md#open-a-known-approval-without-loading-the-queue).

The selected consumer is one already authorized waiting request on Home.
The full queue, the existing native card and decision, and Copilot and
Teams links stay unchanged. The Azure guide explains how to keep the
new query out of proxy logs without dropping it from the forwarded request.
[Native review walkthrough](home-and-audit-trail.md#review-a-request) ·
[Azure post-deployment checks](deploy-azure.md).

The signed installed `d717ba0` browser pass checked the real Home link,
exact card, Cancel, Back, and the full queue. A separate signed run checked
loss of a decision reply and recovered one recorded vote after restart.
Both full PostgreSQL postures passed 5,760 tests with 63 skips each. Ruff
and whitespace checks passed. The integrated preview serves the same
application and test files as that frozen source. It restarted with six
sample agents, all four pending requests, the original SQLite rows and
settings, and eight audit history files. Both probes passed. All four Home
links opened only their exact card, the full queue still showed all four,
and an unknown request returned no card.

For SS-07, **P1 · Open the signed evidence for an ordinary isolation**.
When Agent controls asks an operator to check Audit after an uncertain
result, an auditor should be able to tell two successful isolations of the
same agent apart. Open only the selected signed event under the existing
Audit and workspace rules. Show the agent and recording time without
exposing the reason or implying current containment. Do not guess which
historical events were scheduled. Verify integrity on request and after
restart, and leave Copilot out until it recognizes this event separately.
Isolated candidate `e979238` passed 245 focused SQLite tests in each
posture after two expected baseline failures. PostgreSQL, installed-browser
and restart verification remain open. It did not change the sample preview.

## Fifty-ninth local verification pass

For SS-07, the native Audit list now links to the exact signed event for a
new successful outside-agent isolation without a release schedule. It shows
the agent and the time Audit recorded the event, not the reason, actor, or
current containment. The server marks the ordinary operation in its existing
audit append. It does not write a second event or change the control action.
Scheduled, unmarked historical, unsuccessful, and untrusted events do not
gain these links. Opening an entry authenticates the selected row in the
bounded read. **Check this entry** is still a separate day verification.
Existing Limit, run-expiry, and Copilot Audit links are unchanged.
[Exact isolation tests](../tests/new/test_audit_isolation_presentation.py) ·
[Native Audit guide](home-and-audit-trail.md#audit-trail).

Signed Chromium on the installed `e3753db` build tested Isolate, End isolation,
and Isolate again for one synthetic agent on SQLite and on PostgreSQL with
encryption configured and row-level security enforced. The two isolation
entries had distinct signed links. Cancel sent no write, and the three
confirmed controls wrote three signed events. The first isolation was still
readable after End isolation and after a clean restart. Opening an entry
did not verify the whole day. The explicit check did and reported success.
The viewer was denied, an auditor in a different workspace could not find
the entry, and neither End isolation nor an unknown address opened an
isolation detail. Copilot did not accept the new isolation locator.

Both full PostgreSQL postures passed 5,775 tests with 63 skips each on the
frozen `e3753db` source. Ruff and whitespace checks passed. The sample
preview restarted from that source with the original SQLite rows, settings,
eight audit history files, six agents and four pending approvals. Audit and
both health probes returned 200, and an unknown exact Audit entry returned
404 without a detail. All four existing Home links still opened only their
intended request, and the full queue retained four requests. No example
isolation was inserted into the sample trail.

The next Copilot slice is read-only lookup of that same saved Audit entry.
Reuse native permission, workspace, visibility, and row checks. Show the
agent and recording time, then link to the native entry. Keep the chain
check deliberate and native. Do not imply current containment or add
controls. Verify same-agent history, denied access, and retained links.

For SS-12, staged isolated `c56b29c` to test less Audit-list work. It stops
formatting once it has enough matching rows for the requested page and one
lookahead. It still reads the entire bounded tail and checks the same
reports and duplicate entry hashes. Export and exact verification do not
change. Three baseline projection-count checks failed as expected and all
nine focused candidate tests passed on SQLite. Timing and rollout are open.

## Sixtieth local verification pass

For SS-12, the Audit list candidate stops formatting after it finds enough
matching entries for the requested page and one to tell whether more exist.
It still reads the whole bounded tail, reports read failures and limits, and
checks for duplicate signed entry hashes across the tail. The requested
page, filters, and ordering stay the same. Export, exact verification, and
the permission checks stay on their existing paths. The combined `4ca468b`
candidate passed 106 focused Audit tests in each SQLite posture. Ruff and
whitespace checks passed.
[Audit pagination and integrity tests](../tests/new/test_audit_list_lookahead.py).

Signed Chromium on the installed baseline `e3753db` and candidate
`4ca468b` showed the same 135 signed rows in the same order across three
pages. Rare and date filters, empty results, exact isolation and expiry
links, and explicit verification matched. Viewers were denied, and a
signed auditor in another workspace could not open copied links. The
candidate kept the same ledger bytes after restart. The browser sent no
write or external request.

The sealed PostgreSQL fixture passed all 18 parity controls and 512 plain
HTTP requests in the opposed comparison. At 10,000 rows, HTTP p95 fell
from 739.01 to 597.04 ms and from 750.52 to 521.28 ms. Whole-worker CPU fell
28–30%. Both 1,000-row nonregression checks passed. The 19.21% result in
the first order missed the predeclared 20% improvement requirement at
10,000 rows. The candidate was not enabled. The next experiment separates
tail reading, decryption, decoding, and rendering cost without changing
integrity or access checks. The growing suffix is currently counted and
copied for each chunk, so that is the first read-path cost to isolate.
Mixed and hosted qualification remain open.
[Signed Audit-list timing](mvw-performance.md#format-only-the-audit-rows-needed-for-the-current-page).

Isolated `f63a562` tests counting newlines in each chunk and assembling the
same suffix once. Forty focused file and SQLite tests passed, including
read order and bounds, split UTF-8, incomplete rows, and legacy and framed
encrypted tails. Attribution, timing, full suites and rollout remain open.
The sample preview still serves the previous verified runtime. Audit,
Approvals and both probes passed with all four pending requests retained.

For SS-07, the next read-only Copilot isolation Audit lookup was drafted in
isolated `d82ea30`. It reuses the exact native record and its access and
signature checks. The result is limited to the historical action, agent,
recording time and native link. It adds no controls or current-state claim.
Three expected regressions failed on the unmodified source, and the draft
passed 46 focused SQLite tests in both postures. PostgreSQL, installed
browser and restart verification remain open. It is not part of the Audit
list candidate or the sample preview.

## Sixty-first local verification pass

For SS-12, the combined Audit candidate assembles the same bounded suffix
once and stops formatting after it has enough matches for the page. It
does not shorten the scan or change snapshot checks, encrypted reads,
incomplete-row warnings, duplicate detection, or exact-entry verification.
New file-level checks cover the same read order, byte bounds, split UTF-8,
and legacy and framed encrypted tails. They live in `tests/new`.
[Audit reader parity tests](../tests/new/test_audit_tail_chunk_assembly.py).

All 18 response comparisons and 512 signed HTTP requests passed against
the old runtime on the sealed PostgreSQL fixture. At 10,000 entries the
combined HTTP p95 fell from 777.90 to 180.82 ms and from 1,096.34 to
195.36 ms in the opposite order. Both predeclared large-day timing gates
and both 1,000-entry nonregression checks passed. These results do not
isolate the reader's contribution, measure mixed traffic, or qualify the
hosted 5.19-second result.
[Combined signed Audit timing](mvw-performance.md#assemble-the-same-bounded-audit-tail-once).

Signed Chromium compared the installed baseline and `3eaf72c`, whose app
bytes match the benchmark candidate. Both displayed the same 135 rows and
recorded times across three pages. The signed fixture included a five-chunk
day and rows split across chunk boundaries. Rare filters, exact isolation
and expiry links, explicit verification, denied roles, and foreign workspace
refusals matched. The signed bytes were unchanged after cold restart, with
no browser writes or outbound calls.

The first full pass found a test false positive, not displayed data. A
synthetic invoice's digits appeared by chance in an opaque Copilot review
digest. The test now reproduces that overlap deterministically, checks the
two expected digest fields separately, and still checks the rest of the
response for invoice text and the full response for the synthetic secret.
The old assertion failed as expected and all 20 focused Copilot rejection
tests passed in each posture with the correction. No application files
changed, so the signed browser and timing proofs still match the runtime.
The first default rerun stopped advancing late in the suite without a
reported assertion failure. Its interrupted result was retained. The
nearest PostgreSQL test on the stalled worker passed on its own. The
guarded default retry with a per-test timeout passed without another stall.
Both full PostgreSQL postures passed 5,792 tests with 63 skips each on
`65f7def`. Ruff and whitespace checks passed.

The sample preview now runs that application. The restart kept the
original SQLite rows, settings, eight audit history files, six agents,
and four pending requests. Both health probes, Audit, and its date filter
returned 200. An unknown exact Audit entry returned 404 without a detail.
Each of the four Home links still opened just its matching request, and
the full queue still showed all four. No sample record was inserted or
changed for the rollout.

For SS-07, the separate Copilot candidate `d82ea30` also passed its installed
signed browser checks on SQLite and encrypted PostgreSQL with enforced row
security. Two historic isolation links survived a cold restart and opened
the exact native entries. Each lookup sent one GET with no writes or whole-day
verification. The native check ran only when requested. The saved Audit bytes
did not change. A viewer was denied, and a signed auditor from a different
workspace could not open the entries. This candidate is not part of the
Audit speed release. Integration tests and rollout remain open.

## Sixty-second local verification pass

For SS-07, Copilot's **Audit entry** lookup now recognizes the same exact
signed ordinary isolation as native Audit. It shows **Agent isolated**, the
agent ID, the recording time, and the canonical native link. It does not
show the actor, reason, or current agent state, or offer an isolation
control. The lookup rechecks Audit permission and workspace, authenticates
the selected row, and does not write or trigger a day check. Limit and
run-expiry links still use the same lookup.
[Exact record and permission tests](../tests/new/test_audit_isolation_presentation.py) ·
[Audit walkthrough](home-and-audit-trail.md#audit-trail).

Signed Chromium tested the installed `21633e2` build on SQLite and on
encrypted PostgreSQL with row-level security enforced. After End isolation
and another isolation, the two historical links for the same agent stayed
distinct before and after a cold restart. Each Copilot lookup sent one
GET and no writes. A copied same-origin address with `?verify=1` did not
trigger verification. Only the explicit native checks did. The Audit bytes
stayed unchanged. A viewer received 403, an auditor in another workspace
received 404, and neither End isolation nor an unknown locator opened an
isolation record. The fixture sent no external requests.

The full PostgreSQL suites passed in both default and secure modes on
`21633e2` with 5,795 passed and 63 skipped in each. Ruff and the browser
controller syntax check passed. The restarted local preview served the
matching Copilot controller and passed both health probes. A missing
exact entry returned 404 from both paths. The original SQLite rows,
settings, and eight Audit history files were unchanged, and all four
sample approvals still opened their exact native records. Bulk and
emergency controls still need their release walkthroughs.

For SS-12, the next local mixed test will add Audit to the usual Home,
Outside agents, and Approvals requests. A declared stress mix of 200
signed pages includes 32 Audit visits to a fixed 10,000-row day, plus
10 live agent workflows and one Teams decision. Measure the slowest
non-Audit p95 in both orders and verify the saved decisions. This is a
test plan, not user traffic data or a hosted result. The fixed schedule
and acceptance checks are drafted. The runnable driver still needs the
native socket and saved-receipt checks adapted to this workload. Hosted
qualification still needs an authorized target and independently budgeted
resources.

## Sixty-third local verification pass

For SS-03 and SS-07, **P1 · Review a stop or resume from the header**.
The header and stopped banner previously took a different path from Agent
controls. Selecting Resume there sent the clear request without a review.
The header and banner now show the scope and what will happen before sending
anything. Cancel makes no write. After confirmation the app checks the
current state again. It sends no change if it cannot verify the state or
if it saw the state change during review. A lost mutation
response is not retried automatically. No role, MFA requirement, or stop
authority changed. [Header interaction tests](../tests/new/test_native_halt_pill.py).

Signed Chromium tested installed runtime `c3d2a71` on SQLite as a responder
and on encrypted PostgreSQL with enforced row-level security as an
administrator. The pill and banner showed the right scope. Three cancels
made no write and returned focus to their controls. A second signed
administrator changed the actual stop separately in each direction. The
old dialogs sent only a status read, then fresh reviews sent one stop and
one resume. Viewers and PostgreSQL responders could not change the stop.
An active synthetic run got a stop at heartbeat and new work was refused.
The separate stop and resume states, with their signed records, survived
cold restarts. New policy-allowed work started after resume. The installed
runtime and the release candidate `a0a0097` differ only in tests.

Both full PostgreSQL suites passed on `a0a0097` with 5,796 passed and 63
skipped in each. All 12 header interaction checks, Ruff, and browser script
syntax validation passed. The restarted preview serves the matching
controller and passed both probes and the read-only stop status check.
The sample's SQLite rows, settings, and eight Audit history files were
preserved. No stop or resume was sent to the sample preview.

**P1 · Distinguish the stop state from its audit receipt.** A responder
or administrator should be able to tell whether a requested change took
effect and whether its receipt was written, even when one of those results
is unavailable. A failed or lost response must not lead to a second write
without a new review. Verify SQLite and PostgreSQL, an unavailable authority, a
missing receipt and a strict audit refusal, including persisted state. The
[receipt verification pass](#sixty-fifth-local-verification-pass) carries
this work forward.
The header check only binds the review to the state the browser observes.
Confirming a specific stop occurrence requires a separate authority check.
Deployment-wide writes in Copilot remain open and must keep those same
review, scope, role and audit requirements.

**P1 · Review a platform across the whole Fleet.** Native group review
already computes exact targets in the current workspace, but its platform
picker came from the current roster page. An operator needs to select a
platform even when its agents are on a later page, keep that scope during
pagination, and see the same exact review and per-agent outcome. The
[following pass](#sixty-fourth-local-verification-pass) carries this work
forward. Copilot group controls remain open.

For SS-12, the next mixed-load driver now has a draft check for completed
client writes. It rejects reconnects, late or missing writes, and different
launch timing across the compared builds. Twelve fake-fixture cases passed.
Real socket ownership, saved receipts, and the mixed run itself remain
open. There is no new latency measurement from this pass.

## Sixty-fourth local verification pass

For SS-07, the **Group** picker in Agent controls shows the supported platforms
up front and retains the choice while the roster changes pages. It uses
public platform names and makes no new provider or roster request. **Review
group** still computes the exact eligible targets in the current workspace.
Changing the group or action requires a fresh review. An empty platform
does not widen the selection or write anything. Neither access rules nor
Copilot group actions changed.
[Platform choice and scope tests](../tests/new/test_fleet_platform_scope.py).

Signed Chromium exercised installed `b56911a` with a responder, a viewer,
and an auditor on SQLite. The first page held 100 native owners, with the
tested Foundry agent on the second page. Foundry stayed selected across
Next and Previous. An empty Workday group showed no match and left Apply
disabled. Switching from Foundry to Custom and back invalidated the old
review. Cancel produced no write or signed Pause record. A fresh review
and one confirmed Pause changed only the exact Foundry agent. After cold
restart, it was still paused, the same-name Custom agent was still active,
and the auditor verified the matching signed record. The viewer could not
review or apply, and the fixture did not contact any providers.

On encrypted PostgreSQL with row-level security enforced, a reviewed
selection also retained its exact ID and reason while paging in either
direction. A second workspace's same-name Foundry agent remained active.
Its own responder could review only that workspace's target and could not
open the original workspace's exact record. A viewer could not review or
apply. After restart, the authorized Pause remained in place and the
auditor verified the same signed record. No provider was contacted.

Both full PostgreSQL suites passed on `b56911a` with 5,798 passed and
63 skipped in each. Ruff and browser script syntax validation passed.
After restart, the local preview served the matching script and all ten
platform options. Both health probes passed. The sample's SQLite rows,
settings, and eight Audit history files were preserved. No group action
was sent to the sample preview.

The native emergency-stop receipt draft passed 15 offline cases separating
the verified current state from the receipt on a rejected, interrupted, or
partially applied request. The [following pass](#sixty-fifth-local-verification-pass)
carries its integration and release checks forward.

For SS-12, a second draft adapter checks that client connections are owned
by the intended local workers before the mixed run. Five fake-fixture
cases passed. Live connection capture, timing impact, and saved receipts
still need verification. No benchmark ran in this pass.

## Sixty-fifth local verification pass

For SS-07, **Last action** in Agent controls reports the state seen on a
fresh read separately from the receipt on the original stop or resume
response. It can show the stop as on, off, not confirmed everywhere, or
unavailable without attributing it to the request. Audit reports whether
the request was recorded in the installation-wide trail, was not recorded,
or could not be checked. This does not imply that a workspace copy is absent
or present. A refused, unreadable, or lost reply is not retried. A second-factor
refusal asks for a new sign-in before another review. The write endpoint,
existing confirmation, permissions, and MFA enforcement are unchanged.
[Outcome tests](../tests/new/test_native_halt_result.py).

In signed Chromium on installed `cc768d6` with SQLite, normal stop and
resume each returned a receipt and showed the verified state. A real
stop returned 204 without an installation-wide audit write. Agent controls
showed that the stop was on and that the record had not been written. A
strict audit refusal returned 503 after an actual resume. The UI showed
the stop was off and the receipt unconfirmed. There was no automatic
resend. Both states survived separate cold restarts. Cancel wrote nothing,
the viewer was denied, and a responder with stale second-factor proof was
asked to sign in again. An auditor verified the healthy signed records.
The fault was confined to the synthetic fixture's audit writer.

Installed `cc768d6` also passed signed Chromium on encrypted PostgreSQL
with row-level security enforced. A fail-soft resume showed the clear
state without an installation-wide receipt. A strict audit refusal after
an applied stop showed the active state with an unconfirmed receipt. A
local-only stop returned a signed record of a partial attempt, and the UI
reported that the stop was not confirmed everywhere. Those results did not
lead to a second write. The saved states matched after successive cold
restarts, and an auditor verified the recorded attempts. Lower roles and
a signed administrator without fresh second-factor proof were denied.
No provider was contacted.

Both full PostgreSQL suites passed on `cc768d6` with 5,799 passed and
63 skipped in each. All 16 focused result checks, Ruff, and script syntax
checks passed. The restarted preview served the matching Agent controls
script and retained the Fleet options. Both probes and the read-only stop
status passed. The sample's rows, settings, and eight Audit history files
were preserved. No stop or resume was sent to the sample preview.

Copilot emergency-stop controls remain open. A navigation-only link to the
native stop section is proposed. It should use confirmed halt authority
and native page visibility without relying on defaults when reads fail
or adding another read to ordinary dashboard loads. The native confirmed
action would remain the only write path.

For SS-12, a small local transport check proved that two warmed HTTP/1.1
connections kept the same verified sockets through complete fixed-length
and chunked responses. Explicit close freed each owned socket without
closing the other. Five fake cases also passed for the adapter that assigns
50 connections to each of four workers and rejects reconnects. This was
not a speed measurement. The real 200-connection fixture, observation
overhead, and saved-receipt checks remain open.

## Sixty-sixth local verification pass

For SS-12, the local mixed-load preflight brought up four native workers
on the frozen runtime under comparison (`65f7def`). It used a separate
restricted PostgreSQL fixture with enforced row-level security, genuine
signed operator and auditor sessions, and a sealed 10,000-row Audit day.
It verified ten enrolled agents and 26 current bound approvals. It also
checked role denials, the exact ordered Audit rows and links, and the
expected warning for a deliberately unreadable day. The unreadable day
initially blocked strict key issuance. It was moved into its own read
check in the disposable fixture. No app checks were relaxed.

The first full-size readiness attempt rejected a signed page read when
the HTTP client tried to open a replacement for a warmed connection. A
reconnected page does not prove that the original worker served it. This
was the preflight that releases signed pages in groups of 16, not a timed
run. A separate immediate release verified all 200 original connections
before sending the reads, with exactly 50 owned by each native worker.
The unchanged three-second HTTP read deadline expired after six Approvals
and six Outside agents responses passed full validation. The remaining
checks were canceled by the driver and do not count as 188 failed pages.
This did not qualify the 200-page workload or produce a p95 comparison.

With only the read deadline relaxed to 15 seconds, all 200 full signed
responses passed the exact content checks on their original client sockets.
That included 56 Home, 56 Outside agents, 56 Approvals, and 32 Audit pages,
with no reconnect detected. The final snapshot did not prove at least one
original TCP pair was still established after the whole cohort had finished.
This does not establish when it closed or invalidate its earlier body
check, but it does not pass the required end-of-run ownership gate. Keep
the original three-second result separate. Next check native ownership
at each response's completion and bound the cost of that observation
before a timed comparison. No live agent or Teams workload ran.

The draft receipt validator passed six fake cases for exact run IDs,
one successful finish and spend charge per synthetic run, and one bound
Teams decision. It does not yet read actual workflow or Teams evidence.
All disposable app processes, database resources, and private inputs were
removed, and the local preview stayed ready on the previous verified build.

## Sixty-seventh local verification pass

For SS-12, the completion-time check verified which original native worker
held each of the 200 accepted connections as its full HTTP/1.1 response
finished. The frozen `65f7def` app had 50 connections on each of four
workers. The driver checked the worker's accepted socket while reading the
same original client socket, and confirmed the four worker identities
before and after the run. No request reconnected. All 56 Home, 56 Outside
agents, 56 Approvals, and 32 Audit responses passed signed content checks.
The 10,000 retained signed Audit rows stayed unchanged.

The check itself used 69.74 ms of total driver-thread CPU and 73.52 ms of
elapsed time across 200 checks. Its per-check p95 elapsed time was 0.955 ms.
The initial and final process snapshots are excluded from that cost and
were measured separately. This is not the added time seen by a page, and
it does not show how the observer affects creation or scheduling of other
requests. A matched control is still needed before using it in a timed
comparison.

A second run kept a kernel handle for each original worker instead of
rereading its process details for every check. The same 200-response
ownership and content checks passed without reconnects, and all four
handles were verified closed afterward. Compared with the first run,
the check used 41.87 rather than 69.74 ms of driver-thread CPU and 44.41
rather than 73.52 ms of elapsed time across 200 responses. Per-check p95
elapsed time was 0.475 rather than 0.955 ms. This is an observed roughly
40% CPU reduction in the verifier across two diagnostic runs, not an app
speedup or an isolated estimate of its impact on request scheduling. The
next matched control should measure first-header placement and completion
timing with and without the worker check on fresh equivalent cohorts.

The earlier three-second timeout and final-idle rejection remain as
separate results. This check used the 15-second read deadline solely to
complete the untimed signed page proof. It did not run agent workflows,
Teams, the mixed p95 comparison, or the hosted Round 4 gates.

Ten fake checks passed for the separate mixed-workload receipt gate and
its new adapter. The adapter keeps the observed HTTP replies separate
from authoritative PostgreSQL and verified Audit records. The real driver
still needs to supply both those sources for the same live runs and local
Teams decision before the mixed comparison can report a result.

For ordinary Approvals, the strongest measured code-level lead is still
card preparation. The earlier 26-card trace attributed 5.97 ms of
exclusive worker CPU to it, but its finer probes added too much overhead
to identify the inner bottleneck. Next compare whole-call CPU on the same
authorized prepared cards before attempting a change. Keep rendered
content, bindings, and failure behavior identical. The release and local
preview were unchanged, and both disposable fixtures were removed.

## Sixty-eighth local verification pass

For SS-12, the observer control ran minimal, full, full, then minimal
against the same frozen `65f7def` runtime and shared disposable signed
store. Each arm used a fresh app start, fresh signed sessions that did
not refresh during the run, and 200 new pinned connections. Minimal mode
proved original client sockets, full responses, and signed content. Full
mode also proved original worker ownership at response completion. All
800 reads passed their mode's checks. The last header write in each arm
was within 109 ms of release. In both opposed pairs, the per-route
median and p95 submission shifts were within 18 ms. These are client
write times, not app arrival times.

Across the four routes, full mode's response-completion p95 was
0.67–0.78 seconds lower in the first pair and 0.92–1.35 seconds higher
in the second. That reversal does not establish a timing-neutral
observer. Driver CPU was 31 ms and 2.31 seconds higher in the full arms.
The measured callbacks accounted for differences of 30 and 179 ms,
respectively, so most of the larger difference was outside the measured
worker check. The timing result cannot establish page speed or the hosted
gates. Keep the full proof for correctness and qualify a timing path
separately before reporting the mixed comparison.

A separate, service-free Approval projection test compared 16 alternating
pairs per shape. Request-local reuse of repeated validated labels saved
0.20–0.23 ms of paired CPU on the two 26-card fixtures, and used 0.011 ms
more CPU for one card. Exact output and binding behavior matched, including
malformed, legacy, expired, unsafe, and distinct Factory cards. This
excludes database, authorization, and request work. No caching change
shipped on the strength of this small projection result.

The draft mixed-workload wire and receipt adapters passed 16 fake checks.
Next verify ten real synthetic workflows and one local signed Teams
decision before timing them. Reuse the native SQL and signed Audit proof,
and keep signing keys, bearer credentials, and card bindings private.
No provider was contacted, and no live agent run or Teams decision was
part of the timed workload. The disposable app and database were removed,
and the sample preview stayed ready.

## Sixty-ninth local verification pass

For SS-12, the untimed workflow check passed on frozen `65f7def` with a
separate restricted PostgreSQL database and forced row-level security.
Ten synthetic agents each started a live run, screened an allowed action,
read the exact bound pending approval, sent a heartbeat, and finished
successfully. No capacity retry was needed. Each had exactly one confirmed
start, finish, successful episode, signed admission, signed finish, and
$0.125 spend acknowledgment. The synthetic charges totaled $1.25.

The real Teams verifier and decision handler accepted the independently
signed local request from the scoped fixture approver. That rejection
produced one terminal vote, one delivered receipt, and one primary signed
Audit row. The other 25 approval records stayed unchanged.

After the original app stopped, a fresh restricted PostgreSQL connection
matched the exact durable records, spend and delivery receipts, and signed
Audit bytes. A clean native app restart separately confirmed the original
Teams rejection and exact remaining 25-card queue through signed read-only
checks. No action was replayed and no provider was contacted. The disposable
app and database were removed, and the sample preview remained ready.

This verifies the workflow and receipt side of the planned local mixed
comparison. It did not run the 200 signed page requests concurrently or
measure latency. The fixed arrival schedule and frozen comparison with
all three workloads, followed by the hosted Round 4 gates, remain open.

## Seventieth local verification pass

For SS-12, one disposable concurrent diagnostic offered all 211 requests
from the same barrier on frozen `65f7def`. It reserved 200 original page
sockets, 50 per native worker, and used a separate pool for the ten agent
starts and one signed local Teams decision. It verified 199 actual first
HTTP writes. None met the 200 ms submission window. The latest verified
writes by branch fell between 254 and 262 ms. These are driver-side
submission times, not app arrival or completion times.

Of the 200 pages, 188 completed the signed content and original worker
checks. The other 12 had no confirmed first-write witness and the driver
did not capture a precise reason. That does not establish a reconnect or
an app response failure. Home and Approvals showed only the coherent
26-card or 25-card state as the Teams rejection committed. This run did
not qualify for the mixed p95 comparison and was not repeated. A clean
cleanup exit did not change the recorded `not-qualified` result. Next
separate release-to-offer delay from first-write delay and record fixed,
sanitized failure categories without loosening the submission window.
A separate harness patch stages those checks and makes a qualification
failure return a nonzero status even when cleanup is successful. Eight
fake checks passed. It has not run against the app and does not identify
the cause of the 12 original missing writes.

Under that same overlap, all ten agent workflows and the local Teams
rejection completed. After all requests drained, the database and signed
Audit showed one start, finish, episode, and $0.125 synthetic charge per
agent, and one terminal Teams vote with one delivered receipt and primary
signed record. The other 25 approvals were unchanged. A fresh restricted
database reader matched the durable records after shutdown. The restarted
app returned the same Teams decision and approval queue without replay.
All disposable resources were removed, and the preview stayed ready.

For SS-06, a separate draft (`ff1a004`) makes Copilot's **Open approval** link go
directly to the existing native one-card review instead of loading the
whole queue. The API link and post-decision full-queue navigation stay
unchanged. The new link assertion failed on the previous controller and
passed on the draft. Focused default and secure suites each passed 16
tests with six skips. Signed browser, PostgreSQL, and full release
verification remain open. Nothing was promoted to the sample preview.

## Seventy-first local verification pass

For SS-06, Copilot's **Open approval** link now uses the same one-card
review as Home. It opens only the verified request and does not load the
whole queue. The lookup API still returns its existing link format, and a
completed decision in the panel still links back to the full queue. Native
review checks the original approval permission, visibility, and current
record again. Finding or opening a request does not change it.
[Navigation regression test](../tests/new/test_workspace_copilot_exact_approval_link.py).

On an installed `e0d1ac6` build with SQLite, signed desktop and mobile
Chromium opened two same-title requests by their distinct IDs. Each opened
one card without a queue or waiting-count request. Browser Back, the explicit
queue link and legacy fragment bookmarks worked. Native and in-panel Cancel
sent no approval writes. A viewer was denied and an expired card could not be
approved. A signed operator's separate rejection made the saved link return
404 without falling back to the queue. A fresh process preserved the signed
decision, 25 pending requests and the other same-title record.

On the same installed revision with encrypted PostgreSQL and forced RLS,
a signed approver opened three one-card reviews across two same-label bound
records. No queue request or broad pending-store read occurred until the
approver selected **See all waiting approvals**. Both Cancel paths sent no
writes. A viewer could not use the copied link or lookup API. Both exact
bindings and zero votes survived a fresh app process.

The complete default and secure PostgreSQL suites on `e0d1ac6` each passed
5,800 tests with 63 skips. Ruff and the offline controller checks passed.
The local sample preview restarted with both health probes returning 200.
It kept all six sample agents, four pending approvals, original SQLite rows,
settings and eight audit history files. A read-only smoke test matched the
served controller to the checkout and checked the legacy API link and new
one-card route for all four sample requests. This pass did not measure
latency under load or change a hosted deployment.

For SS-06, **P2 · Keep exact approval URLs out of error-page referrers**.
Authorized native reviews already suppress referrers. The signed viewer's
denied review sent the copied URL only to same-origin subrequests and showed
no approval content. Keep the denied exact review private and no-store, and
suppress its referrer without changing full-queue or decision behavior. Verify
signed allowed, denied and stale reviews in a browser before closing this item.
[Closed in the seventy-second pass](#seventy-second-local-verification-pass).

For SS-12, a separate local harness draft prepares all 200 page requests
before the fresh timing anchors and the shared release barrier. It sends
each request once on its original parked client. The load schedule, first-write
gate, timeouts, worker and reconnect checks, and receipt checks are unchanged.
Twelve fake tests passed, including request parity on the pinned HTTPX
version. The draft has not run against the app. It neither measures a speed
gain nor explains the missing writes in the preceding diagnostic. Keep the
connection-age checks when qualifying a live run.

## Seventy-second local verification pass

For SS-06, exact native approval reviews use the same `private, no-store`
and `no-referrer` policy whether the app displays a card, refuses access,
redirects to sign in, or reports that the request is unavailable. The default
for the full queue, other routes and write requests is unchanged. This does
not change permissions, vote validation, or the existing sign-in destination.
[Exact review response tests](../tests/new/test_native_exact_approval_review.py).

On an installed `19f6bed` build with encrypted PostgreSQL and forced RLS,
signed Chromium opened exact allowed, denied and unavailable reviews. Their
live subrequests sent no exact review URL as a referrer. The full queue kept
its usual policy, and the exact views made no bulk queue read. Both Cancel
paths sent no writes. An authorized native approval submitted once with the
normal same-origin check and produced one signed audit entry. A fresh app
process read back that decision and the unchanged pending neighbor.

Signed desktop and mobile Chromium on installed SQLite verified the same
privacy headers for all three outcomes. None of the 231 observed loopback
requests carried an exact review URL as a referrer. The viewer saw no card,
and Cancel wrote nothing. A signed operator's native rejection used the
usual same-origin POST. Restart preserved that one audited decision and the
other same-title request remained pending. The full queue and Back navigation
still worked.

On `19f6bed`, the full default and secure PostgreSQL suites each passed 5,808
tests with 63 skips. Ruff was clean. The local sample preview restarted with
both health probes returning 200 and kept six agents, four approvals, the
original SQLite records, settings and eight audit history files. The live
read-only smoke verified the policy for all four exact cards, an unavailable
card and the trailing-slash redirect. The full queue kept its regular policy.

For SS-12, two frozen local diagnostic bundles are ready for an isolated
run. One adds named first-write failures and timing stages without changing
the send path. The other also prebuilds the 200 page requests. Both preserve
the workload, first-write gate, receipt checks and original evidence. Only
the socket-free staging and fake checks have run. Start with the unchanged
send path to diagnose a missing or late first write before making a timing
comparison.

## Seventy-third local verification pass

For SS-12, the instrumented control on frozen `65f7def` witnessed all 211
original header writes. All 200 signed pages matched their original sockets
and expected content. All ten five-step live workflows and the local signed
Teams decision completed. There were no first-write failure categories in
this run. That does not establish what happened to the missing writes in the
earlier run.

None of the 211 writes met the 200 ms placement gate. Page tasks began to
be offered about 0.08 ms after release, but the first observed header write
did not complete until about 251 ms. The last task was offered at about
218 ms. The write completions clustered from about 251 to 269 ms. These
are client-side HTTP write boundaries, not server arrival or browser
response times. The control outcome remains `not-qualified` and was not
retried.

The separate prebuilt variant moved construction of 200 page requests
before release, keeping the same workload and gate. Its initial launcher
stopped at the fixed-port bind check before the fixture or workload began.
After both ports were bindable again, a fresh source-identical bundle ran
once. Neither measured arm was retried.

| Local harness | Original writes | Within 200 ms | First to last write after release | Verified pages |
| --- | ---: | ---: | ---: | ---: |
| Original request construction | 211 / 211 | 0 / 211 | 251–269 ms | 200 / 200 |
| Prebuilt page requests | 211 / 211 | 75 / 211 | 195–212 ms | 200 / 200 |

In the prebuilt arm, all tasks were offered within 166 ms, before the
first write completed. All 75 in-window writes were pages. The live and
Teams first writes remained outside the gate. Both arms saw no first-write
failures or reconnect attempts. Each is a single observation on a fresh
fixture, and both remain `not-qualified`. These counts do not establish a
causal speed gain, browser p95 or a Round 4 pass. The next diagnostic needs
to time header start separately from write completion, so driver work before
the transport call can be distinguished from the write interval. A
source-only probe for that split is staged. It samples the existing monotonic
clock once at the first-header start and reports matched phases without
changing the gate. Fifteen fake tests passed. No live diagnostic has used
the new probe yet.

In each arm, restricted PostgreSQL and signed Audit checks found one start,
finish, episode, and $0.125 synthetic charge per live workflow. One delivered
Teams rejection and its signed audit record persisted. The other 25 approvals
did not change. Fresh reads after app shutdown and a clean restart matched the
expected records. Cleanup closed both test ports and removed the databases
and private fixture material. No app code changed. The sample preview stayed
running with both health checks passing.

## Seventy-fourth local verification pass

For SS-12, the header-start probe ran once on a fresh frozen `65f7def`
fixture with prebuilt page requests. It added one clock sample to the
existing HTTP/1.1 header-start trace and kept the same 211 originals and
200 ms gate. The fake tests passed, and the live run paired all 211 starts
with their actual completions. All original tasks were offered by about
170 ms. The first header start was about 177 ms after release, and the
actual write completions were about 202–220 ms. None met the gate.

| Client interval | Signed page routes, median range | Ten live starts, median | Local Teams decision |
| --- | ---: | ---: | ---: |
| Task offer to HTTP/1.1 header start | 100–110 ms | 137 ms | 130 ms |
| Header start to completion | about 19 ms | under 1 ms | under 1 ms |

The larger observed interval was before header writing started. The
write-completion callback can also include client scheduling after the
transport accepts the bytes. These are matched client trace intervals,
not network delivery, server arrival, response, or paint. Different
fresh runs showed different gate counts, so this does not identify an
observer effect or a product speed gain. Keep the gate unchanged. Next,
use the existing connection start and completion events to distinguish
waiting on the client from establishing the initial workflow connections.
That scratch probe passed 19 fake checks. It observes only the 11 original
workflow requests and does not classify warmed pages, actual packet transit,
or server work. No live fixture has used it yet.

All 200 signed pages matched the expected content and original socket
and worker. The ten live workflows, one local Teams rejection, original
receipts and signed Audit reconciled on a fresh restricted PostgreSQL
connection after app shutdown. Restart preserved the exact queue and
decision without retries or replay. No app code changed. The disposable
fixture and ports were cleared and the sample preview stayed ready.

For SS-09, a separate backend draft (`36d60e3`) returns only the ID, safe
label and native link for the current verified owner. Its ten initial
lookup tests failed before the route existed. The final focused SQLite
suite passed 67 tests in each posture, including same-name records,
workspace separation, unreadable records and denials before roster reads.
The draft is not in the preview. The Copilot option, a fresh native read
when opening from My agents, query redaction in access logs, and signed
browser, PostgreSQL and full release checks are still open.

## Seventy-fifth local verification pass

For SS-09, Copilot offers **Agent I own** to a verified person who can open
**My agents** while Outside agents is enabled. The panel does not look up
an owner record when the page opens. A person uses the ID now displayed on
each native card. The exact lookup checks the current workspace, visibility
and ownership before returning a label and local link. It builds no owner
summary, offers no action controls, and redacts pasted query text from
access logs.

**Open in My agents** opens the native card. When already on the page,
an ordinary click reloads the native document to recheck ownership. A
restored Copilot panel clears its old owned result without sending a request.
If access changed after lookup, the freshly read page does not show the
former owner's card. [Owner guide](agent-owners.md#what-an-owner-sees) ·
[Exact lookup and shell tests](../tests/new/test_workspace_copilot_owned_agents.py) ·
[Controller tests](../tests/new/test_workspace_copilot_owned_agent_controller.py).

The first browser build (`14f6695`) rechecked ownership and set the right
fragment but could restore the old scroll position. It was not promoted.
The final build focuses and centers only the matching heading rendered in
the fresh native document. The page does not focus a missing card and it
makes no extra request. An inline script with the page's security nonce
handles the exact fragment. [Anchor tests](../tests/new/test_my_agents_anchor_controller.py).

On the installed `5f26793` build, signed desktop and mobile Chromium with
SQLite verified the native owner cards and exact Copilot links for three
records with the same name. At 1440 by 560, the same-page link made one
fresh document request and focused the selected heading below the top bar.
No owner records were read when opening the shell, and the Copilot panel
made no changes. Unknown and nonowned IDs gave the same refusal. Hidden
and unverified identities were refused before any roster read.

Signed Chromium on encrypted PostgreSQL with forced row-level security
also verified the below-fold native focus, the hidden-role refusal, and
the exact card as the new owner. On both backends a separate administrator
made one reviewed ownership change. The old owner's held link could not
reopen the reassigned card. A clean app restart preserved the new owner
and both neighboring records. The two disposable fixtures were stopped
and removed.

Both full PostgreSQL suites on `5f26793` passed 5,827 tests with 63 skips in
each posture. Ruff and the controller checks passed. The local preview
restarted with both health probes returning 200 and retained six agents,
four pending approvals, settings, original SQLite records and eight audit
history files. The smoke test matched the served controller to the checkout
and verified that the unsigned preview does not assume ownership. Try the
owner path in a signed installation with a verified owner account.

For SS-12, the next local workflow connection probe has a frozen launch
bundle. All 38 offline checks passed on the exact reviewed source. It
keeps the existing workload, cleanup and 200 ms gate. No workload ran
from this bundle.

For SS-05 and SS-10, a separate draft covers independent same-ID refusal,
an owned version update that preserves keys and usage, and missing or replaced
ownership. Refusal fixtures are guarded against writes. The source checks
passed, but the draft tests have not run and no Factory implementation changed.

## Seventy-sixth local verification pass

For SS-12, the workflow TCP trace ran once against frozen `65f7def` with
the existing 211-request workload and 200 ms first-write gate. All 211
original headers were observed. The 144 in-window writes were all signed
page requests. All eleven workflow writes were late. The last original
write completed about 208 ms after release. The run remains `not-qualified`.

| Client interval | Ten live starts, median | Local Teams decision |
| --- | ---: | ---: |
| Task offer to connection start callback | 86.9 ms | 86.0 ms |
| Connection start to completion callback | 43.7 ms | 43.6 ms |
| Connection completion to HTTP/1.1 header start | 1.5 ms | 1.5 ms |

All eleven traces matched without missing or invalid edges. The longer
observed wait was before the connection call. The connection interval
includes client coroutine scheduling and transport setup, so it is not
TCP packet time. None of these intervals measures server processing or
browser response. Keep the mixed gate open. The next comparable run needs
driver resources separate from the documented app and database budgets.
Do not infer a product speed change from this or the earlier local runs.

All 200 signed pages matched the original sockets, workers, and expected
content. All ten live workflows and the local Teams rejection completed.
Restricted PostgreSQL and signed Audit verified the original receipts,
one synthetic charge per workflow, and unchanged waiting requests. A
fresh store read and a clean app restart confirmed the expected records.
Both test ports and the disposable fixture were cleared. The sample
preview stayed ready and unchanged.

For SS-12, filtered Audit pages are an independently measurable product
path. The existing code formats nonmatching records before checking
Group or Agent. The prior retained 10,000-row rare-agent case had only
three matches and was covered for correctness, not timed. Draft `468c7a7`
skips obvious nonmatches after the same bounded read and duplicate checks.
Person matching, private expiry display, exports and exact signed
verification stay on their existing paths. The sparse cross-day fixture
now formats three rows instead of thirteen and returns the same results.
Both focused SQLite suites passed 138 tests and Ruff was clean. This
draft has not been promoted. The matched plan measures full-response HTTP
p95 and worker CPU on 1,000- and 10,000-row rare filters with ordinary-page
nonregression controls. No response timings have been recorded on the draft.
This product comparison is separate from Round 4 qualification.

## Seventy-seventh local verification pass

For SS-12, the matched Audit comparison uses the current runtime
`e28af37` and isolated candidate `5121b5f`. The only runtime change is to
reject obvious Group and ordinary Agent nonmatches before formatting the
Audit index. The bounded read, unreadable warnings and duplicate checks
still run first. The selected rows, Person matching, private expiry
display, exact signature checks and exports use their existing paths.
Expanded focused tests passed 178 with 11 skips in each SQLite posture,
and Ruff was clean. This slice changes no Copilot action or data access.

Signed desktop and mobile Chromium on installed SQLite checked 112 signed
records across two retained days. The Group and Agent results kept their
50/35 page order, and a Person filter narrowed the rare matches correctly.
Private expiry fields stayed masked, and native and Copilot navigation
opened the same verifiable exact entry. A signed viewer was refused.
The read-only workflow produced no writes, and the rows and original
signed file hashes matched after restart.

Installed signed Chromium with encrypted PostgreSQL and forced row-level
security matched 135 signed records in the expected 50/50/35 page order
before and after a clean restart. Filtered native and Copilot links still
verified ordinary isolation and expiry entries, with no private expiry
fields shown. The signed viewer was refused, the browser sent no writes,
and the retained ledger bytes were unchanged. Both signed browser
fixtures were stopped and removed before timing.

All 24 matched response controls and 1,024 timed signed pages completed
on the same retained encrypted days. The 10,000-row rare filter used
34–44% less mean worker CPU. Its full-response p95 fell from 291.79 to
194.49 ms and from 280.58 to 255.86 ms. Only the first order met the
predeclared improvement gate. Both 10,000-row date-only controls and the
first 1,000-row rare control missed nonregression. There was no cgroup
throttling in the timed blocks, but the comparison does not explain the
control misses. The run was a measured miss with clean fixture teardown.
It was not retried, and the candidate was not promoted. The sample preview
stayed ready. In a separate 10,000-row signed in-process fixture on the
candidate, the bounded tail read accounted for about 64 ms of median CPU
for either filter, while formatting used at most about 1.4 ms. This is
not an HTTP result. It directs the next investigation to read and validation
costs without changing fail-closed checks. [Paired timing and CPU evidence](mvw-performance.md#skip-formatting-obvious-nonmatches-in-filtered-audit-lists).

## Seventy-eighth local verification pass

For SS-12, an isolated parser comparison kept the same 10,000 signed rows,
selected records, exact links and synthetic error reports. A standard-library
object parsing variant saved paired median CPU of 5.6 and 14.4 ms in
opposite orders. Its faster path still checks the end of the JSON line and
preserves duplicate-field checking for exact-link candidates. Reusing the
ordinary decoder alone missed the diagnostic threshold in one order. These
are CPU measurements on one local fixture, not response-time or release
qualification. [Parser comparison](mvw-performance.md#reduce-parser-overhead-without-reading-fewer-audit-rows).

The measured tail object path is in a separate draft (`e986fc1`). It
passed 151 focused tests in each SQLite posture. No matched HTTP
measurements or release checks have run for that draft.

For exact Audit entry reads, `9e1dc43` reuses one strict JSON decoder as
it checks the existing bounded set of rows. On the same 10,000-row signed
day with synthetic data, process CPU medians fell from 94.4 to 76.4 ms
and from 93.9 to 78.9 ms in two orders. Explicit signature verification,
missing and duplicate-field outcomes matched. This did not measure HTTP.
[Exact-reader CPU check](mvw-performance.md#reuse-the-strict-decoder-for-exact-audit-entry-reads).

An isolated link-count draft (`6682aca`) avoids building a collision table
for days with no selected signed link. When a link is selected, it counts
that hash against every parsed row in the same day, even outside the filter
and lookahead. A same-day collision suppresses the link. The other days
remain separate. The draft passed 112 focused tests in each SQLite posture.
No timings have been recorded for it.

A separate regression-only draft (`6b7c144`) pins the existing UTF-8 and
line-size rules across plaintext, legacy sealed and framed Audit tails.
An invalid selected row publishes no partial rows. Older discarded rows
do not poison the selected window. Both focused postures passed 50 tests.
Those guards do not change product code. The exact-decoder verification
build (`660fa70`) includes them without including either of the list drafts.

Installed `660fa70` passed signed desktop and mobile Chromium checks on
SQLite. The native Audit link opened the same signed entry as Copilot, and
explicit Verify succeeded both before and after restart. Unavailable
entries stayed unavailable and a signed viewer was refused. The read-only
paths made no changes to the 112 signed records or retained file bytes.

Signed Chromium on encrypted PostgreSQL with forced row-level security
also opened and explicitly verified exact isolation and expiry entries.
Copilot linked to the same native entries without implicitly verifying
them. Viewer access was refused. A separate unreadable test day was refused
by native lookup, Verify and Copilot. A clean restart preserved all 135
signed rows and the original files. Both disposable fixtures were cleaned
up. The exact-opening HTTP comparison is planned separately and has not run.

The exact release candidate (`660fa70`) passed Ruff and both full
PostgreSQL suites with 5,845 tests passed and 63 skipped per posture. The
local preview now runs that code. It retained the original SQLite rows,
settings, six agents, four pending approvals and eight Audit history
files. Liveness, readiness, Audit and an empty Audit filter all returned
HTTP 200 after the refresh. These checks did not measure page latency.

## Seventy-ninth local verification pass

For SS-12, one matched four-arm test of the locally released exact Audit reader
(`660fa70` against `eccdaef`) completed all 256 signed native HTTP opens
on a 10,000-row sealed day. Paired local p95 fell from 152.73 to 112.34
ms and from 140.56 to 118.79 ms. Both met the predeclared local gate,
and worker CPU fell in both. Untimed explicit Verify, authorization and
error results matched. The first setup stopped before timing because its
viewer-denial check expected the wrong cache header. The fresh setup
matched its `no-store` policy and generic body in both builds.
Session records and sealed bytes stayed unchanged. The disposable
services and test data were cleared. The preview did not restart.
[Matched HTTP comparison](mvw-performance.md#full-http-response-for-opening-an-exact-audit-entry).

For SS-12, the Audit tail object decoder rebased without code changes on
the exact-decoder release (`2ca1d5f` against `efee7b1`). The separate
native timing plan keeps rare Agent and date-only controls at 1,000 and
10,000 rows. It distinguishes a consistent CPU saving from a consistent
HTTP latency gain. Archive hashes and syntax checks passed. That draft
was not run or added to the preview. Review of the separate link-count
draft found that it still suppresses same-day collisions in hidden rows,
but it leaves the larger read and decode cost intact. It remains parked.

For SS-05 and SS-12, an isolated heartbeat draft (`2704f68`) moves the same
rate and heartbeat work into a single explicit worker call. The response
keeps its schema and is validated without a second worker dispatch. It is
not in the preview. The baseline test saw the extra dispatch on both an
allowed and a stopped heartbeat. The draft passed Ruff and two focused
runs in each SQLite posture: 97 gateway and lifecycle tests plus 27
current-authority tests. Nineteen PostgreSQL cases were skipped per
posture. PostgreSQL scope, browser and matched HTTP verification remain
open. The existing mixed live-run mode is separate from the stock serial
and steady speed gates.

For SS-12, the mixed driver follow-up plan keeps 200 signed page requests,
ten live starts and one Teams decision. It stages each first request
before a common release without connecting the eleven workflow requests
early. Every original header write must still complete within the same
200 ms band, and receipt, restart, body and connection-ownership checks
still apply. No code or timing ran from this plan. The local parent quota
is four effective CPUs even though five core IDs are available for
pinning. A scaled local driver check is useful but cannot qualify a
four-CPU app and two-vCPU PostgreSQL with an independent load driver.

For SS-05 and SS-10, `2d37b28` stages five native Factory settlement tests
without runtime changes. The tests cover independent same-ID refusal,
an owned version update, missing or replaced enrollment, and a failed
initial trust save followed by retry of the same approval. The draft
tests have not run. Recovery after a committed stage, old-reader
concealment, exact approval-binding proof, small-pool PostgreSQL and
signed browser restart checks remain open.

## Eightieth local verification pass

For SS-05 and SS-12, the isolated heartbeat build (`2704f68`) passed 20
selected PostgreSQL tests per posture without skips or failures. Nineteen
existing cases exercised current authority, signed idle expiry, durable
start and restricted workspace reads. The separate PostgreSQL HTTP test
confirmed the existing JSON and schema, credential refusal and the stop
response without scheduling response validation on another worker. The
restricted-login workspace checks demonstrated forced row-level security
separately from the HTTP check. Both disposable fixtures were removed.

On an offline-installed SQLite wheel of the same build, an authenticated
agent started, refreshed and finished the exact run. Signed Chromium
confirmed the native record's live timestamp, final outcome and charge.
A different agent could not refresh the run. Browser sessions alone
could not call the agent heartbeat, and a signed viewer could not open
Audit. Restart preserved one start admission, one finish record, one
episode and one charge. An exact finish retry did not charge again.
The browser did not issue any writes. Heartbeat is a direct agent
protocol operation, not a Copilot action. The sample preview was untouched.

The separate heartbeat timing comparison completed 2,560 original mixed
requests and 256 serial heartbeats. A separate observer wave confirmed
removal of the extra response-validation dispatch. Mixed heartbeat p95
fell from 971 to 770 ms and from 1,018 to 843 ms. The reverse pair missed
both the predeclared placement match and serial-tail guard (23 to 70 ms
p95). Those failures keep the draft out of the preview. The complete
comparison was not retried. Both test ports and the disposable database
were cleared. The current Round 4 load targets remain open.
[Heartbeat comparison](mvw-performance.md#remove-a-worker-hop-from-the-heartbeat-reply).

For SS-05 and SS-10, the Factory settlement design uses a new private
checkpoint for the exact approved version and enrollment generation.
The trust stage must stay hidden from both current and rollback readers
and cannot be completed through ordinary enrollment recovery. A release
approved before an Audit delivery delay still needs its exact recorded
grant, not a fresh expiry decision at recovery. The current PostgreSQL
lock may hold a connection while trying to borrow another. Prove the
new short stages on a small pool before enabling them. Do not mark
rollback safe until a pending release stays hidden and unconnected, and
the older release worker cannot replay it. This is design only.

For SS-12, the mixed driver plan now has a pure release coordinator draft
and seven socket-free test cases. It keeps the original 211 requests
and the 200 ms first-write gate. It is designed to refuse early or
partial readiness and never replace an original attempt. All seven fake
tests and the syntax checks passed. The real HTTP adapter is unchanged.

## Eighty-first local verification pass

For SS-12, Audit list parser draft `2ca1d5f` passed Ruff on the changed
files and 193 focused tests in each SQLite posture, without skips or
failures. Its 34 new cases per posture checked the original JSON
whitespace and object rules, exact-candidate duplicate-field refusal,
coverage reporting, UTF-8 and bounds. The tests checked plaintext and
sealed data and left the original file bytes unchanged. The exact
entry reader and signature verification are unchanged. The integrated draft
(`14754d1`) matches the tested source outside the performance notes
and backlog. It is not in the sample preview.

The offline-installed SQLite wheel of `2ca1d5f` passed signed Chromium
checks for date, rare Agent and Person filters, wrong-date empty results,
and native exact isolation and expiry links. The Copilot expiry lookup
opened the same native entry. Only explicit Verify checked the full day.
A viewer could not open either path. Restart preserved two sealed days
and all 135 signed rows byte-for-byte. The browser made no writes or
outbound requests. The disposable app and data were removed.

The matched native comparison completed 1,024 full responses and
24 untimed parity controls. It kept the expected ordered rows and
signed links, unchanged sessions and unchanged sealed days. The
10,000-row date-only p95 went from 139.49 to 145.99 ms and from
221.63 to 233.46 ms. CPU went down in the first large rare-filter
pair but up in reverse. The predeclared CPU, p95 nonregression and
primary date-only improvement requirements did not pass. The run was
not repeated. The local preview is unchanged. SS-12 remains open.
[Audit index comparison](mvw-performance.md#audit-index-decoder-in-native-http).

For SS-12, the next common-page candidate is the full PostgreSQL
Approvals queue. It opens one database lease for pending cards and
another for approved votes. Test whether a single snapshot can collect
votes for governance cards after the same queue authorization, with
the existing filtered follow-up read for visible private cards.
Retain the workspace and owner checks, exact review, write-time
validation and SQLite behavior. Compare sparse and 26-card queues
and a bounded signed burst before claiming faster responses. This
is a proposed experiment, not a product change.

For SS-12, the mixed driver now has a dry proof using the archived
Workload and HTTPX mock transport. Four new and seven existing
socket-free tests passed. The prepared Start and Teams requests kept
the original method, headers, body and timeout, while retries and
following actions still used the real Workload reply data. No new
connection or transport send happened before the dry release. The
real adapter, native socket custody and 211-request comparison are
still open. This did not measure any page or workflow latency.

For SS-05 and SS-10, the Factory compatibility design now lists the
read paths that must hide a staged enrollment, including the batched
Home summary, Drift and switching membership. Filtering the raw store
loader would also affect existing writes and could discard a staged
record when saving. The proposed guard keeps raw writes and seat
reservations unchanged and excludes pending Factory records only from
the relevant projections and generic recovery. The guard and its rollback
bridge have not been implemented or verified.

## Eighty-second local verification pass

For SS-12 and SS-06, the isolated native full Approvals draft (`d4de60c`)
reads pending rows and approved votes for governance cards in the same
PostgreSQL snapshot. The current queue role and key scope are checked
before the combined read. The normal card filter still runs, and only
visible private cards can trigger the original separate vote read.
Exact review, the API and SQLite use the original path. The draft does
not change how anyone makes or verifies a decision.

The tests first reproduced the missing combined-read contract on
`a76180b`. On the draft, Ruff passed and both focused postures with
PostgreSQL available passed 77 tests, with one PostgreSQL-only check
skipped on SQLite in each run. Coverage includes encrypted, restricted
PostgreSQL with forced row-level security, the existing legacy scope,
visible private cards, approved vote order, and recovery from a failed
combined read. If the vote tally cannot be read the page does not
invent a zero. If pending rows remain unavailable the page refuses.
The disposable test databases were removed. The preview is unchanged.

The offline-installed PostgreSQL wheel of `d4de60c` passed the signed
Chromium walkthrough under encrypted forced row-level security. Two
same-label governance cards stayed distinct. A private publishing goal
was visible to its owner and hidden from the requester alone. The
recorded-vote hint disabled Approve only for the earlier voter.
Copilot opened the correct native review. A viewer and a wrong-origin
write were refused, and Cancel wrote nothing. One authorized native vote
completed the quorum. Restart preserved the approved result, one new
delivered receipt and its signed audit entry. The other pending records
stayed unchanged. The browser made no outbound requests.

An untimed, separately instrumented read of the same signed 26-card
governance queue confirmed two approval-specific PostgreSQL pool
checkouts before and one in the draft. That counts the queue reads
only, not all database work for the page. Mixed private queues can
still need a separate checkout for the visible private cards.

The native timing run completed all 512 matched responses with the same
signed card bodies and unchanged persisted state. At 26 cards, p95
rose from 44.79 to 51.44 ms and from 37.26 to 85.91 ms. Mean worker
CPU also rose in both orders. The draft missed the speed target and
was not promoted or retimed. The one-card controls stayed within the
nonregression margin, and all owned benchmark resources were removed.
The current preview and Round 4 status are unchanged.
[Full Approvals queue comparison](mvw-performance.md#read-the-native-approvals-queue-and-governance-votes-together).

## Eighty-third local verification pass

For SS-12, an isolated Approvals phase comparison on `58b7925` versus
`d4de60c` completed 192 matching signed responses with unchanged
encrypted records and sessions. Two of four arms missed observer
calibration. In the two arms within limits, combined read elapsed time
went from 8.94 to 5.28 ms and Jinja stayed near 3.01 ms. Card model
time includes its vote progress read, so these phases cannot be added.
The full comparison did not explain the earlier native page slowdown.
The draft remains held and the preview unchanged. A source-only
server plan check is staged. It has not run.
[Phase comparison](mvw-performance.md#separate-the-approvals-query-from-page-rendering).

For SS-05 and SS-10, seven tests for the proposed Factory compatibility
guard were staged in scratch (`7589938`). They describe concealment in
Outside agents, its exact detail and Copilot, Home, Drift and switching.
They also check that generic recovery refuses a staged Factory record
while ordinary reviewed enrollment can keep using its existing path.
The draft has no staging writer or product code. Whitespace checks
passed. None of the proposed behavior is verified until the guard runs
against the native paths and its rollback build.

For SS-12, source review mapped the remaining real integration of the
211-request driver. It keeps the 200 original pinned page connections
and 11 cold workflow connections, prepares all originals before one
release, and retains the stock header-write deadline and receipt
checks. A retry cannot serve as evidence for an original write.
Two socket-free tests of the full schedule passed. They exercised
pre-release cancellation without a send and continued peer draining
after a failure while the busy retry did not replace its original
witness. The real adapter has not run or been changed.

## Eighty-fourth local verification pass

For SS-12, the direct PostgreSQL plan check compared the original
queue statements and the held join on encrypted 1-card and 26-card
synthetic fixtures. All 12 plans ran under the same restricted role
and forced row-level security. The original and joined queries made
the same 26 signoff index probes in the larger fixture. The held
join did more small sorts, but executor times stayed under 1 ms and
changed direction across orders. That does not explain the earlier
full-page regression or justify a grouped rewrite. The records
matched and the disposable fixture was removed. No browser or HTTP
timing reran. The held draft and local preview are unchanged.
[PostgreSQL plan check](mvw-performance.md#check-the-approvals-plans-inside-postgresql).

For SS-05, the pending access-key link in the guide and roster now
opens exact review (`5ba3d3e`). It sends the already
validated request number to the existing native exact view. The full
queue and the later approval and issuance confirmations are unchanged.
Tests reproduced the old whole-queue link before changing the renderer.
The draft passed both focused SQLite postures with 36 tests and 12
PostgreSQL-only skips each. The signed native test verified the same
card and binding, no full queue read, a viewer refusal, one independent
approval and the unavailable pending-only link after the decision.
The installed candidate also passed restricted PostgreSQL signed
Chromium checks. The guide and roster links opened the exact request
without reading the full queue or making a write. A separate approver
cancelled once and recorded one vote. A viewer was refused. Restart
preserved the approved receipt and its signed audit entry. The approved
key action still opened its own confirmation, which was cancelled
without issuing a key. The disposable fixture was removed.

Both full PostgreSQL suites then passed 5,847 tests with 63 skips per
posture. Ruff and controller checks passed. The refreshed local preview
serves the new controller and kept the original SQLite records,
settings, six agents, four waiting approvals and eight Audit files.
Both health endpoints, the sample connection guide and the full queue
returned HTTP 200. Opening an exact existing key approval avoids
loading the rest of the queue. This pass did not time that journey.

For SS-12, the 211-request driver has an isolated `combined_once` overlay.
Eight socket-blocked tests passed with the archived Workload, a mock
transport and 200 simulated page connections. The tests exercised one
release in the original order, late role refusal and cancellation before
any send, peer draining after one failure, and the existing busy retry
without letting it count as the original. Simulated connections supplied
no header-write evidence. The real benchmark and preview are unchanged.
Native connection ownership, cold workflow connects, the original
200 ms gate and receipt persistence still need a fresh isolated run.
Two fresh matched launch sources are sealed. The control preserves the
original harness and the second adds only the dispatch overlay and its
helpers. File parity and syntax passed. Neither arm has run.

For SS-05 and SS-10, the Factory read guard is now a separate dormant
draft (`36cd9e1`). It excludes a tagged reservation from public
enrollment projections and refuses generic recovery before it can
write or audit an activation. It does not add a Factory writer or
change raw enrollment storage. Ruff and whitespace checks passed.
Its 12 regression cases, installed restart and rollback compatibility
remain unverified.

## Eighty-fifth local verification pass

For SS-12, one real ordered comparison ran the existing 211-request
driver and the separate preparation overlay against the same frozen
`65f7def` application. The control put 200 originals inside the
200 ms client submission window. The overlay put 145 inside it.
All 11 cold workflows missed the window in both arms, and the latest
original moved from 203.60 to 214.37 ms. Both arms verified all 200
original native page connections, ten live workflows and one Teams
decision, including exact signed receipts and persisted outcomes after
restart. An earlier overlay invocation was refused at the port check
before dispatching anything. The fresh equivalent copy ran after
the port cleared. No measured work was retried. Both owned fixtures
were cleaned, the overlay was not promoted and the preview was unchanged.
This does not qualify any Round 4 speed target.
[Client submission comparison](mvw-performance.md#place-the-same-211-original-requests-in-one-release-window).

For SS-05 and SS-10, the corrected, integrated Factory guard draft
(`5396acd`) explicitly refuses a marked exact Studio reference instead
of routing it through the policy for an agent that is not enrolled.
It also keeps the marker out of ordinary enrollment views and
recovery. In each posture, 14 focused SQLite cases and four real
PostgreSQL cases passed. The ordinary compatibility run passed 90
tests with eight skips per posture. The PostgreSQL test proved
application workspace-key scope under a restricted login and ordinary
signed recovery. This
record table does not use row-level security. The disposable fixture
was cleaned. An installed role and restart check, rollback, and the
Factory staging writer remain open. The draft is not in the preview.

## Eighty-sixth local verification pass

For SS-12, the current workspace has four effective CPUs and 16 GiB
shared by the app, database, driver and operating system. The Azure
kit's app budget is 4 vCPU and 8 GiB, and PostgreSQL's is 2 vCPU and
8 GiB. The extra affinity ID does not increase the CPU quota. A
standalone local smoke can still check workflows, but the original
Round 4 speed targets need an approved runner with those separate
budgets and spare capacity for the load driver. Do not rerun the
held 211-request overlay to qualify release latency.

For SS-05 and SS-10, source review confirmed that `5396acd` is a
dormant read and recovery guard. Some existing administrator write
paths still act on raw stored reservations, including budget reset
and trust restore. The guard is not a safe rollback build for a
live Factory staging writer. Focused release and budget-reset
refusal tests are staged in `f187b4c`. Their sentinels prevent
changes or audit effects in the test if a guard is missing. They
have not run, and no writer has been enabled.

The offline-installed `5396acd` wheel passed signed Chromium
checks on a disposable SQLite fixture. Viewer, Administrator and
Auditor sessions survived a clean process restart. Outside agents,
exact detail, Copilot, Home, Drift and switching showed the ordinary
enrollment while keeping the Factory reservation hidden. The
Administrator could recover their own ordinary reviewed enrollment
once. Generic recovery of the Factory reservation was refused
before and after restart. Its managed and roster records stayed
unchanged, with no Factory audit event, activation or key. The
Auditor verified the one ordinary signed enrollment event after
restart. The browser made no external requests. The fixture and
listener were removed. This verifies the read and generic recovery
boundary, not authorized control mutations, rollback or a Factory
release.

## Eighty-seventh local verification pass

For SS-05 and SS-10, the dormant draft `252f052` (local branch
`codex/factory-reservation-admin-guard`) adds two refusal checks for
ordinary gateway release and budget reset. Each reads the exact stored
sidecar entry under its existing lock and treats a marked reservation
as missing before changing it, recording an event, or resolving an
incident. The existing security-containment and role checks still apply.
An authorized administrator can release or reset an ordinary enrollment
without changing the neighboring reservation. The candidate passed 24
focused tests with one PostgreSQL-only skip in each SQLite posture.
The protected ordinary release, spending meters, and reviewed recovery
checks are included. Ruff and whitespace checks passed.

The exact candidate also passed six tests per posture against a
disposable PostgreSQL 16 instance with a restricted login. The signed
refusals left raw record revisions unchanged. Successful ordinary
release and reset wrote exactly two signed events, kept the other
records unchanged, and persisted through a fresh database connection.
The fixture used the actual PostgreSQL record store, not path files.

An offline-installed wheel of `252f052` passed signed Chromium and
SQLite checks on both sides of a clean restart. The Administrator's
two reserved actions returned the same refusal as a missing enrollment,
before and after restart, with no writes, audit entries, or incident
changes for the reservation. Viewer and Auditor could not perform the
actions. Canceling each native ordinary action sent no request. The
Administrator released the ordinary agent before restart and reset
its spending after restart. The reset preserved lifetime spend. The
Auditor verified exactly the two signed actions. Both process starts
passed readiness and liveness, and the disposable fixture was removed.

This draft does not change trust restore, responder Resume or Release,
or removal of a split reservation. Verify refusal before their first
durable effect, including when the managed entry or the sidecar is the
only record that was saved. The tests-only draft `c607ec8` covers Trust
restore and unregister with six signed refusal cases and two ordinary
controls. Syntax, Ruff and whitespace passed. The new cases await the
write guards. The Factory writer and rollback proof are still open.
The local preview did not change.

## Eighty-eighth local verification pass

For SS-05 and SS-10, the dormant `83b2b19` draft on
`codex/factory-reservation-trust-guard` guards ordinary Trust restore
and unregister. The exact marker in either stored record is enough to
refuse the action before a trust or gateway write, audit, or drift
change. The check stays under the existing operation locks and the
effect fence used by installation writers. It is not a coordination
guarantee for out-of-band database writers or uncoordinated replicas.
Unreadable authority refuses the action with an unavailable response.
Missing records keep their existing not-found response, and security
containment protections and restrictive Block behavior are unchanged.

Both focused SQLite postures passed 112 tests, with 12 PostgreSQL-only
skips each. The new signed cases covered paired and single-record
reservations, a tagged roster with ordinary managed trust, unreadable
authority, missing records, and successful ordinary restore and removal.
Existing protected-release, trust administration and reviewed Copilot
control checks also passed. Repository Ruff and whitespace checks passed.
Two additional fake-model checks per posture passed for ordinary Factory
retirement and updating the existing enrollment from a later version.

The same 16 signed cases passed in each posture against a disposable
PostgreSQL 16 installation using restricted logins and the actual named
record table. Refused actions left the stored record revisions unchanged.
Successful ordinary changes persisted when read through fresh connection
pools. This was serial fixture verification, not a load or concurrency
test. The disposable database was removed.

On the installed SQLite wheel, signed Chromium repeated both refusals
for all four reservation shapes across a clean restart. They returned
the same sanitized conflict, preserved the stored records, and did not
change audit, incidents, keys, or drift history. Viewer, Auditor and
Responder could not perform either action. An Administrator restored
an ordinary enrollment through the signed API and the change persisted.
On the native Outside agents page, Undo sent no remove request. The
confirmed removal sent one request after the undo window and remained
saved through a second restart. The Auditor verified exactly two signed
trust events. All three process starts passed liveness and readiness.

Responder Resume and protected Release, Fleet and scheduled controls,
rollback, and the Factory staging writer are separate gates. The
tests-only draft `d315cca` specifies eight signed native Resume cases,
including a reservation that is first visible inside the revocation
writer's lock. Syntax, Ruff and whitespace passed. The new cases await
the Resume guard and have not run. No writer was enabled and the local
preview did not change.

## Eighty-ninth local verification pass

For SS-05 and SS-10, the dormant `bc89dc6` draft on
`codex/factory-reservation-resume-orphan-guard` checks both stored
records for a reservation inside the native individual Resume action.
It compares the exact ordinary pause, or verifies that a capability
pause is still absent, before changing the gateway generation, trust,
or capability record. The shared effect fence stays held through
publication. An enrollment conflict or stale pause refuses the action.
Unreadable enrollment records return unavailable without exposing their
contents. An already protected hold still requires protected Release.

Source review of `edb2e4a` also caught an otherwise unnecessary write
for a paused ordinary enrollment that has a roster row but no effective
trust. That branch would have needed a third connection from the
named-record pool. The follow-up leaves the roster alone and clears
only the exact capability pause. Reservations are checked before
looking up effective trust. Managed and config-backed trust still
advance the existing control generation before restoring access.

The exact candidate passed 233 focused SQLite tests with 12
PostgreSQL-only skips in each posture. Cases included paired and partial
reservations, a marker visible only inside the writer, ordinary Resume
with and without a capability pause, and a successful retry after
readable authority was restored. Existing control-plane, revocation,
and reviewed Copilot controls were included as compatibility checks.
Repository Ruff and whitespace checks passed.

The exact candidate passed 11 signed cases in each posture against
PostgreSQL 16 with the deployment kit's eight-connection pool. The
late marker and corrupt record refusals changed no authority rows.
The ordinary actions and retry still worked. The separate unmarked
orphan case passed in both postures against a real two-connection pool.
It left trust and roster records byte-for-byte unchanged, updated only
the capability record, and kept the neighboring Factory pause. Fresh
pool readback matched. This does not qualify a two-connection pool for
controls that write managed or config-backed trust. The disposable
database was removed.

The installed SQLite wheel repeated eight signed reservation refusals
across a clean restart. None changed the reservation or its pause.
Viewer and Auditor could not perform Resume. The Responder canceled
an ordinary review without a request and then confirmed one native
Resume. The same native dialog cleared the ordinary orphan's pause
without granting trust, changing its roster record, or creating a key.
Both ordinary outcomes survived restart. The Auditor verified exactly
two signed successes. Both process starts passed liveness and readiness,
and the isolated browser fixture was removed.

Protected Release, Fleet and scheduled controls, rollback, and the
Factory staging writer are separate gates. `069d536` stages seven
protected Release cases on top of this candidate. These include a late
marker in the native writer, with a fake live registry that refuses any
attempt to unseal before the marker check. Ruff and whitespace passed.
The Release tests have not run. No writer was enabled and the local
preview did not change.

## Ninetieth local verification pass

For SS-05 and SS-10, the dormant `201eaf0` draft on
`codex/factory-reservation-protected-release-guard` adds a check inside
the exact protected revocation writer, before any live unseal, trust
restore, gateway release, or compensation. It reads both stored
enrollment records under the shared effect fence, which stays held
through publication. A known reservation refuses a reviewed or legacy
Release as a conflict. An unreadable record returns unavailable without
exposing its contents. The existing protected-generation comparison,
admin-only permission, and handling of later effect failures remain.

The exact candidate passed 299 focused SQLite tests with 12
PostgreSQL-only skips in each posture. A fake sealed registry confirmed
the check ran before unseal or reseal, including when only the writer
could see the marker. An unreadable writer view kept the hold and the
same review worked after the read recovered. Ordinary protected Release,
legacy and reviewed controls, and neighboring pause and containment
compatibility tests passed. Repository Ruff and whitespace checks passed.

The exact candidate passed all eight signed cases in each posture on a
disposable restricted PostgreSQL 16 database with the deployment kit's
eight-connection pool. Reviews and refusals changed no authority rows
or revisions. The fake sealed registry was not unsealed on refusal.
After a readable retry, ordinary release persisted across fresh
connection pools and kept the neighboring hold. The fixture was removed.

On the installed SQLite wheel, signed Chromium saw eight legacy and
eight reviewed-preselection reservation conflicts across a clean
restart. The held generations stayed unchanged and no successful
release was recorded for them. Lower roles could not release, and
ordinary Resume still refused protected isolation. On the native End
isolation workflow, Cancel sent no apply request. Confirm used the
exact review and cleared the ordinary trust, gateway, and capability
holds. The change survived restart, and the old review was rejected.
The Auditor verified the signed control and gateway release events.
Both process starts passed readiness and liveness. The installed check
did not use a live worker or PostgreSQL.

Fleet eligibility and reviewed apply, schedule verification, rollback,
and the Factory staging writer remain open. The shared protected Release
check also applies when those surfaces call it, but this does not
verify their eligibility, settlement, or timing. Fleet widening must
exclude a marked roster record even when ordinary managed trust still
exists, and an earlier review must become stale before any dependent
write. A due schedule may update its own bookkeeping, but must not
clear a marked hold or report that isolation ended. The tests-only
`c13b18c` draft specifies six Fleet Resume and Release cases and passed
syntax, Ruff and whitespace checks. These cases have not run. No writer
was enabled and the local preview did not change.

## Ninety-first local verification pass

For SS-05 and SS-10, the dormant `91c02b1` draft on
`codex/factory-reservation-fleet-widen-guard` excludes exact raw marked
records from Fleet Resume and End isolation even when their ordinary
trust entry is still visible. Refreshing an old review rejects the batch
before any action when its eligible targets changed. If the marker is
first seen inside the writer, the exact item returns a signed stale
result. The native Resume compare and protected Release check run before
their dependent writes. No new storage read or frontend eligibility
rule was added.

The final placement keeps these checks separate from the identity used
to record or replay restrictive timed isolation. The existing timed
Isolate workflow can record and replay a hold, but neither receipt
makes a marked target eligible for End isolation. Signed tests used a
marked roster paired with ordinary managed trust and confirmed that
replay made no authority or schedule change. The exact build passed
290 focused SQLite tests with 74 skips in each posture. Repository Ruff
and whitespace checks passed.

All seven signed cases also passed in each posture against restricted
PostgreSQL 16 with the deployment kit's eight-connection pool. Old
group reviews made no authority changes. The writer-only checks
recorded signed item and batch refusals without changing authority
rows. The ordinary applies and the restrictive timed hold persisted
through fresh pools. The timed receipt replay did not change the
timetable or protected generation. The disposable database was removed.

On the installed SQLite wheel, signed Chromium first reviewed two exact
Custom agents for each widening action. After the separate fixture
recorded the marks and restarted, both old reviews were refused before
any item ran. The new native Resume review offered the Responder only
the ordinary paused agent, and End isolation offered the Administrator
only the ordinary isolated agent. Cancel sent no apply request. Both
confirmations wrote exactly their reviewed operations, with signed
item and batch records. A second restart retained both ordinary results
and the two marked holds. Viewer could not act, and Auditor verified
the permitted history. This browser proof did not simulate the writer's
late read or a due schedule.

Verification of due schedule execution, rollback and the Factory
staging writer remains open. The tests-only draft `2f27a82` specifies
five due-release cases on this build. Known reservations must retain
their exact hold and end the schedule as superseded. Unreadable
authority must retain the hold and allow a later retry. Static checks
passed. The new cases have not run. The local preview did not change.

## Ninety-second local verification pass

For SS-05 and SS-10, the signed due-release cases first passed at
`2f27a82`, which adds only tests to guarded `91c02b1`. A matching marked
hold stayed in place and the schedule ended as superseded, with a
signed refusal and no future
claim for that schedule. Unreadable authority returned unavailable,
kept the hold, and left the schedule retryable with its lease cleared.
A subsequent healthy check released only the intended ordinary hold,
once. The tests use a controlled clock and the real manual due-check
route. They do not start an unattended timer or a Factory writer.

The initial PostgreSQL verification also found that an empty sweep
rewrote the same timetable bytes and advanced the row revision. The
dormant `d5766a7` draft on `codex/factory-reservation-due-release-guard`
still validates and scans the timetable under its strict lock, but does
not save it unless the sweep claimed a schedule. The exact draft passed
339 focused SQLite tests with 42 skips in each posture. Cases included
empty sweeps before and after an ordinary release, exact lease
ownership, replacement generations, arming recovery, and audit
acknowledgment. Ruff and whitespace checks passed.

All six signed cases passed in each posture against restricted
PostgreSQL 16 with the deployment kit's eight-connection pool. Ten
empty checks per posture left the timetable revision and all three
authority records unchanged and recorded no audit event. An actual
claim still saved its lease and result. Marked holds stayed intact and
an unreadable case remained retryable. The successful retry and
the ordinary release persisted through fresh pools. These checks do
not eliminate the read
or lock used to make an empty decision. The database was removed.

On the exact installed SQLite wheel, signed Chromium used the native
scheduled releases page and a controlled server clock. The review
only read records, and Cancel made no release request. The Administrator
confirmed two due checks. The marked schedule ended as superseded with
the same protected generation, and the ordinary hold cleared once.
Across clean restarts, the Auditor verified both signed outcomes. Three
empty checks made no timetable save. The Auditor could read but not
run the check, and Viewer and Responder could not read the schedule.
The isolated fixture was removed.

A cold start of `2f27a82` is not a downgrade from `91c02b1`, since the
runtime is identical. The empty-sweep fix changes runtime behavior but
not storage format. Neither build was qualified to roll back a future
Factory writer. Source review identified further exact credential,
gateway admission, and export checks needed before a split reservation
can be treated as a safe rollback state. The tests-only `e233b51` draft
specifies six native access-key refusal cases for a marked roster with
ordinary trust. Static checks passed. The new cases have not run. No
rollback or Factory staging writer was verified. The local preview did
not change.

## Ninety-third local verification pass

For SS-05 and SS-10, the dormant `a90499a` draft on
`codex/factory-reservation-credential-guard` checks both raw enrollment
records inside the existing credential authority. It runs before
creating an approval, reporting approval status, issuing a new key,
replaying an issuance, or delivering a recovered receipt. The locked
approval writer checks the exact roster again before spending an
approval. The native routes give a private not-found response for a
known reservation and preserve unavailable handling for unreadable
authority. Ordinary role and ownership checks are unchanged.

The exact build passed 291 focused SQLite tests with three skips in
each posture. Signed cases included a split reservation with ordinary
effective trust, a marker visible only inside the approval writer,
failed approval and receipt operations with no durable effects, and a
neighboring eligible approval. Ordinary access-key retry, audit and
sign-in role compatibility checks passed. Ruff and whitespace checks
passed.

All seven signed cases passed in each posture against restricted
PostgreSQL 16 with the deployment kit's eight-connection pool. Approval
tests used a synthetic workspace under forced row-level security. The
refusals left the exact roster, trust, approval and receipt records
unchanged, including when only the locked writer saw the marker. An
eligible neighbor received and kept an ordinary approval. No key was
generated by this PostgreSQL fixture. The database was removed.

In signed Chromium on the installed SQLite wheel, marked request,
status, issuance, replay and recovery attempts returned the same
private not-found response before and after restart. Neither an
approval nor a key was made for the reservation. The native ordinary
Create access key flow canceled without a request, then created one
step-up approval after confirmation. A different authorized approver
approved it. The requester could not approve their own request, and
the approved result persisted across restart. The Auditor verified the
signed decisions. No bearer was generated in this browser proof. The
isolated fixture was removed.

This does not change the general approval queue, admission for
existing keys, or Factory export review. A key-bearing Factory export
uses the guarded issuance function but may already have recorded an
export request. No-key export, live admission, Factory writer and
rollback remain open. The tests-only `7635496` draft specifies nine
REST admission cases, with refusal before body admission or downstream
work and a separate eligible control. Syntax, Ruff and whitespace
checks passed. The tests have not run. The local preview did not change.

## Ninety-fourth local verification pass

For SS-05 and SS-10, the dormant `c81876a` draft on
`codex/factory-reservation-rest-admission-guard` checks the exact stored
roster for a reservation after the existing REST bearer verifier has
resolved an identity. It checks before publishing the identity or
taking a body slot. Marked or unreadable records return the same
generic unauthorized response as an invalid credential. The full
effective trust registry remains visible to the credential matcher,
so the check cannot turn an ambiguous match into a unique one. An
ordinary unmarked trust entry with no roster row keeps its existing
admission behavior. This applies to opaque REST bearers and the
platform JWT branch, not signed-body authentication or other transports.

The PostgreSQL path requests the managed trust and roster documents
together, feeds the saved trust through the same strict config and
registry validation, and checks the roster only after a successful
credential match. The SQLite path keeps its existing private-file
trust checks. Admission also refuses duplicate fields in the roster
instead of choosing one value. This is not a latency benchmark.

The exact build passed 290 focused SQLite tests with three skips in
each posture. The label-only cases checked all six routes before body,
rate or business work, including a null marker, unreadable or duplicate
roster, an ambiguous matcher, the JWT verifier branch, and eligible
ordinary controls. Repository Ruff and whitespace checks passed.

The exact candidate passed thirteen cases per posture against
restricted PostgreSQL 16. Across 22 requests in each posture, the warm
authentication step used one pool checkout and one combined select for
the two workspace records, with no other named-record query in that
step. Scoped and neighboring records stayed unchanged after the
requests and a fresh pool. The fixture used verifier stand-ins, not
issued credentials. It did not measure downstream, cold-start, or
end-to-end performance. The disposable database was removed.

On the exact installed SQLite wheel, guarded loopback requests repeated
the resolver-label checks across a clean restart. Sixteen resolved
marked or null-marker requests, including the JWT-shaped stand-in,
matched the generic private response for unknown labels. None reached
application body receive, body-slot, rate or business work. The ordinary
control reached the normal body and rate gates and a mocked screen
handler on both starts. The authority records stayed unchanged. This
was an installed REST check, not a test with an issued access key or a
live platform issuer.

The proof covers the first admission decision, not a marker appearing
after admission or later writer effects. A fresh post-body check and
last-seen write recheck are specified in the tests-only `5f813a0`
draft. Its eight cases passed static checks but have not run. Later
writer effects, no-key export, a Factory writer and rollback remain
open. The local preview did not change.

## Ninety-fifth local verification pass

For SS-05 and SS-10, the dormant `63ff9b7` draft on
`codex/factory-reservation-rest-post-body-final` checks the exact roster
again after REST bearer body admission, before updating last-seen or
routing to agent work. It uses the roster read that last-seen already
made, with strict parsing. If a stamp is due, it checks again inside the
existing effect fence and strict roster lock. A reservation or unreadable
authority returns the generic unauthorized response. A missing exact
row or document remains compatible with ordinary trust-only routing.
Optional stamp lock or save failures do not turn a readable, eligible
request into a denial. Signed-body authentication is not changed by
this check.

Review of `1f7fb59` found that a second error during lock cleanup
could mask a refusal already observed inside the writer. The follow-up
keeps the original refusal through cleanup and still signals the
failure inside the lock so the writer rolls back. The two regression
cases combine a synthetic cleanup failure with a marked or unreadable
record. Other cases cover ordinary routing with missing data or an
optional bookkeeping failure. Existing REST, roster, and worker
coordination tests were included. The exact build passed 273 focused
SQLite tests with six skips in each posture. Ruff and whitespace
checks passed.

All twelve cases passed in each posture against restricted PostgreSQL
16 with the deployment kit's eight-connection pool. The ordinary
recent-stamp path used one exact read and one checkout after body
admission, without taking a writer lock. Late refusal cases entered
the real writer, then used synthetic read and cleanup faults. Those
refusals changed no persisted revision, authority, or audit. Ordinary
optional stamp failures still routed. The fixture used labels, not
issued credentials, and was removed.

On the installed SQLite wheel, ten late refusals across two clean
starts matched the private unauthorized response for unknown labels.
They included two simulated lock-cleanup failures after a marked read.
None stamped last-seen, recorded an audit event, took a rate bucket or
reached mocked work. The authority bytes stayed unchanged. The ordinary
recent and optional write-failure controls reached the mocked handler.
No real credential or live agent action was used. The fixture was removed.

This does not make later screen, approval, or run effects atomic with
the fresh read. The tests-only `c159d45` draft specifies seven screen
cases for the fresh authority, approval and denial writers. It passed
syntax, Ruff and whitespace checks and has not run. The writer-specific
guards, no-key export, Factory writer and rollback remain open. The
local preview did not change.

## Ninety-sixth local verification pass

For SS-05 and SS-10, the dormant `53d3f31` draft on
`codex/factory-reservation-rest-screen-final` checks exact roster
authority at REST bearer screening, before any screening verdict audit.
It checks again inside the existing writers for approval creation and
denial counts. The bearer trust-denial audit now follows that locked
check and still precedes the counter write. A reservation or unreadable
record refuses the request without changing any of those records. The
follow-up also refuses if a required approval or denial lock is
unavailable. The Shield path keeps those writer failures separate
from scanner failures, so they do not produce a scanner-error audit.
Earlier rate accounting can already have occurred. Ordinary screening
keeps its existing read and no new lock on the Allow path.

The exact build passed 271 focused SQLite tests with 13 skips in each
posture. Cases covered fresh admission, the halted path, approval and
denial writers, and a Shield denial with a late marker or unreadable
authority. The synthetic acquisition faults refused before audit or
other effects. Ordinary Allow still worked. Ruff and whitespace checks
passed.

Fourteen cases passed in each posture on restricted PostgreSQL 16,
using the deployment kit's eight-connection pool and an isolated
World workspace. Refused requests left both named and World records
unchanged. Locked marker cases entered an actual roster writer before
the synthetic read. The new lock-fault cases stopped before acquiring
that lock. The ordinary control used one roster read and one trust
read without a writer lock. The database was removed.

The final installed SQLite wheel repeated fourteen synthetic refusals
across two clean starts at the native screening, approval and denial
boundaries. This included Shield denial with a required lock refusal
before acquisition. The private unauthorized response had no approval,
authority, audit or incident effect from the refused screen. The
ordinary control used the native policy and wrote one signed Allow
audit per start. The first event survived restart. The fixture used
labels and simulated faults, not real keys, live work or an actual lock
failure. It was removed.

This does not make Allow atomic with later enrollment changes, and it
does not change approval polling, signed-body or execute callers, or
the live run writers. The tests-only `a3bef92` draft specifies six
cases at the first Start and Heartbeat authority read. Syntax, Ruff and
whitespace checks passed, and the tests have not run. No-key export,
Factory writer and rollback remain open. The local preview did not change.

## Ninety-seventh local verification pass

For SS-05 and SS-10, the dormant `0cc74d4` draft on
`codex/factory-reservation-rest-live-entry-guard` checks exact roster
authority at the first REST bearer Start or Heartbeat read. It uses
the roster in the existing joined PostgreSQL read, not a second
checkout. A known reservation or unreadable view returns the generic
private unauthorized response before preparing a goal or receipt,
recording Start admission, or updating a heartbeat. Existing emergency
stop, revocation, containment, expiry and ordinary replay behavior
remain. The later fenced Start callback has not been changed.

The exact build passed 228 focused SQLite tests with 38 skips in each
posture. Cases included first-read refusal and ordinary Start and
Heartbeat ordering, plus existing signed admission, keyed replay,
idle expiry and finish compatibility. Ruff and whitespace passed.

All six cases passed in each posture on a restricted PostgreSQL 16
fixture. At the first live authority read, each refusal used one joined
select and one checkout. The ordinary Heartbeat read once, and Start
read twice including its existing activation refresh. The refusals
left persisted rows and revisions unchanged. The ordinary PostgreSQL
controls used stand-ins for World writes and audit to check ordering;
this was not a live-work or latency test. The database was removed.

The installed SQLite wheel denied four Start and four Heartbeat
attempts across clean restarts, including Heartbeats for genuinely
stored synthetic goals. Each refusal left the records unchanged.
Ordinary Starts wrote signed admission records and active goals. Three
exact keyed replays after restart did not repeat the audit or advance
heartbeat. Authorized Heartbeats changed only their own timestamp.
The isolated fixture used labels and did no live work. It was removed.

This is not a proof against a reservation arriving during later Start
activation or at the separate Heartbeat writer. The tests-only
`01c96d3` draft specifies five cases for the existing fenced Start
activation and exact replay check. Static checks passed and the tests
have not run. That work, the Heartbeat writer, run completion, Factory
writer and rollback remain open. The local preview did not change.

## Ninety-eighth local verification pass

For SS-05 and SS-10, the dormant `c1177f0` candidate on
`codex/factory-reservation-live-start-refresh-guard` carries the bearer
reservation requirement into Start's existing fenced authority refresh.
If the roster is unavailable or the enrollment is now reserved, Start
returns a private 401 before making a prepared goal active or returning
the saved active receipt for an exact keyed retry. The existing joined
authority read does the check. This adds no checkout or lock.

The earlier prepared row and signed admission may already be durable
when the final check declines. They are not a successful activation,
and the refusal does not revoke a run already active. Focused SQLite
coverage passed 218 tests with 38 skips in each posture. That included
both late refusal cases before activation or receipt disclosure,
plus normal exact replay, signed admission, Heartbeat, idle expiry and
finish compatibility. Ruff and whitespace checks passed.

On restricted PostgreSQL 16 with forced tenant RLS, all five cases in
`test_factory_bearer_live_start_refresh_guard.py` passed in each posture.
Every Start attempt made one joined SELECT before the fence and one
inside it, with two total checkouts and no other named-document SQL.
Actual stored active and prepared sentinels and exact and decoy roster
records remained unchanged. This fixture used stand-ins for activation,
receipt reread and audit, so it does not prove a real PostgreSQL write or
cross-worker atomicity.

The installed wheel passed both probes on two clean CLI starts with a
real SQLite store. Four prepared attempts and four active replays were
refused at the actual final fence. The prepared rows still had no
heartbeat. After restart and recovery of the roster read, exact retries
activated the same two prepared goals and returned the original success
for both already active goals without changing their saved receipts or
heartbeats. All four unique signed admission entries verified without
duplicates. A signed administrator checked the recovered run's exact
native scorecard in Chromium. There is no Copilot action for a bearer
Start. These were isolated fixtures, not a deployment or a latency test.

The separate Heartbeat writer, live completion, no-key export, Factory
writer and rollback are still open. The current candidate does not
publish reservations, and the Heartbeat writer still binds a run to its
agent ID, not the enrollment that activated it. A fresh-only Factory
writer can be verified separately if it refuses existing enrollments
and IDs with still-live runs from an earlier enrollment. Reusing one
of those IDs would require a persistent run-enrollment binding. An
in-place reservation change on an active enrollment would require a
writer-qualified authority check. No new Heartbeat lock was added.
The sample preview did not change.

## Ninety-ninth local verification pass

For SS-05 and SS-10, the dormant `0d50567` candidate on
`codex/factory-live-enrollment-reuse-cutoff` adds a private read-only
World check for exact-identity live work. The future reservation writer
can use it to refuse reusing an ID with an active run or a blocked
prepared Start. A missing or old heartbeat does not prove retirement.
An unresolved exact prepared origin still blocks if its receipt cannot
be read. A finish receipt or expiry event takes priority over an active
status. Unrelated owners, origins and workspaces do not block.

Both backends use a single existence query that returns only a boolean,
without opening the receipt body or altering records. SQLite verifies
the caller's workspace matches the open store, and PostgreSQL uses the
exact tenant predicate. Invalid identity and read failures do not return
clearance. Local SQLite query planning used an existing exact owner
index. No migration, new route, Copilot command or enrollment write was
added. Both SQLite postures passed 124 focused tests with 62 skips,
including seven new cutoff cases in each posture. Ruff and whitespace
checks passed.

With disposable PostgreSQL 16 available, the cutoff module passed all
15 tests in each posture without skips. Each run included seven SQLite
cases, seven PostgreSQL cases with RLS off to check the explicit tenant
filter, and one PostgreSQL case using the restricted login and forced
RLS with an eight-connection pool. Read failures raised instead of
clearing the identity, and a healthy retry found the same saved work.
The read-only checks left the fixture rows unchanged. This was not a
load, lease-count or write-transaction test.

Three cold processes using the same offline-installed wheel saw the
same exact synthetic goal persist, first prepared, then active.
Each cutoff call ran with SQLite writes denied, and the DB and WAL bytes
were unchanged by the query. An unrelated active goal was identified
only when queried by its own ID. A completed goal with an active status
still did not block. The fixture performed activation through World
storage alone, not through native release or signed Start. There is no
manual browser or Copilot path for the private cutoff. The installed
fixture was removed.

This query does not authorize a release. A future writer still needs
exact approved-version and raw enrollment checks, plus a final admission
rule for an older Start preparing outside the activation fence. A false
result does not settle pending charge or audit delivery. The Factory
writer, live completion, no-key export and rollback remain open. The
sample preview did not change.

Native no-key export is a single administrator POST with no download GET.
Its next guard must refuse an unfinished Factory release before building
or auditing the package, while preserving exports of eligible older
versions and completed releases without a current enrollment. A fast
path for an exact completed envelope is a design option only if the
future writer cannot write that envelope before activation. This pass
made no export changes.

## One hundredth local verification pass

For SS-05 and SS-10, the dormant `a483774` candidate on
`codex/factory-reservation-no-key-export-guard` checks the native
administrator no-key download before building a package or recording
an export event. An exact completed release uses one Factory read and
no trust or roster reads. For an ambiguous released version, the
existing local fence protects a fresh read of the exact version and its
raw enrollment authority. A known reservation on either record gives a
private 409, and unreadable authority gives a private 503. An eligible
unmarked older version can still be exported without an enrollment or
access key. The mint and Foundry push paths were not given a new guard.

The no-roster path depends on the future writer never publishing the
exact approved, finalized enrollment envelope before activation is
durable. This pass does not add that writer or verify a mixed-version
rollout or rollback build. Its fence linearizes an ambiguous export's
eligibility check, not the delivery of an already eligible archive.

The selected SQLite suite passed 162 tests in each posture, with nine
skips and five deselections. The 26 new signed-request cases included
split marks, duplicate and unreadable authority, a healthy retry, exact
version recheck after the fence, role and input refusals, an eligible
legacy package and the completed release's no-roster path. The selected
compatibility tests also covered Factory, the export templates and the
existing enrollment guards. Ruff and whitespace checks passed.

All 26 cases also passed in each posture on restricted PostgreSQL 16
with forced RLS and size-eight pools. The completed release took one
physical Factory SELECT and checkout. The ambiguous path took one
Factory SELECT before and one inside the fence, then one joined raw
authority SELECT inside it. No checkout was held at fence entry and the
reads never held two at once. The exact and neighboring stored records
did not change. This fixture used stands-ins for package build and
export audit and did not measure latency.

Three clean starts of the installed SQLite wheel passed the health
probes. A signed administrator downloaded the finalized package in
Chromium. A released older version still downloaded through the native
API, while a retired version and a signed viewer were refused. The
held release produced the same private refusal and no package or audit
across restart. Restoring the synthetic authority allowed an exact
retry to download the unchanged version. ZIP entries, definition bytes,
archive digest and all six signed request and completion events verified.
No key was issued and no package was run. Copilot has no download
action. The scratch service was removed and the shared preview did not
change.

The same deterministic ZIP is currently compressed once for its
metadata and again for its response bytes. A separate performance
candidate can compress once after the existing requested-audit check,
then hash and return those same bytes. Preserve archive parity, failure
ordering and credential issuance. This pass made no ZIP performance
claim. Factory writing, live completion and rollback remain open.

## One hundred and first local verification pass

For SS-10 and SS-12, the dormant `codex/factory-export-compress-once`
candidate uses one deterministic ZIP for the download, its size and
SHA-256, and the completion audit. The earlier path compressed the
same package again to create the response. The export-request audit
still precedes compression, and a failure there or in compression
still prevents optional minting and the completion audit. The public
package description interface is unchanged. No change was made to
the Factory release, roster or permission checks.

The runtime revision is `7b166b4`. Its tests-only child `f615cfc` adds
eight cases for exact archive bytes and metadata for Azure, AWS and
Foundry, the legacy description, role refusal, audit and ZIP failures,
and healthy retries with a fake mint to check effect ordering. The
changed code and tests passed Ruff and whitespace checks.

The selected SQLite suite passed 170 tests in each posture, with nine
skips and five deselections. Two clean starts of the installed runtime
passed health checks. A signed administrator downloaded all three
formats in Chromium on both starts. Each download invoked one package
compression and one ZIP writer. The exact definition, ZIP files and
digest matched across restart, and all twelve signed export audit
entries verified. A signed viewer could not download. An unfinished
release was refused before opening a ZIP writer or adding any export
events. No access key was issued and no package was run. There is no
Copilot download action. The isolated runtime was removed.

An exact before-and-after CPU comparison of the archive-assembly step
completed 120 pairs across the three real package templates and both
orders. It used the same built packages, equal warm-up, Python 3.12.14,
and zlib 1.3.2. Each of the six groups met the predeclared 0.50 ms and
10% savings thresholds, with matching output bytes, archives and
digests. Paired median savings were 3.81–4.84 ms for Azure,
3.97–3.99 ms for AWS and 5.02–5.17 ms for Foundry, or 44–52% of
the old assembly CPU time. This did not measure storage, signing,
credential issuance, HTTP download or page latency. The shared sample
preview did not change.

The next Factory writer precondition remains the exact durable approval,
not the aggregate queue status. A valid vote accepted before expiry can
finish after delayed Audit delivery. Source review identified the need
to preserve the attached pending vote while delivery is outstanding and
validate the exact approved receipt before publishing. No settlement,
live completion or rollback change was made in this pass.

## One hundred and second local verification pass

For SS-06 and SS-10, local runtime candidate `2e8c407` keeps a Factory
approval attached when a final decision was accepted but signed audit
delivery is incomplete. Factory's expiry check waits for the same
World reservation used to accept a vote. It then reads the current
exact approval and checks for a saved final outcome, even if that vote's
own audit was delivered while another delivery was still waiting.

Only a still-pending exact card whose bound deadline passed and which
has no recorded final outcome can go back to Tested. Missing, unreadable
or mismatched evidence does not clear it. The Factory write uses the
observed revision and attachment, with no retry against a replacement
using old evidence. The World transaction is released before the Factory
write, and the expiry check makes no decision, enrollment or World write.
The normal in-deadline queue path does not take the new reservation.

The expiry check never releases an agent. Later rejection of an already
detached queue item is not blocked by this check, and this is not a
global approval close or a fresh authorization to publish. The existing
activation procedure and the Factory writer's exact durable approval
receipt remain separate work.

The runtime candidate is on `codex/factory-approved-vote-expiry-recheck`
with tests-only child `31aa43b`. The focused SQLite suite passed 198
tests with eight skips in each posture. The seven new native cases
covered delayed signed delivery, partial-only and unvoted expiry, a
failed read, and replacement of either the attachment or version before
the Factory write. A valid delayed decision could release only after
the existing delivery path completed, and no retry used stale proof.
Ruff and whitespace checks passed.

On restricted PostgreSQL 16, four cases passed in each configuration
with forced RLS and a size-eight pool. PostgreSQL confirmed a real
parent-row lock wait behind an already-running vote. The cutoff's fresh
outbox statement then saw the committed final intent while the approval
was still pending. It also retained the delivered-final split, refused
foreign and legacy scope, and did not clear an approval from a nested or
non-current transaction. The fixture tested World storage and locking,
not signed request delivery or a cross-store transaction with Factory.

Three clean starts of the installed SQLite wheel passed both probes.
An operator submitted two native releases. A signed independent approver
recorded a successful vote on one while Audit was unavailable. The
operator could not self-approve and a Viewer could not open the exact
queue request. After the Factory deadline and a cold restart, the voted
version kept the same approval and remained unenrolled. The unvoted
control went back to Tested with an expired outcome. After restoring
Audit, the fixture called existing delivery on the original event. It
did not cast another vote or exercise a browser retry. The same event
verified once and the exact version appeared released and enrolled in
the native UI. Repeating delivery did not duplicate the event or
enrollment. No agent keys or providers were used. The isolated service
was removed, and the sample preview is unchanged.

## One hundred and third local verification pass

For SS-06 and SS-10, dormant runtime `df78ee5` validates a Factory
release against an exact, backend-supplied approval delivery snapshot.
It rechecks the stored definition and test gate, uses the same target
and parameter commitments as submission, and verifies the workspace,
provenance, attachment, binding and original saved quorum. One-voter
approvals require their actual final outbox record. Multi-person
approvals require a delivered decision matching each saved signoff.
Repeated identities and the requesting or editing person cannot fill
the quorum. A delayed delivery is not re-expired from an audit timestamp.

The validator makes no storage writes and does not authorize publishing.
It confirms recorded delivery acknowledgments, not independent signatures
or the historical role of an approver. Production still needs one exact
scoped snapshot reader and a way to prove signed audit bytes if required
for release. Existing delivery markers do not retain the audit day and
row hash needed to verify an exact entry without searching retained log
segments. No settlement, enrollment, export or rollback path was wired
to this checker.

The `codex/factory-exact-approved-receipt` candidate, with tests-only
child `2972f98`, passed 219 focused SQLite tests with eight skips in
each posture. The 21 new cases used native one- and two-person votes,
independently verified signed audit, and rejected withheld delivery,
wrong workspace or record binding, definition or test changes, missing
or mismatched signoffs, and duplicate or barred identities. Ruff and
whitespace checks passed.

The offline-installed SQLite build accepted a real signed native vote
from an independent approver. The submitting operator could not
self-approve, and a Viewer could not open the exact queue request. The
fixture paused the existing automatic Factory release and independently
verified the matching signed audit entry. A new process opened the saved
SQLite store and committed WAL read-only. The validator returned the
exact attached version, Factory revision, approval, binding, decision
and approver. Withholding the marker or changing the attachment in a
copy was refused. The database, WAL, Factory record, roster and audit
bytes did not change. No agent was enrolled or issued a key, and the
isolated fixture was removed. There is no browser or Copilot action for
the private validator itself.

Three cases passed in each posture under restricted PostgreSQL 16 with
eight-connection pools, sealed records and forced RLS. A scratch-only
snapshot supplied real stored one- and two-person approvals and signed
delivery receipts. The split case with an earlier delivery still
outstanding was refused, as was a wrong workspace. The test kept the
raw card workspace, encoded World vote namespace and governed Factory
scope distinct. Stored rows, revisions and audit files were unchanged
by validation. This is not a production PostgreSQL reader or a latency
test. The fixture was removed and the sample preview remains unchanged.

The next reader can take one bounded exact-workspace snapshot of the
parent approval, signoffs and outbox without locking them. If independent
signed proof is required, record the actual audit day and row hash from
the durable append or a verified replay. The vote and delivery timestamps
are not reliable file addresses, especially when delivery was retried
after rollover. Neither follow-up is enabled here.

## One hundred and fourth local verification pass

For SS-06 and SS-10, dormant `40f422d` adds a private Factory receipt
reader backed by one committed World snapshot. SQLite reads the parent,
signoffs and outbox in a deferred transaction on the file reader, with
the shared connection fallback for isolated in-memory databases. It
does not take a World write reservation. PostgreSQL reads all three with
one exact-tenant application SELECT, including the encryption posture
marker on cold reads. It keeps the raw card workspace separate from the
encoded vote scope. The existing GUC bind still applies under RLS.

Both readers keep delivered and undelivered rows and reject overflow
instead of validating a truncated receipt. These limits bound the
returned data, not the cost of scanning a large outbox. No new index or
latency claim was made. A private wrapper passes the snapshot through the
unchanged receipt validator and maps missing or unreadable evidence to
an unconfirmed approval. It does not settle the release, make audit
delivery, or issue a key. No browser or Copilot path calls it yet.

The `codex/factory-approval-receipt-reader` candidate, with tests-only
child `afceb3e`, passed 229 focused SQLite tests with eight skips in
each posture. Ten new reader cases covered committed file and memory
snapshots, wrong scope or provenance, cap overflow, read failure, and
retry. An ordinary audit acknowledgment committed between the parent
and child SELECTs on another SQLite connection. That read still saw the
previous complete snapshot, while the next read saw the new one.
Ruff and whitespace checks passed.

Six restricted PostgreSQL 16 cases passed in each configuration with
forced RLS, sealed approvals and size-eight pools. Cold and warm reads
each used one application SELECT, one checkout and the existing tenant
GUC bind. The cold query included the migration marker, and the warm
query skipped it. Wrong tenant and wrong provenance returned no record,
and each child set failed closed at one row over its cap. During an
ordinary audit acknowledgment, the reader saw the previously committed
pending state before the commit, then the complete approved state
afterward. It did not lock any rows for update or change stored evidence.
The PostgreSQL fixture was removed.

An installed SQLite fixture recorded a real signed native approval and
kept the Factory version waiting by withholding publication in the
fixture only. A clean process reopened the saved World data and committed
WAL, independently verified the signed audit entry, and exercised both
the backend reader and wrapper. Each call used a deferred begin, three
SELECTs, and rollback of its read transaction. A missing child read
refused the receipt, cleared the transaction and recovered on retry.
A mismatched attachment also refused. Saved World, Factory, authority
and audit bytes remained unchanged. No provider or access key was used.
The scratch service was removed and the sample preview is unchanged.

This reader is not wired to settlement. The signed entry in the fixture
was verified separately. An internal signed append acknowledgment that
retains the real audit day and row hash is still needed for bounded
independent signature proof without guessing the file from timestamps.

## One hundred and fifth local verification pass

For SS-06 and SS-10, dormant `d91ffb5` adds an opt-in internal address
for a signed approval audit entry. When a new row is durably appended,
the writer returns the actual segment day and the hash it already
computed. It does not read back the file just to discover the address.
For a retry it checks the exact retained identity and body, verifies and
syncs the matching segment, and returns the original address. It does
not use the vote or retry timestamp to infer the file. After an uncertain
result at rollover, it checks retained evidence before attempting any
append on a different day.

The opt-in path refuses missing signing, ambiguous duplicate or
conflicting evidence, and unreadable or incomplete segments. It can
verify a sealed historical segment without appending to it. Existing
boolean writer paths, approval delivery, Factory publishing and the
Audit UI were not changed. This address does not independently attest
to approval scope or roles, and retention or re-anchoring can invalidate
it. Retained evidence still needs its normal pre-append search and
signature verification. There is no page or whole-log speed claim.

The `codex/signed-approval-audit-locator` candidate, with tests-only
child `92f6604`, passed 206 focused tests in each posture. Nineteen new
cases covered exact signed bytes, plaintext and both sealed historical
formats, uncertain sync, rollover, integrity and duplicate refusal,
and unchanged public boolean behavior. Ruff and whitespace checks
passed.

Two clean processes using the offline-installed runtime appended a
synthetic signed decision and replayed it the next day. The decision
occurred on a third, earlier date. Both calls returned the original
physical day and hash. The fresh append ran one retained search before
writing and no address search after a successful fsync. Replay wrote no
new decision, left the old bytes unchanged, and independently verified
the signed row on both starts. The fixture did not run a browser,
approval queue, release, or provider. It was removed. The shared sample
preview is unchanged.

The address is not yet persisted in a delivery receipt. A future
integration must commit the address with the exact acknowledgment before
settlement, then verify that entry with the exact audit reader under
the appropriate authority. Do not infer historical addresses from timestamps or append
a replacement simply because retention removed a known row.

## One hundred and sixth local verification pass

For SS-06 and SS-10, dormant runtime `8212a42` can persist the signed
audit address with the first acknowledged Factory vote in World. An
internal caller must supply the full exact vote along with the writer's
address. The same transaction records the delivery time and address,
then handles the existing quorum finalization. Exact retries preserve
the original time and address. A changed address, unrelated vote or
workspace, or attempt to add an address to a previously delivered
legacy vote is refused. Ordinary delivery still uses its existing path.

The forward v62 migration adds one nullable column. Existing pending
and delivered rows are not backfilled, and old binaries that reject
newer World schemas are not a supported downgrade. The address records
what the trusted signed writer returned. This database seam does not
look into audit files under a database lock and does not prove that the
signed row is still retained. No native route opts in, and no new
Factory publication path was enabled.

The `codex/factory-signed-audit-ack` candidate, with tests-only head
`8a29e81`, passed 239 focused tests and 13 skips in each SQLite posture.
Seven new cases used real signed rows to check first delivery, retained
quorum, failure rollback, immutable retry, scoped reads, and migration
from v61 without inventing an old address. The migration tests also
verify the complete current ladder. Ruff and whitespace checks passed.

Five cases passed in each configuration on restricted PostgreSQL 16
with forced RLS and a size-eight pool. One UPDATE stored the time and
address together on the pending outbox row. A late guard refusal rolled
back both pieces and finalization. The already signed row remained
available for a healthy retry. Reopening showed the original timestamp
and address, with no new outbox row version on an exact retry. Final
delivery alone did not take effect while an earlier vote was pending.
The fixed migration test upgraded a physical v61 fixture, preserved
historic delivery without an address, and allowed an unacknowledged vote
to obtain its first address. The disposable database was removed.

The installed SQLite v62 fixture used a signed native vote to create
one real pending outbox record. The operator could not self-approve,
and a Viewer could not read the exact queue request. A clean process
verified the real signed row and used the opt-in acknowledgment to
store its address, delivery time, and approved outcome. Another clean
process reopened the store, refused a copied mismatched address and
preserved both values on the exact retry. It verified the same signed
row, with no duplicate audit or change to the waiting Factory version
or roster. No new route, agent key, provider or publishing was used.
The isolated service was removed and the shared sample preview is
unchanged.

Connecting this to a signed delivery adapter still requires exact
post-commit readback after an uncertain acknowledgment. A legacy
delivery stamp alone does not prove that an address was committed.
Any future opt-in policy must be known before the first vote is
delivered and must cover every vote that counts toward the quorum.

## One hundred and seventh local verification pass

For SS-06 and SS-10, the dormant `b4ae3b4` private adapter can deliver
one exact Factory vote through the signed address writer and World
acknowledgment. It reads the vote and its address together in the exact
workspace before signing. A legacy acknowledgment without an address
cannot be upgraded by retry. An addressed retry returns the recorded
acknowledgment without calling the signer or writing again. That is not
a fresh verification of the retained audit bytes.

An uncertain commit is reconciled only by the same exact vote, locator
and delivery timestamp. A known refusal or failed effect guard does not
take the reconciliation path. A taskless Factory vote does not acquire
an unrelated ambient task ID during delivery, so a retry from a new
worker context still uses the same signed body. The ordinary delivery
and undo paths remain unchanged. The private helper delivers one vote,
does not drain a queue, and does not call Factory settlement.

Before native opt-in, the chosen policy needs to be durable before the
first vote is delivered and honored by every delivery caller. Releases
still need a verified address for each qualifying approval and the
separate exact Factory writer. No public feature or upgrade was enabled
on the sample preview.

The `codex/factory-private-signed-delivery` candidate, with tests-only
child `2ae5c67`, passed 254 focused SQLite tests with 13 skips in each
posture. Fifteen new cases exercised real signed native pending votes,
explicit refusal, late guard rollback, lost commit return, no-commit
retry across rollover and ambient worker changes, old delivery without
an address, and no automatic queue drain. Ruff and whitespace checks
passed.

Three cases passed in each configuration on restricted PostgreSQL 16
with forced RLS and a size-eight pool. The fixture lost the return after
a real signed acknowledgment committed. The readback recovered that exact
timestamp and address. After reopening, the same vote made no signer,
effect-guard or acknowledgment call and left the row versions and audit
bytes unchanged. Each private receipt read took one application SELECT
and checkout, plus tenant binding. The uncertain-return case used two
such reads. This does not count the parent, audit or write work, and is
not an end-to-end latency measurement. The fixture was removed.

The installed SQLite fixture recorded a signed native pending vote.
The submitter could not self-approve and a Viewer could not read its
queue entry. In a clean process, the private delivery path made one
signed append and one committed acknowledgment. After a simulated
lost return it confirmed the exact saved receipt with two private reads
total. The next process retried using the original pending vote shape,
used one private read and no signer or write, and kept the same
timestamp, address and one independently verified signed row. Factory
stayed waiting and unenrolled. No agent key, provider, public delivery
change or real publishing was involved. The scratch service was removed
and the shared preview is unchanged.

## One hundred and eighth local verification pass

For SS-06 and SS-10, dormant runtime `116d0b6` reads the locator for
each vote in the same workspace-scoped database snapshot as the Factory
approval. After the database transaction ends, it validates the exact
version and quorum and checks the retained signed audit rows. The check
matches the approval ID, decision identity, status and saved vote time.
The validated decision identity binds the workspace and voter without
comparing the signed display name to a current privacy setting.

It opens only the addressed days, once per day, with the existing
day-reader bounds of 10,000 rows and 16 MiB and an aggregate limit of
eight days. It refuses an incomplete, mismatched or over-limit quorum.
No missing locator is backfilled, and it does not search other days.
This checks retained signed rows, not historical approver roles, the
whole audit archive, or permission to publish. No public Audit read,
approval delivery, schema, release or rollback behavior changed.

The `codex/factory-verified-audit-quorum` candidate, with tests-only
child `663aec4`, passed 306 focused SQLite tests and 13 skips in each
posture. Nineteen new cases covered real distinct votes, same-day and
cross-day grouping, anonymized evidence, mismatches, missing or damaged
segments, restored reads, and vote, row, byte and total-day bounds.
Ruff and whitespace checks passed.

Two cases passed in each configuration on restricted PostgreSQL 16
with forced RLS and a size-eight pool. Two real same-day signed votes
used one file open and one full day scan after the World checkout was
returned. The snapshot used one application SELECT plus tenant binding
and retained the separate raw workspace and encoded vote scope. An
unaddressed legacy delivery still passed the database-only checker but
failed signed verification before file access. Foreign or unbound scope
also refused before file access. Stored rows, revisions, signed bytes
and the waiting Factory version were unchanged. The disposable database
was removed. This measured query and file operations, not latency.

An installed SQLite fixture used native signed submission and two
distinct native reviewers. The pending votes were delivered through
the private adapter to the same Audit day. In a clean process the
verified loader closed its World read and made one two-hash proof call.
It refused while the owned day was unavailable, then returned the
original receipt after the file was restored byte-for-byte. The
independent signature check passed, verification did not write, and the
Factory record remained waiting and unenrolled. No public proof route,
provider, access key or publishing was enabled. The fixture was removed
and the sample preview did not change.

## One hundred and ninth local verification pass

For SS-06 and SS-10, dormant runtime `f75cfa7` adds a private retry
path for already accepted Factory votes. It reads one committed,
bounded workspace snapshot and checks the identity, order and saved
audit addresses of the full set before writing. It refuses a legacy
unaddressed delivery, malformed or duplicate addresses, or an addressed
vote after a still-pending older vote. It does not search for old audit
rows or backfill them. Pending votes are processed by saved occurrence
time and stable vote ID. The exact vote is reread before each append, and
opaque rejection metadata is opened only when delivering its own vote.
If a later vote cannot be delivered, earlier acknowledgments stay
durable. An already acknowledged set is a read-only retry.

The `codex/factory-signed-ordered-drain` candidate, with tests-only
child `cd3f96e`, passed all 13 new SQLite cases in both default and
secure modes. Run `python -m pytest -q tests/new/test_factory_signed_audit_drain.py`
on that branch. The cases include ordered interruption and retry,
legacy and duplicate markers, invalid vote IDs and times, an empty or
wrong-scope read, and a real rejection reason in the signed row.
The full `python -m pytest -q -n 3 --dist loadfile --timeout=90` run
passed with 5,815 tests and 381 skips in each posture. Ruff and
whitespace checks passed.

Five cases passed in each posture on isolated PostgreSQL 16 with
forced row-level security and a size-eight pool. A late guard refusal
rolled back the first acknowledgment after its real database update,
leaving both delivery markers unset and stopping before the second
signature. Retry reused the first signed row and verified both exact
addresses. Foreign or incompatible histories, including a duplicate
physical marker, refused without new signatures or writes. Factory
stayed waiting and the disposable database was removed.

An installed SQLite wheel started cleanly with native signed Operator,
Approver and Viewer sessions. Two independent native reviewers voted
on the exact synthetic card. The Viewer could not read its queue and
the submitter could not self-approve. A guarded run saved only the first
vote's signed row and World acknowledgment, leaving the second pending.
A new process signed and acknowledged only the second and preserved the
first vote's exact bytes, timestamp and address. The signed chain and
exact release receipt verified. A completed read-only retry made no
guard, signer or acknowledgment calls. The Factory version remained
waiting and unenrolled. The fixture was removed. No keys, providers or
shared preview changes were needed.

This confirms recorded delivery for the captured set, not retained
signature proof, quorum approval, or authority to release. No manual
or Copilot surface, approval route, schema or public settlement path
changed. Before activation, a versioned delivery mode needs to be
recorded at request creation and enforced at acknowledgment and at
every settlement entry. The live path must also prevent new votes or
clock skew from sorting a later acceptance before a committed vote.
No Factory workflow was newly marked complete.

## One hundred and tenth local verification pass

For SS-08, runtime `fc834c3` on `codex/settings-platform-schedule-review`
shows when adding a platform would turn the schedule back on for every
enabled platform. It uses the saved schedule rather than an unsubmitted
master switch draft. The server compares the two reviewed switch values
against current settings under the cross-process write lock. It starts
an independent configuration read after acquiring the lock. A conflict
returns the new switch values without saving or writing an audit entry.
The page preserves the draft and asks for a new confirmation. There is
no automatic resend. Deployment locks and the audited save still apply.

The `c687124` test and documentation child adds 19 cases covering
paused and active schedules, stale and incomplete requests, wrong role
or origin, lock and audit failure, and healthy retry. One fixed-build
case checks a committed replacement retaining its old size and
modification time. Existing removal and no-change behavior is preserved.
The full `python -m pytest -q -n 3 --dist loadfile --timeout=90` run
passed with 5,557 tests and 372 skips in each posture. Ruff, JavaScript
syntax and whitespace checks passed.

The installed wheel was verified in signed Chromium, with synthetic
administrators and a Viewer. Desktop and 390-pixel mobile cancellation
sent no save. Copilot opened the exact native platform card and focused
its heading. A second administrator paused the schedule while a narrow
confirmation was open. The stale save returned a conflict and left the
file and signed audit history unchanged. A new confirmation named the
wider effect and succeeded. Adding to an already running schedule did
not change the schedule. The Viewer could not open Settings or save.
Four independently verified signed audit entries and the exact saved
schedule and membership survived a clean app restart. No provider was
contacted. The isolated fixture was removed and the shared sample
preview was unchanged. Copilot did not gain a direct write or local
evidence of live provider activity.

## One hundred and eleventh local verification pass

For SS-08 and SS-12, the local `codex/settings-save-projection-trial`
compares runtime `929c2ef` with the signed Settings candidate at
`c687124`. A newly enabled platform was reviewed while the schedule was
paused. The trial renders just the two setting rows checked under the
write lock. The response still builds the full Settings view once. The
shared row renderer preserves the same values, sources, deployment
locks, effective readers and credential-presence flag.

The instrumented offline pass confirmed three full views became one,
300 setting rows became 102, and 72 variable-presence checks became 26.
Inside the write lock, 200 rows became two and 46 presence checks
became zero. The complete card response and both saved field changes
matched. Both builds produced one independently verified signed Audit
entry and refused a stale confirmation, a Viewer and a foreign origin
without additional writes. Counts include lookups that may not contact
a credential provider. No provider or target-hardware run was used.

The uninstrumented comparison measured complete signed `TestClient`
responses after the same warm-up read, on fresh synthetic installs
with local SQLite and file storage. Twenty baseline-first pairs saved
a paired median of 2.18 ms (5.53%). Twenty candidate-first pairs saved
a negative margin, taking 0.23 ms (0.59%) longer. Process CPU was lower
in both orders, with paired
savings of 1.55 ms and 0.61 ms. Both orders missed the trial's paired
response threshold of 5 ms and 10%. All 80 accepted responses matched
the checked settings and signed audit evidence. There was no server
listener or browser network measurement in this trial.

The `e012cca` tests-only child passed all 17 projection tests in both
test modes. Another 74 focused Settings and review tests passed. The
trial was not adopted as a speed improvement. No candidate browser or
restart check was run and no workflow was newly marked complete. The
fixtures were removed and the sample preview was unchanged. The Round
4 page gates remain separate. Keep attention on the documented
browser burst workload and queue wait, not another Settings projection
without a measured bottleneck.

## One hundred and twelfth local verification pass

For SS-12, the local `codex/home-revocation-snapshot-trial` compares
`20590a7` with the current workflow baseline `5933638`. Home spent at
least 96.7% of the slowest sampled responses waiting for a display slot
in the earlier signed page trace. Home also read its PostgreSQL pause
record separately after the roster and drift read. The candidate
includes the exact pause record in that existing snapshot when drift
is on and projects only the display membership in the paused-agents
section. The regular enforcement, pause, resume and audit paths do not
use this snapshot. It is not shared between requests.

The display decoder uses the existing strict record parser. A known
absent record does not add pauses. A malformed one leaves pause status
unavailable instead of displaying an empty list. If the combined read
cannot be obtained, the existing independent reads remain available.
The file-backed and drift-disabled cases use the previous path.

Twenty-four native signed Operator GETs across both pins and test modes
matched each corresponding main HTML body. The fixture used a restricted
PostgreSQL 16 login, forced row-level security on World approvals, and
workspace-qualified paths for the named records. For the relevant records
the healthy baseline used one three-key SELECT plus one standalone pause
SELECT on two checkouts. The candidate used one four-key SELECT on one
checkout. A committed resume appeared on the next request. Missing,
corrupt and unavailable pause data were distinguished, and a damaged
pause record did not hide the real drift or approval sections. Reasons
and other private pause metadata stayed out of the response. The
disposable database and fixtures were removed. These are counted
database operations, not an HTTP latency result.

The `53b92bf` tests-only child passed ten new cases in both test modes.
Another 93 focused Home, revocation, session and display-policy tests
passed with four skips in each mode. Ruff and whitespace checks passed.

Four opposed local arms each completed 500 signed native HTTP pages on
their original pinned connections. Four app workers used two cores and
four page slots each. PostgreSQL and the load driver each used a separate
core, all under the same shared Cloud CPU cap. Every arm used the same
167/167/166 Home, Outside agents and Approvals mix. No agent or Teams
workload overlapped the pages. The maximum paired driver-offer shift
was 8.45 ms and no shared-quota throttling was recorded.

Worst-route full-response p95 fell from 5.533 to 5.184 seconds in the
first order and from 5.701 to 5.455 in reverse, improvements of 6.31%
and 4.32%. Every route improved in both orders. Home's median slot hold
fell by 13.88 and 10.45 ms, but the slowest Home requests still spent at
least 95.64% of their own time waiting for a slot. The reverse order
missed the predeclared 5% paired improvement rule. The candidate stays
local, with no workflow newly marked complete and no candidate browser
or restart run. The disposable database and app listeners were removed.
The sample preview remains unchanged. This is not browser paint or a
hosted or Round 4 qualification. The reported 5.19-second hosted p95
and the independent-resource checks are still open.

## One hundred and thirteenth local verification pass

For SS-12, the last matched page-only burst used about 10.4–11.0
app CPU-seconds in about five to six seconds with the app pinned to
two cores. The app, database and driver still shared a four-CPU quota.
The local placement diagnostic uses the exact same `20590a7` code,
four native workers, sixteen page slots, database core and driver core
in both arms. It varies only whether the app may also use the spare
fifth visible core. There is no application or deployment change.

The narrower Home source review did not find another duplicate healthy
roster read. Skipping unused execution fields would also skip errors
that currently make the Home section unavailable. The stock burst has
no execution ledger entries to skip. The model register still needs a
separate governed-store read and its full policy checks. No further
Home data change was made.

Four opposed arms completed 2,000 signed native page responses over the
original connections. Actual worker thread affinities and all sixteen
page slots were witnessed. With the third app core, raw worst-page p95
fell from 5.752 to 4.441 seconds in one order and from 5.009 to 4.508
in reverse. Home median slot hold fell by 29.85 and 7.37 ms. The shared
quota stayed at four CPUs, with zero throttled periods in three arms and
two periods totaling 26.41 ms in one three-core arm.

Neither pair met the load-placement check. The largest driver-offer
shift was 74.95 and 62.35 ms against a 50 ms limit. Descriptive analysis
of the same request traces also found that p95 from common release to
ASGI arrival moved from 75.99 to 179.32 ms and from 71.74 to 128.12 ms.
The later arrival tail could change queueing, so the raw response
improvements do not establish a speed gain at matched load. The captures
were not repeated. The disposable database and listeners were removed,
and the sample preview stayed up. Before a placement recommendation,
match the original load release and native arrival distributions on
separate driver capacity. The Azure budgets remain four app CPUs and
two database CPUs in separate services. The hosted 5.19-second result
and the Round 4 gates remain open.

## One hundred and fourteenth local verification pass

For SS-12, a new local driver calibration keeps the exact `20590a7`
runtime, three app cores, PostgreSQL core, driver core and 500 signed
requests in both arms. It stages the originals on their pinned native
connections before a fixed schedule of 20 groups of 25, twelve
milliseconds apart. It does not wait for responses before releasing
a group. A missed cadence refuses the remaining groups instead of
replaying them or catching up in a wider burst.

This is a new paced workload, not a retry of the simultaneous 500 or
211-request mixed test. It measures the planned release, actual driver
offer, native ASGI arrival and complete response separately. An offer
is not a socket write. Match both offer and actual arrival timing in
repeat runs of the same mode before using the shape for any CPU
placement comparison. Preserve the original hosted and Round 4 gates.

Twenty-one socket-free tests passed for the exact schedule, incomplete
and invalid registration, double release, cancellation and a missed
clock window. The real same-mode calibration then completed two fresh
500-page arms on their original native connections. Both exercised all
sixteen page slots. The last groups opened at 228.34 and 229.10 ms.
The largest paired p50 or p95 shift in offer or ASGI arrival was 8.89 ms
across the three routes, within the declared 50 ms limit. The largest
paired route-specific ASGI arrival p95 shift was 2.56 ms. The shared
four-CPU quota was unchanged.

This qualifies the paced driver's repeatability for this local setup,
not app speed and not a comparison of two CPU layouts. No app source,
deployment or preview changed. The disposable database and listeners
were removed. The next local comparison can use the calibrated release
shape for both CPU layouts while still checking actual arrivals. A
direct hosted comparison still needs independent budgets and the
original workloads.

## One hundred and fifteenth local verification pass

For SS-12, the paced CPU-placement comparison keeps the same
`20590a7` app, four native workers, four display slots per worker,
stock signed Operator role and 20 groups of 25 original page requests.
Both layouts use the same shared four-CPU quota with PostgreSQL on
core 2 and the driver on core 3. The app can use cores 0–1 in one
layout and cores 0–1 and 4 in the other. Each pair must match actual
request offers and ASGI arrivals before comparing response times.
Response p95 is measured from the actual offer to the complete body,
separately from the common-release clock and the slot queue.

The comparison stopped in its first three-core arm. The two-core
baseline parked all 500 originals, opened all 20 groups and verified
all 500 complete signed bodies on their original native connections.
Its last group opened at 230.07 ms, and worst-route offer-to-body p95
was 5.00 seconds. The slowest Home requests spent at least 96.35% of
their time waiting for a slot. The three-core arm parked the same
500, opened four groups and finished the 100 responses already sent.
Its fourth group opened at 42.33 ms against a 36 ms target. The next
group was due at 48 ms, but the scheduler refused to release it. The
retained record does not distinguish a late wake from too little
spacing after the previous group. No remaining originals were sent,
neither reverse arm ran, and no paired p95 was produced.

This is a measured placement refusal, not an untimed setup error. It
was not repeated or reported as a speed comparison. The same-mode
calibration remains valid for its own runs, but did not establish
repeatability across app placements on the shared quota. Prioritize
independent driver capacity before another placement comparison. The
disposable database and both listeners were removed, and the sample
preview remained up. No app code or deployment setting changed.

## One hundred and sixteenth local verification pass

For SS-03 and SS-07, Copilot can check the Emergency stop and open the
exact section in Agent controls. It uses the native fresh status read
and the current Agent controls permissions. It shows only the check
result and its scope. A local stop without shared confirmation is not
reported as stopped everywhere. An unreadable or hidden status cannot
produce a result. Incident details stay on their existing authorized
surface. Copilot offers no stop or resume write, and the native review,
role checks, confirmation and audit behavior are unchanged.

On the candidate, a signed user who can view Agent controls can open
**Copilot**, select **Emergency stop**, choose **Check emergency stop**,
and use **Open Emergency stop**. This check makes no change to work.

On installed `2cbaa9e`, signed Chromium on SQLite verified the exact
native heading from Home and from the controls page itself. The
same-page link made a fresh native GET, then focused the heading when
it had been below the viewport. The compact panel fit at 390 pixels.
The Viewer could read authorized status but could not stop or resume
work. Hiding Agent controls removed the option and refused the direct
lookup. A responder canceled both native actions without writing, then
used native confirmation for one Stop and one Resume. Each state
survived a separate clean restart, and the signed Audit chain held
exactly two successful entries. The Copilot requests wrote nothing.

Restricted PostgreSQL 16 passed the same API scenario in both
postures. The fixture covered a real file-only partial stop after a
fixture-induced shared publication failure, a real shared stop and a
clear. Viewer and Responder could read authorized state but not change
it. The MFA Administrator's native actions remained audited. A hidden
page, damaged visibility and an unreadable shared authority produced
no status. The new read neither modified the stop records nor returned
the reason, filesystem path, actor or audit headers. Both disposable
fixtures were removed, and no provider or shared preview was touched.

The `3ec699e` tests-only child covers 28 new Python cases per posture
and seven new controller cases. Four older page visibility fixtures
now hide Agent controls when testing the single-type or hidden
Copilot. Each passed in both postures. The combined Node suite passed
all 24 cases. Ruff, JavaScript syntax and whitespace checks passed.
The complete suite reported 5,567 passes and 372 skips in each
posture. Run `python -m pytest -q -n 3 --dist loadfile --timeout=90`
from the candidate with `MAVERICK_TEST_SECURE_DEFAULT` set to 0 and 1.

For SS-07, **P1 · Keep the stopped badge readable in glass mode**.
The signed 390-pixel screenshot showed the native top badge's dark
text against dark glass while stopped. The standard glass rule replaces
the stop fill but leaves the danger foreground. Keep the stop colors
paired and preserve neutral glass for normal controls. Verify readable
stopped, clear and unavailable states across the supplied themes, mobile
widths, and reduced transparency and motion preferences. Preserve the
native confirmation, permissions and Audit checks. This is an open
presentation issue in the prior runtime, not a change to stop authority.

## One hundred and seventeenth local verification pass

For SS-07, the CSS-only candidate `3c80f0f` keeps the danger fill and
text paired on the native **STOPPED** badge, including in Glass and
reduced transparency. Reduced motion stops the badge dot from pulsing.
Clear and unavailable states still have neutral treatment. The change
does not affect authority, Copilot logic, confirmation or saved data.

The static cascade check and 12 focused native halt cases passed.
Signed Chromium on the fresh installed candidate checked 96 cases
against 96 matching cases with the exact prior stylesheet. Each theme
ran with and without Glass at desktop and 390 pixels, with standard
preferences and browser-emulated reduced motion and transparency.
All 32 candidate stopped states retained an opaque danger fill, and
the four computed text contrast ratios were 7.57:1 dark, 6.44:1 light,
9.85:1 solarized and 6.52:1 high contrast. All 64 clear and unavailable
checks matched their prior style and accessibility signatures. The
fixture exercised real local stop and clear and a simulated status 503.
The browser confirmed reduced transparency emulation, not a native OS
setting. The release did not add any persistence behavior, and the
same signed stop and resume survived restart on the unchanged runtime
in the previous pass. The candidate test build `32f4324` has the same
runtime and assets as the visual proof. The complete suite reported
5,567 passes and 372 skips in each posture on that build. Ruff and
whitespace checks passed. The scratch server was removed and the
sample preview remained unchanged.

For SS-07, **P1 · Open the signed receipt for an ended isolation**.
In the prior runtime, native **End isolation** and its Copilot
equivalent report that the change was recorded, but neither Audit
surface opens the exact release receipt. An eligible auditor should be
able to open one signed
**Isolation ended** entry for a completed individual reviewed release,
in both the native list and the Copilot exact-entry finder. Keep the
receipt historical, including after a new isolation of the same
agent. Do not add exact receipts for refused, scheduled, fleet,
legacy or untrusted entries. Acceptance requires refusal, cancellation
and retry tests, signed Admin, Auditor and Viewer walkthroughs, and the
same signed lookup after startup and restart. The release itself is
already covered separately and must not change.

## One hundred and eighteenth local verification pass

For SS-07, candidate `ae1d70c` links the signed **Isolation ended**
receipt from native Audit and the Copilot **Audit entry** finder. The
existing successful control-plane audit event gets a fixed marker
only after the individual reviewed release applies. Scheduled checks,
Fleet actions, legacy rows and refused releases do not gain an exact
release link. The same native and Copilot release controls, deployment
signing setting and audit permission still apply.

The exact receipt shows the outside-agent ID, the recording time and
the past event. It does not show private fields or a current working
state. The native and Copilot reads authenticate the selected row
without doing a whole-day chain check. **Check this entry** remains
the separate native action for that check.

Signed desktop Chromium on the clean installed release recorded one
native and one Copilot reviewed release for two same-description agents.
Each created a distinct signed receipt. Audit and the auditor's pasted
Copilot locator opened the same native entry with no actor, reason or
raw fields. Cancel sent no write. A genuine newer containment caused
the stale review to return 409 without a release receipt. Viewer
access was refused and the Audit entry selector was absent. A later
isolation and a fresh CLI restart preserved both old signed rows
byte-for-byte. Both explicit chain checks and independent chain
verification passed. The scratch app and fixture were removed.

Restricted PostgreSQL 16 passed one signed scenario in each test
posture on the exact candidate. A native Admin release produced one
signed receipt. Auditor native Audit and Copilot returned the same
canonical row before and after a newer protected isolation. A Viewer
and a hidden Auditor could not read the row. An old review was refused
and did not lift the newer protection. The neighboring enrollment,
authority records and audit bytes did not change on reads. The
disposable fixtures were removed.

The tests-only child `9626785` reported 5,595 passes and 380 skips
in each full-suite posture. The added cases cover source selection,
unsuccessful effects, supported signature and policy refusals, and
read retry without writes. Run `python -m pytest -q -n 3 --dist loadfile
--timeout=90` with `MAVERICK_TEST_SECURE_DEFAULT` set to 0 and 1.
Ruff, JavaScript syntax and whitespace checks passed. The port 3000
sample preview remained ready on its existing build.

For SS-12, **P1 · Establish a comparable hosted latency result**.
The benchmark checks request counts and thresholds, but its current
report does not prove the release identity, listener setup, arrival
schedule or driver isolation. Do not label another shared-quota run a
hosted improvement. Recover the retained result and its run manifest,
then capture the same facts for an authorized repeat with independent
app, PostgreSQL and driver budgets. Compare the matched historical
mixed HTTP workload separately from browser paint and the three
Round 4 gates. This pass did not contact the hosted runner or change a
performance setting. [Historical benchmark run](https://github.com/Daybreak-AI-Labs/MVW-Second-Shift/actions/runs/45883132124/job/140127136028)

## One hundred and nineteenth local verification pass

For SS-12, the local benchmark candidate `75d5dbc` adds
`--evidence-output`. It saves separate JSON bound to the exact timing
report bytes. It records the observed immutable local image ID, selected
mounted source fingerprints before and after the run, the requested
workload, and visible driver affinity and cgroup controls. Existing
timing fields, code paths under load, threshold logic and default CLI
output are unchanged. A missing optional observation stays unknown.
An evidence collection or save error does not change the benchmark's
result or print the underlying diagnostic. The operator guide explains
how to pair the files.

The sidecar does not prove the workers imported those bytes, actual
arrival timing, browser paint, independently reserved resources or
PostgreSQL resource limits. It can identify missing or changed inputs
without labeling the latest run as a faster release. No hosted artifact
was fetched and no release target was rerun.

An owned network-isolated Docker probe observed the exact cached image
ID. It requested one CPU and 1 GiB but saw the shared four CPUs and
16 GiB. The stock startup guard refused these controls without
producing a startup payload in a separate network-isolated probe.
Both owned probes were removed. A separate clean native loopback
start on the exact candidate observed both workers ready. Three signed
pages, the five steps of one synthetic live run and a local Teams card
completed without errors or retries. The fixture also checked anonymous
Approvals refusal and removed the app, database and test login. A
separate local observation bound the report to the 334-file source
fingerprint and driver controls. This smoke did not produce an official
Docker comparison. The sample preview stayed unchanged.

The tests-only child `36982ea` passed 100 focused cases with two skips
and 5,618 full-suite cases with 380 skips in each posture. The focused
cases verify report hash binding, unchanged legacy output, missing and
changed provenance, output collisions, and evidence faults that leave
the normal benchmark decision intact. Ruff and whitespace checks passed.

For SS-08, **P1 · Confirm what resumes when enabling a platform**.
When the shared check schedule is paused, the prior Settings dialog
describes the selected platform while saving it also starts the shared
schedule. Reintegrate the narrow reviewed-change candidate
`fc834c3` and its tests `c687124` on the current product, without the
separate measured-miss projection. Show the wider effect before saving
and refuse a review if another administrator changes the saved switches.
Verify two signed administrators, cancellation and a fresh retry,
Viewer and locked-state refusals, the existing Copilot link to the same
native card, and saved settings after restart. No live provider access
or new Copilot write is needed. See the
[combined candidate verification](#one-hundred-and-twentieth-local-verification-pass).

## One hundred and twentieth local verification pass

For SS-08, the previous platform review and its tests were integrated
on the current product without the measured-miss save projection. The
`ff0d20c` candidate names every affected platform when saving a new
platform would resume a paused schedule. It checks the selected card
and shared switch plus the complete known saved roster under the same
strict lock. An unrecognized or unreadable roster cannot authorize
this wider effect. When the schedule is already running, an unrelated
platform-list edit does not change the reviewed effect of the addition.

A refused stale review returns the current safe snapshot without a
save or audit write. The page preserves drafts and requires a fresh
confirmation. If the write may already have landed, it reports
uncertainty and blocks another save on that card until Settings is
reloaded. Copilot still opens the exact native card without adding an
in-panel write.

Signed Chromium on the exact installed candidate verified named scope
and cancellation on desktop and at 390 pixels. A second administrator
paused the schedule while a narrow review was open, then removed a
different enabled platform during a wider review. Both stale saves
returned 409 and changed neither the Settings file nor Audit. The
next review omitted the removed platform and saved the revised scope.
An active addition left the master switch unchanged. Signed Copilot
links focused the exact native cards. Viewer access was refused.
Five verified signed events and the saved state survived a clean
restart. A separate locked start refused a signed administrator's
save and showed the disabled control. No provider or shared preview
was touched.

Restricted PostgreSQL 16 passed the signed scenario in both postures.
A different removal while the master and target switches stayed the
same gave a 409 with no change to file identity or bytes, named
database records or audit history. The fresh review resumed only its
named platforms. Signed audit verification passed. Viewer and foreign
origin, lock and audit refusal also left state intact. Settings remains
file-backed in this deployment, not a PostgreSQL row. The disposable
fixtures were removed.

The `d689f9a` tests-only child passed 5,652 tests with 380 skips in
each posture. Four Node cases verified cancellation, mandatory
re-review, no retry after an unconfirmed write, and refusal of a
misleading success response. An injected directory-sync failure
after file replacement exercised the server's uncertain response.
Ruff, JavaScript syntax and whitespace checks passed. The shared
sample preview remained ready on its existing build.

For SS-05, **P1 · Preserve an agent's saved approval threshold on
unrelated edits**. The prior edit path reused the Add agent form.
It sent a blank threshold even when the administrator had not changed
it, and the server interpreted blank as removing the agent-specific rule.
The review should distinguish keeping the exact saved rule from using
the organization rule or choosing a new threshold. Keep creation and
the existing guarded save unchanged. Verify two similar enrollments,
an unrelated edit, an explicit reset, cancellation and stale refusal,
Viewer denial, and the same stored settings after restart. The existing
Copilot scorecard link can open the exact target without adding an
in-panel write. See the
[combined candidate verification](#one-hundred-and-twenty-first-local-verification-pass).

## One hundred and twenty-first local verification pass

For SS-05, candidate `9424496` adds an edit-only approval choice to
the guarded native review. **Keep current** is the default and
preserves the saved threshold even when a starter fills other
limits. **Use organization rules** removes only this agent's saved
override. The organization can still require earlier approval. The
review shows the exact agent and the current and proposed
threshold. It refuses an unreadable saved value.

The same private permission, workspace and confirmation path still
apply. The edit revision now includes the saved threshold. An
administrator's update during another open review makes the older
one stale, even if the enrollment identity and platform did not
change. Apply checks the saved result before showing success.
Returning to review starts a fresh keep choice instead of
reusing a desired threshold from a previous agent. Fresh creation
and discovery keep their starter defaults. Copilot still opens the
exact native scorecard without an added write.

On the exact signed installed build, Chromium confirmed that Back
sent no write and an unrelated department edit preserved the low
threshold. A same-ID replacement and a separate same-generation
threshold edit each returned 409 with no change to the target
or audit trail from the stale request. A fresh explicit reset
removed only the intended override. Its same-description neighbor
kept its high threshold. Renaming a draft to a new ID after selecting
the Finance or HR starter kept its medium threshold in the native
review, request and persisted new record. Both exact Copilot links,
Viewer refusals, signed audit verification and a clean restart were
checked. No provider was contacted and the shared sample was unchanged.

Restricted PostgreSQL 16 passed the signed scenario in both postures
on the same revision. The same-generation stale review and denied
edits changed no authority rows or audit bytes. Keep, the deliberate
reset, and the unchanged neighbor held after reconnecting. The
disposable fixtures were removed.

The complete suite on `9424496` reported 5,660 passes and 382 skips
in each posture. Focused coverage included signed stale same-generation
review, explicit null with a starter, a deliberate reset, unusable
saved values and denied reads. Ruff, JavaScript syntax and whitespace
checks passed. The sample preview remained ready on its existing build.

For SS-05, **P1 · Keep unrelated fields when editing an enrolled
agent**. The review still starts with some creation defaults for
other fields, such as the risk ceiling and owner. Preserve the saved
settings on unrelated edits and require an explicit choice for each
supported change. Verify the exact before-and-after values, same-name
neighbors, stale review, denied roles and persistence using the
existing native save. This pass did not change any of those fields'
edit semantics. The risk ceiling was verified on the next combined
candidate. Handle owner email and directory identity as one separate
field. See the [owner review](#one-hundred-and-twenty-third-local-verification-pass).

## One hundred and twenty-second local verification pass

For SS-05, candidate `75bae6d` separates the saved risk ceiling from
creation and starter defaults. The exact edit review shows current
and proposed ceiling values, separately from the approval threshold.
**Keep current** preserves the existing ceiling, including when a
starter fills other limits. An administrator can choose a supported
new risk level explicitly. This did not add an option to clear the
ceiling or change the existing authorization rules.

The private edit revision includes the effective saved ceiling as
well as the previously bound approval threshold and enrollment
identity. The save rechecks the revision under the same installation
lock used by native **Limit**. A prior **Limit** makes a previously
opened review stale before a settings or audit write. The exact
review refuses ambiguous managed trust and does not substitute
unknown data for “no limit.” Its saved response is checked against
the exact record and requested risk ceiling and approval threshold.
Copilot still opens the native scorecard without gaining a write.

Signed Chromium on the clean installed candidate verified the exact
native card, both review controls at 390 pixels, and Back without a
write. A starter with a different default left the saved High ceiling
unchanged on a department edit. A responder narrowed it to Medium in
native **Limit**. The administrator's open review was refused without
an additional write or audit entry. The next explicit reduction to
Low changed only the reviewed ceiling. The approval threshold and
same-description neighbor stayed unchanged. Creation after a draft
rename still applied the starter's Medium ceiling and approval
threshold. Viewer and hidden-page edits were refused. Verified audit
and all three records survived a fresh restart. The disposable
fixture was removed and no provider was contacted.

Restricted PostgreSQL 16 passed the signed scenario in both postures
on the same revision. The stale request did not change physical
authority records or audit bytes. Keep, fresh reviewed change and
the unaffected neighbor survived reconnecting, with the signed audit
chain intact. The owned fixture and private credentials were removed.

The tests-only child `e1c8dfd` reported 5,669 passes and 383 skips
in each full-suite posture. Focused cases cover canonical risk
readback, kept values with a starter, same-name agents, a signed
newer **Limit**, and refusal of ambiguous or unreadable storage.
Ruff, JavaScript syntax and whitespace checks passed. The sample
preview remained ready on its existing build.

## One hundred and twenty-third local verification pass

For SS-05, candidate `19d9cc0` uses **Keep current owner** by default
when editing an exact enrolled agent. The guarded save leaves both
saved owner fields intact when the request omits them. **Change owner**
and **Remove owner** remain explicit choices on the existing native
path. The review explains when a typed email would remove the
directory link. Creation and discovery keep their original owner
controls and request shapes.

The private revision binds the owner pair before saving. A valid later
assignment requires fresh review, even if the user-facing email did
not change. A malformed linked identity is refused without falling
back to an email-only owner. The exact review and receipt expose only
the safe owner summary, not a raw directory identifier or legacy
label. Existing authorization, owned-agent matching and Copilot
scope remain unchanged.

Signed Chromium on the exact installed revision verified Keep during
a department edit, warnings for an email-only change to a linked
owner, and cancellation of both change and removal. A second
administrator changed only the linked identity. The older review
returned 409 with no change to the owner pair or audit bytes.
The exact owner links in My agents and Copilot followed the saved
assignment before and after that authorized change. A same-name
neighbor was unchanged. After a cold restart, both records and the
signed Audit chain verified. Linked identity in these tests came
from verified synthetic OIDC bearer claims. The administrator used
the existing signed browser session. No provider or shared preview
was touched.

Restricted PostgreSQL 16 passed a signed scenario in each test posture.
The exact owner pair, same-generation stale refusal, unchanged
neighbor, owned access and signed audit survived clean database
reconnection. Those ownership reads also used verified synthetic
bearer claims. The disposable fixtures were removed.

The tests-only child `2e50f5a` reported 5,682 passes and 384 skips
in each full-suite posture. The new coverage includes signed stale
owner review, unchanged ownership under a metadata edit, safe
summaries for historical records, invalid linked records, and
ordinary enrollment compatibility. Ruff, JavaScript syntax and
whitespace checks passed. The sample preview remained ready on
its existing build.

For SS-09, **P1 · Carry verified directory identity through browser
sign-in**. The owner-preservation pass did not change sign-in or verify
directory ownership through a cookie. The next pass did so through the
real sign-in callback and existing signed sessions, with the email-only
path preserved. [Verification](#one-hundred-and-twenty-fourth-local-verification-pass).

## One hundred and twenty-fourth local verification pass

For SS-09, candidate `857323d` fixes ordinary browser sign-in for linked
owners. Two distinct directory users sharing the same verified email
now see only their own linked cards in **My agents** and the matching
**Agent I own** Copilot lookup. A directory ID can identify an owner even
when the email claim is absent. The existing fallback still uses verified
email where either side lacks a directory ID. There is no change to
broad role permissions, Copilot writes, or bearer and proxy behavior.
Existing sessions pick up the new identity on the next sign-in.

The proof comes from the signed, nonce-bound ID token for the configured
public-cloud tenant-specific Entra v2 issuer and audience. The browser
cookie only supplies a typed ownership identity with a current native
provider session and a compatible owner directory tenant. A mismatched,
unreadable, or non-GUID separately configured directory tenant withholds
the ID without changing the sign-in or verified-email fallback. There
are no new network calls, storage requirements, or public directory ID fields.
[Administrator notes](sign-in-roles.md#directory-linked-ownership-in-my-agents).

A clean wheel install and real Chromium login callback passed with three
synthetic OIDC cookies, two distinct directory users with the same email
and one separately email-owned record. Both My agents and exact Copilot
navigated only to the expected records. The same cookies and records
survived cold startup. Ending one session in the native registry denied
its native and Copilot reads through a second startup, with the other
two still working. The SQLite audit chain verified. Restricted PostgreSQL
16 passed both postures with the same sign-in and ownership behavior,
including exact revocation across real reconnects and unchanged stored
records. PostgreSQL verification used the API without a browser or OS
restart. No live Entra or Graph provider was contacted. The existing
sample preview remained on its previous build.

The tests-only child is `d1c98e5`. The focused tests exercise the real
signature and nonce verification, required MFA, malformed claims,
current issuer and audience changes, independent directory config,
and revoked or expired ownership reads. After expiry, both paths deny
access until a fresh sign-in. The full suite reported 5,704 passes and
384 skips in each secure-default posture with
`python -m pytest -q -n 3 --dist loadfile --timeout=90` and
`MAVERICK_TEST_SECURE_DEFAULT` set to `0` and `1`. Ruff and whitespace
checks passed.
[Sign-in tests](../tests/dashboard/test_oidc_login.py) ·
[Native and Copilot ownership tests](../tests/new/test_workspace_copilot_owned_agents.py).

For SS-05, **P1 · Keep the saved department on unrelated enrollment edits**.
The baseline cleared the saved department during an unrelated guarded edit.
It also accepted an open review after a second administrator changed only
the department. [Verification](#one-hundred-and-twenty-fifth-local-verification-pass).

## One hundred and twenty-fifth local verification pass

For SS-05, candidate `d1bd6ee` makes **Keep current department** the default
when editing an enrolled agent. Changing or removing it requires an
explicit selection. The native review shows the exact agent ID and the
current and proposed department. Keeping it preserves the exact saved scope
without rewriting a prior unset, blank, or hidden legacy value.

New reviews bind the current department with the existing actor, workspace,
enrollment, policy, and owner checks. A stale review is refused before
touching the roster, trust, or audit. Reviews left open before this build
must be reopened before saving. A successful guarded save reports the
effective department. The enrollment audit records a safe saved department
and does not repeat a hidden legacy label. New approvals retain the saved
department as their scope, and a later deliberate change or removal does
not rewrite existing approvals. There are no new permissions, provider
calls, or Copilot enrollment writes. New and direct enrollment retain their
existing behavior. [Native wizard](../maverick_dashboard/static/second-shift-outside-agents.js) ·
[Enrollment writer](../maverick/external_agents.py) ·
[Administrator guide](connect-an-agent.md#the-guided-path).

The installed signed Chromium walkthrough checked default Keep on a
description-only edit, Back without a write, competing administrators,
stale refusal with unchanged audit, a fresh review, and explicit Remove.
Copilot opened the exact read-only scorecards for two agents with the
same label. The Viewer could read but not edit, and the same-label neighbor
was unchanged. A cold restart preserved the cleared department, neighbor,
and signed audit. The owner, risk ceiling, and approval threshold remained
unchanged. The shared sample preview stayed on its prior build.

Restricted PostgreSQL 16 passed in both postures. Keeping and changing
the department recorded the correct saved value in signed Audit. A stale
review left the roster, trust and audit unchanged. Three local Screen
requests produced the old, new, and empty approval scopes as intended.
Earlier approvals, current enrollment, and signed Audit verified after
reconnecting to the database. PostgreSQL verification used the native API
without launching a browser or restarting an app process. No agent action
or provider call ran.

The tests-only child is `b990dfe`. Focused Python and JavaScript tests
cover omission versus explicit removal, padded and hidden legacy labels,
unreadable or rejected data, stale reviews, and uncertain responses that
must not confirm or silently repeat an edit. The full suite reported 5,718
passes and 384 skips in each secure-default posture with
`python -m pytest -q -n 3 --dist loadfile --timeout=90` and
`MAVERICK_TEST_SECURE_DEFAULT` set to `0` and `1`. Full-repository Ruff, Node
syntax and whitespace checks passed.
[Core and API tests](../tests/new/test_discovery_enrollment_recovery.py) ·
[Native review tests](../tests/new/test_enrollment_approval_review_page.py).

For SS-09 and SS-12, **P1 · Measure repeated model reads in My agents**.
Build the visible model summaries for an owner with several agents without
rereading the full saved model register for every card. Count the native
reads with zero, one, and twelve owned cards. If material, compare a
private, bounded read scoped to just that response. Preserve visible names,
counts, and unavailable states, including misses, stale assignments and
permission denials. Time full signed native responses in both run orders on
the same local SQLite and restricted PostgreSQL fixtures. Require a
repeatable p95 improvement for twelve cards with no material regression for
one. Verify the native page and existing exact Copilot link across restart.
The Copilot lookup already skips model summaries and should remain unchanged.
The candidate reduces repeated reads and improves twelve-card latency. The
comparison gate is still open and the sample preview was not updated. This
does not replace the Round 4 gates.
[Verification](#one-hundred-and-twenty-sixth-local-verification-pass) ·
[Owner views](../maverick/agent_owners.py) ·
[Model register](../maverick/model_register.py).

## One hundred and twenty-sixth local verification pass

For SS-09 and SS-12, baseline `d1bd6ee` listed the governed model register
once per card on **My agents**. In the first signed regression, two visible
owned cards caused two listings. Candidate `d205af9` reads the bounded
register once inside that response after selecting the owner's cards. It
uses the same workspace-bound store and per-agent rules for current links
and open findings. Zero cards still read no model records. The single-card
path, weekly summaries, and exact Copilot lookup keep their existing reads.
This is not a cross-request cache or a joint transaction with the roster.

In the signed SQLite native HTTP comparison, the physical model listings
for 0, 1 and 12 cards went from 0, 1 and 12 to 0, 1 and 1. Each listing
read the same 40 saved model records. Inputs, signed users and normalized
page bodies matched across 384 measured documents from four clean starts,
with the original and candidate run in both orders. The twelve-card p95
fell from 299.6 to 62.4 ms in one order and from 391.6 to 76.1 ms in the
other. Two sparse checks missed the predeclared bound. One card went from
46.6 to 53.4 ms in the first order, and zero cards went from 19.8 to 25.2 ms
in the reverse order despite neither build listing models for zero cards.
The sparse gate did not pass. The large-card result is not evidence that
response times stayed within the bound for every owner.

In restricted PostgreSQL 16 with forced row-level security, the actual model
SELECT and pool checkout counts both fell from 0, 1 and 12 to 0, 1 and 1.
The signed full-page responses matched after normalization. On the native
HTTP comparison, twelve-card p95 went from 446.8 to 272.8 ms and from 399.9
to 328.3 ms in the two orders. The second gain was 17.9%, below the local
20% comparison target. The zero-card checks missed the sparse bound in both
orders, and the one-card check missed it in the reverse order. The first
baseline process had one extra untimed fingerprint request per role before
the same four warmups. Keep the local comparison gate open. These were local
single-page tests, not the hosted mixed workload or Round 4 speed gates.

A separate SQLite calibration kept the baseline code unchanged for all four
starts and measured 256 signed zero- and one-card responses. One-card p95
still moved by +16.1 and +16.7 ms while both medians fell slightly, and a
zero-card p95 moved by +10.0 ms in one order. No shared CPU quota throttling
was observed in the sampled cells. This setup can produce sparse tail
shifts without a code change. That does not establish the cause of the
original comparison misses or waive those misses. For the next pass, size
the sparse-tail variation separately before making a rollout decision.

An installed Chromium build exercised four Viewer identities through the
real local sign-in callback with an offline synthetic provider. It showed
the exact open model counts and names for two linked identities sharing an
email, an email-only owner, and a person with no owned cards. Acknowledged
and unrelated findings were absent. Copilot opened the exact permitted
cards, and refused a neighbor just as it refused a missing ID. A cold
process restart kept the original signed sessions, unchanged saved model
records, and the valid signed audit chain. This verified functionality and
persistence, not browser-paint timing. The shared sample stayed unchanged.

The tests-only child `20050c6` checks current and historical assignments,
open and acknowledged findings, exact same-label and same-email ownership,
no unnecessary sparse reads, and the unchanged exact Copilot link. A
register outage shows **Could not be read** for the affected Model sections
and the next request can recover. A malformed finding on one model does
not hide a different agent's readable findings. The full suite reported
5,722 passes and 384 skips in each secure-default posture with
`python -m pytest -q -n 3 --dist loadfile --timeout=90` and
`MAVERICK_TEST_SECURE_DEFAULT` set to `0` and `1`. Full-repository Ruff
and whitespace checks passed. [Signed page tests](../tests/new/test_my_agents_page.py).

For SS-09 and SS-12, **P1 · Profile the two enrollment reads on one owned
card**. Source review found two strict enrollment sidecar reads after
ownership selection, one for the agent's drift and one for its saved
platform status. Count those separately from the authority read and compare
sharing just the display reads inside one native response. Keep ownership
and exact Copilot unchanged. Verify model and platform facts, stale and
replaced enrollment behavior, independent unavailable states, and cold
restart. Keep the earlier same-build sparse control separate from the
comparison. [Verification](#one-hundred-and-twenty-seventh-local-verification-pass) ·
[Owner card](../maverick/agent_owners.py) ·
[Drift readers](../maverick/agent_drift.py) ·
[Platform reader](../maverick/agent_watch.py).

## One hundred and twenty-seventh local verification pass

For SS-09 and SS-12, baseline `d205af9` already reads the model register
once for a multi-card **My agents** page. Candidate `d297b42` removes a
different repeat. After selecting owned cards through the original strict
roster path, the native page shares one successful strict enrollment read
across its Drift and Platform sections. It does not reuse the ownership
read, share across requests, or cache failures. If Drift cannot load that
record, Platform can independently retry. Distinct Drift and Platform saved
record failures remain local to their section. Their enrollment timestamp
and exact platform-reference checks are unchanged. This does not change the
weekly note, exact Copilot lookup, or permissions.

The signed SQLite comparison measured 384 full native responses across
four starts. All 0-, 1-, and 12-card outputs matched, including linked and
unlinked platform facts and exact Copilot denials. Actual enrollment file
reads were 1, 3, and 25 on the baseline and 1, 2, and 2 on the candidate.
The twelve-card p95 fell from 74.6 to 56.7 ms and from 63.3 to 53.9 ms in
the two orders. The second improvement missed the 20% and 10 ms minimum.
The zero-card checks met their bound, but one-card p95 went from 43.7 to
60.7 ms and from 41.9 to 47.6 ms. Both missed the 5 ms bound. The
comparison gate did not pass. Outputs, session rows, and saved data were
unchanged in the timing runs.

On restricted PostgreSQL 16, actual enrollment SELECTs and pool checkouts
fell by the same amounts. The joined trust and enrollment ownership read
stayed at one. For 0, 1 and 12 cards, the separate enrollment SELECTs fell
from 0, 2 and 24 to 0, 1 and 1. Drift and linked Watch record reads were
unchanged. The two twelve-card native p95 pairs were 310.1 to 278.5 ms and
260.4 to 269.8 ms. All sparse checks met their bound, but neither pair
met the twelve-card improvement gate. The signed pages, linked facts, exact
Copilot links and saved state matched. There were no provider calls or
observed shared CPU throttling periods in the timing blocks. This does not
establish the cause of the differences. The sample preview was not updated.

A separate same-build SQLite run used the linked fixture and 256 signed
zero- and one-card responses across four clean starts. Identical one-card
code moved from 74.0 to 46.1 ms and from 68.4 to 103.4 ms at p95, while
medians changed by at most 2.7 ms. Zero-card p95 stayed within 5 ms. No CPU
quota throttling was observed. The sparse p95 bound is not reproducible
in this fixture at this sample size. The separate control did not retime,
replace or waive either earlier A/B gate miss.

The installed Chromium wheel passed signed Viewer checks across a cold
process restart, with two, one, one, and zero owned cards for four identities.
Drift, Platform and Models displayed the right records. A signed administrator
reviewed and saved an exact platform relink. The next Viewer request and the
restart kept the owner and ignored the saved platform check for the old
reference. The saved Watch, Drift and Model records were unchanged. Copilot
opened exact owned cards and refused a neighbor the same way as a missing ID.
The signed audit chain verified with exactly one relink. No real provider
or Viewer write was used. This was a functional test, not browser timing.

The tests-only child `59e1634` covers zero, one and multiple cards, one
successful read after authority selection, a transient read that can be
retried by the other section, independent saved Drift and Platform errors,
stale links and replaced enrollments, and unchanged weekly and Copilot
paths. The full suite reported 5,730 passes and 384 skips in each
secure-default posture with `python -m pytest -q -n 3 --dist loadfile --timeout=90`
and `MAVERICK_TEST_SECURE_DEFAULT` set to `0` and `1`. Full-repository Ruff
and whitespace checks passed.
[Signed page tests](../tests/new/test_my_agents_page.py).

For SS-09 and SS-12, **P1 · Remove unused reads from the empty My agents
page**. The empty page does not render the weekly note status, but the
baseline handler dispatched it after loading the owned list. Preserve the
same empty-state HTML, verified role checks, real one-card weekly note
status and exact Copilot behavior. This change is independent of promoting
the enrollment snapshot. Do not infer recovery of the prior hosted result
from this route alone.
[Verification](#one-hundred-and-twenty-eighth-local-verification-pass) ·
[Page handler](../maverick_dashboard/my_agents_page.py) ·
[Empty page template](../maverick_dashboard/templates/my_agents.html).

## One hundred and twenty-eighth local verification pass

For SS-09 and SS-12, candidate `e1b4210` skips the weekly-note status check
only when a successful strict ownership lookup returns no cards. It removes
the thread-pool dispatch and the note configuration and readiness checks
from that response. The empty-state copy already omitted the note. People
with cards still see the same note at the same permission level. There is
no change to note scheduling or delivery, ownership authority, private
response headers, unreadable-roster handling, or exact Copilot navigation.

The baseline failed the signed no-owned-cards case because it called the
note status once for a same-email user with a different directory ID, even
though the page properly hid the card. Tests-only child `118c2aa` verifies
the candidate makes zero status calls on that route and one on the original
owner's one-card page, where the note schedule still renders. The full suite
reported 5,732 passes and 384 skips in each secure-default posture with
`python -m pytest -q -n 3 --dist loadfile --timeout=90` and
`MAVERICK_TEST_SECURE_DEFAULT` set to `0` and `1`. Full-repository Ruff
and whitespace checks passed. [Signed page tests](../tests/new/test_my_agents_page.py).

SQLite completed 768 signed native full-page requests across four starts,
with 96 measured responses per role per start and the role order reversed
in the second pair. The real note status calls fell from one to zero for
the empty page and stayed at one for a populated page. Normalized response
bodies and saved state matched. The two empty-page p95 pairs were 16.7 to
66.7 ms and 13.9 to 13.9 ms, while the median changed by +1.5 and −0.5 ms.
The unchanged one-card path nevertheless improved at p95 by 14.5 and 2.7 ms
in the two comparisons. The two baseline starts, with different role order,
also differed at p95. Six empty responses in the first candidate start
exceeded 50 ms, versus none in the other empty-page starts. These
measurements do not establish a repeatable SQLite latency improvement or
isolate a cause for the tail. No timing was discarded. This is not the
hosted mixed workload or the Round 4 speed gate.

Restricted PostgreSQL 16 also completed 768 full signed responses.
The real note-status dispatches fell from one to zero on empty pages and
stayed at one on populated pages. An active saved schedule still rendered.
The joined authority, enrollment display, Drift and Watch SQL and pool
checkouts were unchanged. There were no delivery, ledger, business or
session changes. Empty-page p95 went from 46.2 to 44.8 ms and from 50.7 to
41.0 ms. The median rose in the first order and fell in the second, and
the unchanged one-card path moved by −26.7 and +41.4 ms at p95. The physical
evidence shows less work for the empty page, not a reliable speedup across
backends. The shared preview was not updated.

An installed Chromium build used the actual local sign-in callback with a
synthetic provider and two signed Viewer sessions. The same-email different-ID
Viewer saw no cards or note and no status calls, even with a copied card
fragment. The owner saw one card and the configured Thursday 13:00 UTC note
with one status call. Copilot opened the owner's exact card and gave the same
private refusal for the nonowned and missing IDs. Original cookies, matching
views, enrollment and configuration bytes, and the signed audit chain all
verified after a cold start. No email delivery, browser write or real
provider ran. This was functional verification, not browser timing.

For SS-09 and SS-12, **P1 · Profile pending requests on populated My agents
pages**. The page creates a World instance and reads the workspace's pending
approvals before showing each owner's counts. Source review found that the
PostgreSQL open runs current backend, login, migration, and row-policy
checks before the pending query. Separate those phases from the scoped
query, pool checkout and decoding in a signed 0-, 1- and 12-card fixture.
If initialization is material, preserve the current backend config,
tenant, encryption, and availability checks in any alternative. The
dashboard's existing instance cache does not by itself prove that parity.
Keep the approval read fresh and the unavailable state for corrupt records.
Check exact owned counts, inaccessible and unrelated requests, Copilot
navigation, and restart. Do not replace the decoded read with a raw count
that misses record errors.
[Profile](#one-hundred-and-twenty-ninth-local-verification-pass) ·
[Owned cards](../maverick/agent_owners.py) ·
[Dashboard storage](../maverick_dashboard/_shared.py).

## One hundred and twenty-ninth local verification pass

This pass profiles unchanged local runtime `e1b4210` for SS-09 and SS-12.
Empty **My agents** pages do not open the approval store. The populated
page opens a World and reads pending approvals once, then counts records
with the external-agent provenance and the exact owned agent requester.
With PostgreSQL, the open creates a connection or pool and checks login,
schema and row policies before it reads the pending approvals. This pass
does not change initialization, query scope, approval decoding, role checks,
or the shared preview.

Four signed targeted tests passed on the unchanged runtime. An owner and
a same-email user with a different directory ID saw only their own counts.
Other provenance did not contribute to the counts. A simulated read error
made the affected sections show **Could not be read**, distinct from zero.
The next signed request returned the correct counts. The empty native page
and exact Copilot navigation did not read approvals. The previous full
suites remain the latest full verification of this runtime.
[Signed page tests](../tests/new/test_my_agents_page.py).

The signed restricted PostgreSQL 16 fixture used forced row-level security
and encrypted approval records. The phase spans were measured in process,
with unchanged rendered bodies against uninstrumented reads. Empty pages
did none of the work below. Every populated page opened one World and pool.
Opening it made 36 exact policy catalog calls and used 38 pooled checkouts,
including login and migration checks. The pending read used one more
checkout, fetched the current scoped queue and decoded it. The pooled
checkouts were returned. The scoped tracer did not observe explicit World
close or pool finalization and did not establish a persistent resource leak.

| Pending approvals | Owned cards | Median World open | Median policy checks within open | Median pending read and decode |
| ---: | ---: | ---: | ---: | ---: |
| 12 | 1 | 149.8 ms | 119.6 ms | 6.4 ms |
| 12 | 12 | 121.3 ms | 97.9 ms | 6.3 ms |
| 128 | 1 | 109.8 ms | 85.1 ms | 10.9 ms |
| 128 | 12 | 116.5 ms | 91.3 ms | 10.5 ms |

PostgreSQL completed 24 traced probes with signed full-body parity,
correct foreign-row exclusion and the unavailable-state control. The
saved fixture records, authority, sessions and signed audit were
unchanged. No provider or external action ran. Independently, the unbound
file SQLite fixture completed 144 signed traced and control requests. Its
median World open was 2.4 to 3.1 ms, and pending reads and decode were 0.72
to 0.77 ms for 12 records and 2.46 to 2.93 ms for 128. Exact owner counts
and unrelated-record denial held. These measurements attribute work inside
the request. They are not browser timing, hosted page p95, or the Round 4
load test.

An installed Chromium build of the same revision verified exact owned
counts of two and one for a Viewer with two same-label cards and three for
the other Viewer with the same email and a distinct directory ID. The
nonowned card and other-provenance requests did not contribute. Exact
Copilot links and private missing-equivalent refusals held. The unprivileged
Viewer could not open the approval queue. The original cookies, signed
enrollment audit and all 13 unmodified pending records verified after a
cold process restart. The isolated fixture was removed and the working
shared sample remained running.

For SS-09 and SS-12, **P1 · Batch current PostgreSQL row-policy checks**.
Opening the store dominated the PostgreSQL approval work, not the current
approval query. Try a single current catalog read for the policies that
are already installed, using the same exact check for each expected table.
Keep login, migration, preflight, tenant and encryption checks current.
If the catalog cannot prove that every policy matches, retain the existing
repair or refusal path. Do not substitute a stale backend cache for this
proof. Verify restricted startup, unreadable or outdated policy and
startup failure, native owned tallies, Copilot read-only links and restart.
Measure actual catalog calls and pool checkouts and then compare full
native responses with the same signed fixture. Keep the existing decoded
query. Verify how an owned World closes before changing its lifetime, and
never close a borrowed tenant instance.
[Candidate](#one-hundred-and-thirtieth-local-verification-pass) ·
[Pool lifetime](#one-hundred-and-thirty-first-local-verification-pass) ·
[PostgreSQL storage](../maverick/world_model_backends/postgres.py).

## One hundred and thirtieth local verification pass

Candidate `d6d01c0` checks all 34 distinct expected PostgreSQL tables in
one catalog read when opening the store. It uses the same exact policy
validator for each table and includes every installed policy. It skips
repair only after a successful transaction proves the expected forced
policies complete. Missing or noncurrent policies, malformed or partial
results, or a failed query or transaction use the existing individual
verification and locked repair or refusal path. The change adds no cache
and does not change login, migration, preflight, scoped approval reads,
decryption, or role and tenant checks. SQLite is unchanged.

On the same restricted PostgreSQL 16 fixture, 18 signed zero-, one- and
twelve-card responses matched across `e1b4210` and `d6d01c0`. Empty pages
still did not open the store. Each populated page went from 36 to one real
policy catalog query and from 38 to three pooled checkouts for the open.
Login, schema and preflight checks remained. Each build made one fresh
pending query and checkout and decoded the same 12 sealed rows, with exact
ownership, provenance and foreign-row exclusion unchanged. Saved named
documents, ciphertext, sessions and audit bytes were identical. The
physical-count fixture did not independently verify the audit signature.

In the disposable database, the table owner restored a missing exact
policy through the existing repair while FORCE stayed on. With an extra
permissive policy whose predicate was false, the restricted nonowner still
refused to start. No application rows were read in that refusal probe.
Normal restricted startup succeeded after the fixture policy was removed.
The one-batch fast path was not used to accept either noncurrent state.

The signed local PostgreSQL HTTP comparison completed 768 full responses
in four clean starts with both run orders. Normalized bodies, role gates,
owned and nonowned Copilot results, forced World and Model row policies,
and retained records matched. The fixture had 25 agents, 40 encrypted
models and no pending approvals. There were no observed shared CPU
throttle periods. A preflight stopped before timing when the harness
checked an unrelated table that did not promise forced row policies. The
corrected run still checked all actual World policy tables and Model scope.
No measured samples were discarded or rerun.

| Owned cards | First-order p95 | Reverse-order p95 |
| ---: | ---: | ---: |
| 0 | 44.0 → 40.8 ms | 41.2 → 39.4 ms |
| 1 | 237.2 → 112.0 ms | 236.4 → 115.1 ms |
| 12 | 234.3 → 145.8 ms | 245.3 → 146.4 ms |

The local populated-page improvement repeated in both orders and the
zero-card control stayed within its comparison bound. These measurements
cover serial full HTTP responses, not browser paint or the hosted mixed
workload at the Round 4 limits. The shared preview was not updated.

An installed Chromium build also used a separate restricted PostgreSQL
fixture with active forced row policies and encrypted approval fields.
The Viewer with two same-label owned cards saw two and one waiting requests.
The same-email Viewer with a different directory ID saw only their own card
and its three requests. Exact Copilot links and missing-equivalent private
refusals held, and the Viewer approval queue stayed forbidden. The
original sessions, all 13 encrypted pending records and signed enrollment
audit verified after a cold restart. No provider calls or browser writes
occurred. The independent teardown check confirmed the fixture was gone.

Tests-only child `688c2c6` verifies one complete warm catalog transaction,
no reuse of a previous result, and fallback on missing or extra policies,
the earlier workspace policy, malformed or unexpected rows, and query or
transaction-exit errors. All 46 focused tests passed. The full suite
reported 5,741 passes and 384 skips in each secure-default posture with
`python -m pytest -q -n 3 --dist loadfile --timeout=90` and
`MAVERICK_TEST_SECURE_DEFAULT` set to `0` and `1`. Full-repository Ruff
and whitespace checks passed. [Batch policy tests](../tests/new/test_postgres_batch_rls.py) ·
[Existing policy tests](../tests/core/test_postgres_rls_unit.py).

## One hundred and thirty-first local verification pass

For SS-09 and SS-12, unchanged runtime `d6d01c0` creates a private World
and PostgreSQL pool when a populated **My agents** request reads pending
approvals. It returns the transaction's checkout, including on error.
Although the page does not explicitly call `close()`, the installed
pool driver can stop its workers on finalization. The diagnostic asked
whether those request-created objects, sessions or workers accumulate.

A restricted PostgreSQL 16 fixture ran 54 healthy signed requests across
zero-, one- and twelve-card views, plus a simulated pending-read error and
recovery. Requests were serial, with two warmups and 16 repeats per role.
The tracer held only weak references to the new Worlds and pools and did
not force garbage collection. None of the 38 request-created World and
pool pairs stayed alive at the first observed response checkpoint or the
later idle checks. The intentionally cached dashboard World stayed alive.
After warmup, the watched application role had exactly nine idle database
connections, none active or idle in a transaction, between requests and
after up to three seconds idle. The process held ten threads including
eight pool threads. After the test process exited, the connection count
returned to the parent baseline of five. No explicit close was observed
inside the signed request path.

Exact owner totals, unrelated provenance and owner exclusions, and the
unavailable state and fresh-request retry all held. Encrypted records,
session data and audit bytes stayed unchanged. No product code or shared
preview was changed. Earlier signed Chromium and both full test modes
remain the latest build verification for this same runtime. The serial
test shows repeated pool creation but no retained growth in this fixture.
It does not establish pool lifetime during peak concurrency. An explicit
close is not warranted by these observations alone. It could add a worker
join to the request, or a WAL checkpoint on SQLite. Any future cleanup
must distinguish fresh Worlds from cached or borrowed ones.

For SS-12, **P1 · Run a scaled local mixed workload after the World
changes**. Use 100 signed synthetic users and 25 synthetic agents paced
over 120 seconds, with five verified local Teams decisions. The fixed
schedule is 400 page reads and 100 screen-and-report turns. Do not execute
the synthetic tools or send provider messages. Reuse reviewed credential
issuance, verified signing, and exact audit, approval and terminal counter
reconciliation. Use an isolated native listener for full HTTP latency.
Record planned and actual offer times, successful completions per second,
full-response p50 and p95 by route, failures, retries and drain time. Do
not replace missed offers. The local app, database and driver share a
four-CPU quota. This is a reduced diagnostic workload, not the Round 4
gate or the historical hosted 5.19-second mixed HTTP measurement. Those
still require matched settings, separate resources and authorized access.
Schedule accounting is prepared. The guarded launcher, durable
reconciliation and run evidence remain open.
[Round 4 targets](../handoff/codex-round-4.md).

## One hundred and thirty-second local verification pass

**SS-12 · P1 · Scaled local mixed traffic remains open.** The guarded
launcher, full-response driver and independent store verifier are staged
for unchanged runtime `d6d01c0`. The fixed two-minute schedule contains
505 originals. It plans 134 signed Home, 133 Outside agents and 133
Approvals reads across 100 operator identities, 100 screen-and-report turns
from 25 synthetic agents, and five bound decisions from the offline Teams
connector. The driver records missed and late offers, retries, complete
response-body latency and drain separately. Schedule checks covered an
explicit failed completion and refused early offers, duplicate offers
and repeated completions. Three pure verifier tests covered exact receipts,
ambiguous replies, duplicate or unsigned evidence, and drift on untouched
cards. These checks did not run the application or database.

The isolated launch stopped before startup or any measured traffic. Docker
returned exit 125 and `no space left on device` while copying the already
cached PostgreSQL 16 image into its VFS store. An offline export of that
image to RAM also failed before streaming because the daemon needed a
temporary directory on the same full volume. No matching running container
or installed server was available to reuse. The failed launch left no owned
container or private fixture artifacts, and both isolated ports were free.
The shared sample at port 3000 still returned `/readyz` 200. Product code,
the preview and existing Docker resources were not changed.

Acceptance still requires a completed timed run, exact reconciliation of
reports and bound decisions, and a clean four-worker restart with signed
readback of the 21 untouched cards and five terminal decisions. There are
no new mixed-load timings or durability results. When disposable PostgreSQL
storage is available, start from the exact archive and run the staged
fixture. Verify a native restart without repeating any decisions. The older
signed Chromium, PostgreSQL restart and full suite evidence applies to the
unchanged build. Copilot is not a timed route in this diagnostic. Its
role-based browser evidence is tracked separately. This fixture does not
replace the hosted mixed-load check or the Round 4 acceptance gates.

**SS-07 · P1 · Open the exact signed receipt for a reviewed agent Pause.**
This is independent of the load fixture. Begin with the native auditor
path. After two reviewed pauses of the same agent, separated by a resume,
the audit list must link to two distinct signed records. Each detail must
show the historical agent and time without exposing private review text or
implying the agent is still paused. An unsigned, unmarked or inaccessible
record must not open as this receipt. The read must not write, require a
whole-day verification, or add another event to the Pause. Verify with the
signed responder and auditor in a clean local fixture, including after
restart, before adding applicable Copilot read parity. This is a planned
test, not shipped coverage.

## One hundred and thirty-third local verification pass

**SS-07 · P1 · Exact native Audit receipts for reviewed outside-agent Pause.**
Candidate `b0a2167` adds a receipt marker to the existing audit event only
after an individually reviewed Pause writes its enrolled agent's ordinary
revocation with the exact saved generation. It does not add another event
or change permissions. The native Audit list links to the authenticated
physical row, and the detail shows only the safe agent ID and recorded UTC
time with historical wording. Generic, Fleet, failed, unmarked and unsigned
actions are not represented as reviewed Pause receipts. Existing Audit list
and export access are unchanged. Copilot can perform the existing confirmed
Pause, but its exact Audit-entry picker does not yet recognize this receipt.

The original build reproduced the missing links after two successful signed
pauses and resumes of the same agent. Nine focused tests passed in each
SQLite posture on the candidate. They cover distinct signed rows, a native
stale-review refusal with no extra event, separate workspace and role
refusals, missing signing keys and a fresh-request recovery, incompatible
signed rows, ordinary native Pause and a failed audit write with no exact
receipt. The 153 neighboring Audit tests, Ruff and whitespace checks passed.
The exact focused file on the candidate is `tests/new/test_audit_reviewed_pause.py`.
The full command `python -m pytest -q -n 3 --dist loadfile` passed with
5,750 passed and 384 skipped in each posture, without a PostgreSQL DSN.
The second run set `MAVERICK_TEST_SECURE_DEFAULT=1`.

An offline wheel installed in a clean signed SQLite fixture. Chromium used a
signed responder to cancel one confirmation without a write, make two reviewed
Copilot Pauses, and resume the agent twice in Agent controls. The distinct
native Audit receipts opened as a signed auditor without exposing reason,
actor or raw fields. A signed viewer received 403. There were no automatic
whole-day checks, and all four deliberate checks across the two process
generations verified. Both receipts remained available with the original
cookies after a cold restart. The signed audit bytes were identical, the
target remained active and the neighboring agent was unchanged. No request
went to a provider or outside the fixture. The shared sample stayed on port
3000. The installed wheel SHA-256 was
`f09b8f0e74cd262a545e05ea3312d49846110b9eca81c5ab5950f46c386e8a9b`.

To try the workflow on this candidate, use the Copilot **Agent** picker as a
responder, select an enrolled sample agent by exact ID and confirm **Pause**.
Resume it from **Agent controls**. As an auditor, filter **Audit trail** by
the same ID and use **Open exact entry** on the **Agent paused** row.

**Next · SS-07 · Copilot exact Audit read parity.** Let the auditor use the
existing Audit-entry picker with the exact native Pause link. The card must
show only the safe historical agent ID and recorded time and open the same
native receipt. Reuse the current Audit permission, signature and workspace
checks without adding controls or eagerly verifying the whole day. Test both
same-agent receipts, refusal and retry, and restart in the actual panel.
**SS-12** still needs disposable PostgreSQL storage for its next mixed-load
run. The SQLite checks here do not qualify that workload.

## One hundred and thirty-fourth local verification pass

**SS-07 · P1 · Exact reviewed Pause receipts in Copilot Audit.** Candidate
`962bcfd` opens an existing native reviewed Pause link in the **Audit entry**
picker. The card returns only **Agent paused**, the safe exact agent ID, its
recorded UTC time, and the canonical native link. The picked record is
historical, with no controls, extra data, or automatic whole-day check.
Native Audit and Copilot use the same current workspace, page permission,
canonical row and trusted signer checks. The change adds no route or write.

The original build returned 404 for a genuine native signed Pause through
the picker. Independently, its browser controller did not display a valid
response with the new label. The candidate passed 171 focused tests in each
SQLite posture, including 12 exact Pause cases and the eight-case Node
controller suite. Two real same-agent receipts produce different native links
with the same safe field contract. Verified refusal for an ordinary Pause,
later Resume, wrong signed receipt shapes, another workspace, a missing
trusted signer, and denied or unreadable page policy. The picker does not
read the audit trail after an access refusal. Restoring trust lets a fresh
request recover the exact same receipt. The Node controller blocked an
off-origin link before lookup and removed an earlier result when the next
response pointed to a different record. Ruff, JavaScript syntax and
whitespace checks passed.

The full `python -m pytest -q -n 3 --dist loadfile` runs passed with
5,753 passed and 384 skipped each. The second run set
`MAVERICK_TEST_SECURE_DEFAULT=1`. Neither run had a PostgreSQL DSN.

The exact candidate was packaged and installed offline into a clean signed
SQLite fixture. Chromium tested native Audit and the real Copilot picker as
an auditor, after a separate responder made and resumed two reviewed pauses
on the same agent. Copilot opened both exact native links before and after
cold restart, using a relative path and a same-origin absolute link with a
verification suffix. An actual 404 cleared the previous card and
link, and retry restored the correct receipt before and after restart. A
viewer had no Audit picker option and got a private 403 from direct access.
The original cookies and byte-identical signed ledger survived restart, and
the agent and its neighbor stayed active. No lookup wrote or ran a whole-day
check. Four explicit native checks passed. The fixture used no provider or
outside traffic and did not replace the shared sample. Wheel SHA-256
`1bf89e4086d03e5690878090efb620d409d884a09e0fb8fe5bb7c831c9364b9e`.

To try it on this candidate as an auditor, copy an **Agent paused** link
from **Audit trail** into Copilot's **Audit entry** picker, select **Find audit
entry**, then use **Open audit entry**. The same native receipt opens.

**Next · SS-09/SS-12 · Profile the cost of unrelated encrypted approvals.**
Users should still see the same exact owned agent cards and scoped waiting
counts as other teams' queues grow. Compare the same build with 12 and
1,012 pending SQLite rows, where the extra 1,000 are owned elsewhere or have
the wrong provenance. Keep the 0-, 1- and 12-card signed views and their
true waiting counts fixed. Measure store open, row fetch, decryption and
projection separately in alternating low/high order. Verify wrong-owner and
wrong-provenance exclusion, the empty owner fast path, an unavailable read
that recovers on retry, and unchanged state after restart. Use these results
to decide whether a narrower display count is worth building. This is not a
PostgreSQL, browser-load or Round 4 acceptance result. The scaled mixed run
still needs disposable PostgreSQL storage.

**SS-06/SS-10 · P1 · Link a pending Factory version to its exact approval.**
A reviewer starting from a known version should reach that request, not have
to find it in the full queue. Use the existing exact native approval link
only when the version's saved pending request is positively identified.
Leave ambiguous state and existing fallback navigation alone. Verify two
different pending versions, exact one-card navigation, submitter and unrelated
role refusals, and cancellation and restart without recording a vote. This
does not add approval or release authority. Copilot already finds the exact
Factory release request. In-panel decisions remain open under SS-06.

## One hundred and thirty-fifth local verification pass

**SS-09/SS-12 · P1 · Unrelated encrypted approvals slowed populated My agents.**
On unchanged product runtime `962bcfd`, adding 1,000 unrelated pending
approvals added **44.9–47.7 ms** to median complete in-process responses in
both run orders. The signed pages were identical. The zero-card owner never
opened the approval store and its median stayed between 11.14 and 11.64 ms.

| Order | One card, 12 → 1,012 pending | Twelve cards, 12 → 1,012 pending |
| --- | ---: | ---: |
| Sparse then dense | 33.92 → 78.78 ms | 42.07 → 88.80 ms |
| Dense then sparse | 34.10 → 80.02 ms | 40.96 → 88.64 ms |

The isolated strict-encrypted SQLite fixture used 25 agents, 40 models and
three original signed sessions, distinguished by verified identity despite a
shared email. The two queue sizes came from one cold seed and retained the
same exact waiting counts, 2 for the one-card owner and 2 and 1 for the
twelve-card owner. The extra records belonged to other agents or had the
wrong request provenance. Four fresh processes followed sparse, dense,
dense, sparse on one pinned CPU. They ran 192 measured signed requests, 96
uninstrumented and 96 instrumented, with warmups excluded from the medians.
Observed populated reads fetched and projected all 12 or 1,012 pending
rows and opened 36 or 3,036 protected field values.

Added pending-approval worker CPU was 44.2–44.8 ms. SQL fetch accounted for
3.8–4.1 ms more CPU, while decoding and building approval records took
39.6–40.9 ms more. The nested unseal span added 19.6–20.8 ms, and the World
constructor added at most 0.25 ms. Nested phases overlap and must not be
added together. This points to work done per extra row, not store startup or
ownership matching after the read.

Both same-file process restarts preserved the original cookies, exact
complete responses, the signed files and all approval, vote and audit-outbox
rows. No foreign or wrong-provenance waiting count appeared. Simulated
approval-read errors reported **Could not be read**, and a new request
after recovery gave the exact original response. No network listener,
provider request or private fixture state remained. This was an in-process
diagnostic of an unscoped SQLite file, not an HTTP or browser benchmark.
Product code and the shared sample were unchanged. The exact runtime's
earlier browser, package and test evidence remains in the previous pass.
Scaled PostgreSQL and hosted Round 4 gates remain open.

**Next · SS-09/SS-12 · Remove duplicate parsing of bound encrypted fields.**
Try parsing each bound field once at the text unseal boundary instead of
parsing to recognize it and then parsing again to open it. Keep the same
authenticated decryption, context checks, key lifetime, legacy behavior and
native failure outcomes in both stores. Prove parity before comparing a
candidate with these matched sparse and dense fixtures. Do not replace the
full read with a raw count that turns a hard read or key failure on a visible
row into an apparently healthy waiting count. Exact Factory approval
navigation remains queued separately.

## One hundred and thirty-sixth local verification pass

**SS-09/SS-12 · P1 · Parse encrypted text once before authentication.**
Candidate `78014a9` reuses the parsed bound envelope in the scalar text
opener and uses that opener in a batch with the same short-lived key cache.
Legacy text uses the same base64, header and length checks once. It keeps
the existing authenticated decrypt, tenant and field context, explicit
column check, legacy plaintext behavior, failure fallback and UTF-8
replacement. No storage format, SQL, permission or application route changed.

The original scalar and batch tests reproduced two bound parses per
opening. Nine candidate tests check the exact counts, repeated valid
ciphertext, mixed legacy and bound fields, malformed markers and refusal
and recovery with a wrong key or workspace. Explicit wrong-column refusal
and key reuse passed. The crypto, World result-set and PostgreSQL gate unit
group passed 50 tests in each SQLite posture. The default neighbor run
including the existing approval audit outbox passed 70 with six skipped.
The latter does not establish a live PostgreSQL result. Ruff was clean.
Both full test runs finished with 5,762 passed and 384 skipped under
`python -m pytest -q -n 3 --dist loadfile`, without a PostgreSQL DSN. The
second run set `MAVERICK_TEST_SECURE_DEFAULT=1`.

On the same synthetic 3,036 protected fields in two paired run orders,
bound parses fell from 6,072 to 3,036 at the batch opener and from 15,180
to 12,144 in the full approval projection. All 3,036 authenticated AES
opens and the single key resolution per invocation were preserved. Median
local thread CPU decreased by 4.34 and 4.36 ms for the batch opener and
4.48 and 2.53 ms for the approval projection. This is a decoder measurement.

The signed page comparison used the exact baseline `962bcfd` and candidate
with the same cloned encrypted database, original cookies and fixed owner
counts. Eight alternating blocks gave 384 measured complete in-process
reads. There were four cold reopens, two queue sizes for each version, and
all exact bodies, waiting counts, read-error recovery, signed files and
durable state matched. The full-page median did not improve consistently.
For 1,012 pending rows, the one-card view changed by −3.50 and +21.47 ms.
The twelve-card view changed by −2.23 and −13.65 ms. The empty control in
the slower one-card block was also 3.41 ms slower, without an approval
read. Keep both orders in the evidence. This does not establish a reliable
whole-page gain or regression, HTTP p95, hosted performance or the Round 4
pass line. No browser or customer traffic was used for these timings.

The exact installed wheel started with strict encrypted SQLite and passed
the signed Chromium walkthrough and a cold CLI restart. Three viewers with
the same verified email and distinct identity IDs had the right 0, 1 and
12 agent cards, while the two owned Copilot links matched native navigation.
Wrong-owner and unknown lookups both stayed unavailable, guests were
refused, and a signed viewer was denied the Approvals queue. The original
cookies, encrypted approval rows and enrollment survived restart. The
fixture authenticated all 42 bound fields and verified the signed terminal
ledger. The only browser writes were built-in session activity touches.
No business records changed and no requests went outside the fixture. The
shared sample stayed on port 3000. Wheel SHA-256
`7b1844330ca5838ca6c9004061746f03a6f068af9cf531768336f748ab279a35`.

**Next · SS-09/SS-12 · Reuse field classification inside the approval
projection.** Check whether the strict plaintext and expected-column checks
can share a single structural classification for each value, within one
read only. Preserve per-field authenticated decrypts, scoped key and legacy
fallback behavior, lazy strict policy on plaintext, null alignment and
no-count-on-hard-read-error behavior. Verify other World result sets and
the exact signed page in both queue sizes. Measure the effect separately
from this text-opener change. The mixed PostgreSQL workload still needs
storage.

## One hundred and thirty-seventh local verification pass

**SS-09/SS-12 · P1 · Reuse encrypted field classification in World result sets.**
Candidate `51e3d59` reuses one structural classification per present field
for strict plaintext policy and expected-column checks, after the same
authenticated batch open or existing per-field fallback. No authorization,
storage format, SQL filter, authenticated context or key lifetime changed.
The public sealing predicate still uses the same bound and legacy format
checks. The metadata is local to the read and does not bypass authentication.

The baseline test reproduced extra parses with the correct authenticated
open count. Five new cases cover repeated ciphertext under different
columns, null alignment, malformed and legacy values, lazy strict policy,
migrated reads, and the real failed-open fallback with restored keys. The
focused group passed 55 tests in each SQLite posture. The default neighboring
suite including approval-outbox tests passed 79 with six skipped. Ruff passed.
These are not live PostgreSQL measurements.

Both full `python -m pytest -q -n 3 --dist loadfile` runs finished with
5,767 passed and 384 skipped, without a PostgreSQL DSN. The second run set
`MAVERICK_TEST_SECURE_DEFAULT=1`.

The exact fixed-corpus decoder microbenchmark retained all 3,036 authenticated
opens and its batch key lookup. It halved approval field parses from 12,144
to 6,072; raw-batch and scoped-scalar parse counts did not change. Median
approval projection CPU improved by 6.49 and 9.38 ms in the two run orders.

The paired signed comparison ran 384 complete in-process requests on the
same original cookies and encrypted state. Both application versions had
cold readbacks at both queue sizes. Normalized page bytes, exact waiting counts,
unavailable-read and fresh retry, signed files and durable rows all matched.
For 1,012 pending approvals, row decoding used 6.6–8.3 ms less worker CPU
across the two populated views and both orders. The full one-card median
improved by 9.35 and 6.63 ms. The twelve-card view changed by −0.96 and
+13.11 ms, so a reliable improvement for that full page is not established.
The empty control in the slower block was also 5.33 ms slower without an
approval read. Sparse full-page changes were all within 2 ms. These are
local SQLite serial medians, not browser p95 or PostgreSQL acceptance results.

The exact offline wheel passed signed Chromium and cold CLI restart on
strict encrypted SQLite. Viewers with the same verified email and distinct
identity IDs retained their exact 0, 1 and 12 cards and waiting counts.
Both owned Copilot links matched native navigation. Wrong-owner, missing
and logged-out lookups did not reveal owned records. The signed viewer
could not open the Approvals queue. Original cookies and approval and
enrollment bytes survived restart. The fixture authenticated all 42 bound
approval fields and verified both signed terminal Audit entries. The only
browser writes were built-in session activity touches. No provider or
off-fixture traffic ran. The shared sample on port 3000 was unchanged.
Wheel SHA-256 `3d729726d79339f5be1ac8eb82606be9f10a99a7ef27e899107ad19119b6f334`.

**Next · SS-09/SS-12 · Investigate using authenticated opener metadata in
the World reader.** There is still one separate structural pass for healthy
encrypted fields. Test whether the already-parsed metadata can flow through
the successful authenticated batch result without widening scope or slowing
the unchanged scalar and raw callers. Keep the current per-field fallback,
strict and migration behavior, identical digest and exact permission checks.
Use matched signed and decoder evidence. The mixed PostgreSQL run still
needs disposable storage. Exact Factory approval navigation is still queued.

## One hundred and thirty-eighth local verification pass

**SS-09/SS-12 · P1 · Reuse the authenticated opener's field metadata.**
Candidate `e0e604b` passes the already-parsed sealing status and bound
context to the World reader only after the entire batch opens. A failed
batch never publishes partial metadata. The existing per-field fallback
then classifies the original inputs, including when the decrypted text of a
different field happens to look like an encrypted marker. Header checks,
authenticated tenant and column binding, lazy strict and migration rules,
permissions, storage layout and key lifetime stay unchanged.

The baseline test reproduced extra parses without differences in null
alignment, withheld values or authenticated open counts. Six result-set
tests now cover one parse per healthy bound field, repeated ciphertext with
different expected columns, legacy and strict handling, a late key or
tenant failure and recovery, and an unmodified metadata collector when a
later authentication fails. The focused group passed 56 tests in each SQLite
posture. The default neighbor run passed 79 with six skipped. Ruff passed.
Both full `python -m pytest -q -n 3 --dist loadfile` runs finished with
5,768 passed and 384 skipped, without a PostgreSQL DSN. The second run set
`MAVERICK_TEST_SECURE_DEFAULT=1`.

The exact decoder microbenchmark cut approval parses from 6,072 to 3,036
with the same 3,036 authenticated decrypts and one key read. The median
approval-projection CPU deltas were −0.82 and −4.94 ms across the two
orders. Raw batch and scoped scalar parse counts stayed unchanged. The
raw batch CPU control varied by +1.74 and −0.37 ms, so keep both orders and
do not claim a general scalar or raw batch gain.

In 384 paired signed in-process reads, both populated **My agents** views
improved in both orders at 1,012 pending approvals, with the same exact
counts. Relative to the immediately preceding `51e3d59`, median complete
one-card responses were 3.90 and 2.02 ms faster. Twelve-card responses
were 5.22 and 6.77 ms faster. The worker CPU for decoding rows fell by
1.7–3.5 ms. All sparse page differences were within 1.1 ms. Normalized
signed bodies and durable rows matched on four cold readbacks, and the
existing failed-read and fresh-request retry still worked. This uses
serial local strict SQLite, not browser p95 or hosted or PostgreSQL
qualification. Do not add timings from earlier passes to these deltas.

The exact offline wheel passed signed Chromium and a cold CLI restart on
strict encrypted SQLite. The three viewers with the same verified email and
distinct identity IDs kept their exact 0, 1 and 12 cards and waiting counts.
The original cookies and both owned Copilot links reopened the same native
cards. Wrong-owner, unknown and guest lookups did not reveal owned records,
and the signed viewer could not open the Approvals queue. Approval and
enrollment bytes stayed unchanged. The fixture authenticated all 42 bound
fields and verified both signed terminal Audit entries. The only browser
writes were normal session activity. No provider or off-fixture request ran.
The sample on port 3000 was unchanged. Wheel SHA-256
`6bf2d7d29ca292166d9995ab16e6daff6c494a87c52883a0758dd35a691dd5a5`.

**Next · SS-06/SS-10 · Link a pending Factory version to its exact approval.**
The bounded native navigation change is still open. A saved waiting status
or request ID alone does not prove the current card is pending. Use the
existing exact approval-card gate and check only the eligible waiting tip.
Where practical, reuse a request-local read without changing settlement.
Confirm that two pending versions, role refusals, cancellation and restart
keep the same records and no vote. The scaled PostgreSQL load and matched
hosted checks still need suitable storage and resources. Track them
separately from this SQLite optimization.

## One hundred and thirty-ninth local verification pass

**SS-06/SS-10 · P1 · Open the Factory version's exact pending approval.**
Candidate `d31c3f9` offers **Open this approval** on a waiting version only
when the current approver and Approvals visibility gates admit it. One
indexed, exact-workspace row check verifies the current pending request,
its Factory provenance, version, target, submitter, saved binding and
expiry. The new field carries only the canonical relative locator. The native
card reauthorizes the open and keeps all existing decision controls. Missing,
stale, hidden or unreadable evidence leaves **Open the Approvals page**.
The optional check does not create, settle or decide a request. Factory
detail reuses the record already returned by its existing settlement call
instead of reading the same record again. There is no added queue lookup,
browser fetch, or exact lookup for list, draft, or unauthorized views.

The baseline reproduced the missing locator after two same-name Factory
submissions had created distinct real pending cards. Six signed focused
tests passed in each SQLite posture. They cover the signed Factory page,
GET and successful submit response, the exact native card, unchanged
editor and submitter refusal, viewer and visibility denial, binding and
request mismatches, an unreadable store, and a fresh exact link after a
native refusal and resubmission. They also check zero added exact lookup
for unauthorized and draft views and a missing or expired attachment.
Three Node controller cases verified the existing fallback, waiting-only
rendering and exact string handling through the signed 64-bit ID limit.
Factory and native-approval neighbors returned 65 passed and ten skipped.
Ruff, JavaScript syntax and whitespace checks passed.
Both full `python -m pytest -q -n 3 --dist loadfile` runs finished with
5,775 passed and 384 skipped, without a PostgreSQL DSN. The second run set
`MAVERICK_TEST_SECURE_DEFAULT=1`.

The exact offline wheel passed signed Chromium on strict encrypted SQLite.
The signed actors created two same-name pending Factory versions using an
offline model stand-in, then opened each version's exact native card.
Each card retained its own saved binding and the browser did not prefetch
the full queue. The editor and submitter could read the card but not
approve it. An independent reviewer could review and cancel without a vote.
A viewer saw the generic Factory fallback and was denied direct Approvals
access. Copilot's existing Approval picker opened the same exact native
card in both process generations. After cold restart, all four original
cookies worked, both cards stayed pending, and there were zero votes,
outbox rows, or enrollments. Raw Factory and approval records and their
signed ledger stayed identical. Navigation made no business writes and
there were no provider or off-fixture requests. The shared sample was
unchanged. Wheel SHA-256
`7971dd231e39e7327c8bbda1f008247f3265cf1e3ff3b6f4bb509fd53ab25495`.

**Next · SS-10 · Verify signed Factory settlement and local export.**
Use a disposable, locally tested version and a separate eligible role to
confirm the exact release. Verify that only that version enrolls, its signed
receipt and approved configuration survive restart, and a signed user can
download the expected local artifact without minting an access key. Cover
refusal or recovery on an unavailable dependency. Use offline model stand-in
calls only. Live provider deployment and timed PostgreSQL acceptance still
need their separately tracked prerequisites.

## One hundred and fortieth local verification pass

**SS-10 · P1 · Verify an approved Factory release and no-key local export.**
The product runtime remains `d31c3f9`. The test-only child `1e9a430` adds a
no-key regression on the actual approved and released version. Refusing
the export request's audit append returns 503 without a package or key.
The same exact approval, Factory record, enrollment and trust records
stay unchanged. When audit recovers, a deliberate new request downloads
the same approved definition without creating or replacing an access key.
The test verifies the ZIP digest, exact runtime configuration digest and
its request and completion audit records. This tests the request audit
gate and deliberate retry. It does not make downloads idempotent or test a
failure while writing the completion record. No product source changed.

Factory, native approvals, exports, audit settlement and retry passed 112
tests with ten skipped in each SQLite posture. The new no-key test passed
in both postures and Ruff was clean. No live PostgreSQL or external
provider was used.

Both full `python -m pytest -q -n 3 --dist loadfile` runs finished with
5,776 passed and 384 skipped without a PostgreSQL DSN, on the test-only
child. The second run set `MAVERICK_TEST_SECURE_DEFAULT=1`.

The exact installed Factory wheel passed signed Chromium on strict encrypted
SQLite. Copilot found the exact native card without deciding it. The editor
and submitter could not approve, and a distinct signed approver confirmed
one vote from the native card. The signed Audit decision and durable outbox
agreed. Only the selected version was released and enrolled with its saved
binding, definition and configuration digest. The other same-name version
was still pending and unchanged. The Viewer could not approve, and neither
the Viewer nor the Approver could export the package.

The administrator downloaded an Azure ZIP with key issuance off. After a
cold restart, the original six signed cookies remained valid and a fresh
download matched the first by bytes and signed Audit SHA-256. Each
deliberate download recorded one export request and one completion. There
was no access key, real provider request or cloud deployment. An independent
offline reader opened the retained 48,172-byte ZIP without extraction. All
17 members matched the expected layout, all 12 included runtime files
matched the pinned source, and the definition matched the exact approved
version. The recipe used names, not credential values. Nothing from the
archive was executed. The fixture and listener were removed and the shared
sample stayed unchanged. Installed wheel SHA-256
`ea58b2d64672fa3fd56c5d189474cbd80282c3bf01444a0d6bc115437d72d03f`.

**Next · SS-10/SS-12 · Avoid recompressing the same Factory download.**
The current verified source assembles the archive once for its description
and again for the response. Revalidate the earlier compress-once assembly
change from `7b166b4` against this runtime, without importing the previous
branch's separate enrollment guards. Pass one byte buffer to digest, size
and response encoding. Preserve exact bytes and request-audit, optional
credential, failure and completion ordering. Measure the assembly as a
local CPU change, not as hosted download or page latency. Separately,
reconcile the Factory durable approval-writer and expiry protections still
documented on their own branches. A successful ordinary release on this
runtime does not verify those branch-specific recovery paths.

## One hundred and forty-first local verification pass

**SS-10/SS-12 · P1 · Compress each Factory download once.** Candidate
`a16663d` retains one archive buffer for the download body, its size and
SHA-256. The public package description still compresses once when called
on its own. The export still validates the requested version and records
the request before compression, then handles optional credential creation
and the completion audit in the original order. No access policy,
settlement rule or package recipe changed.

The focused red reproduced two real compressions on the baseline `1e9a430`.
The candidate tests passed in both SQLite postures. They confirmed one
real compression and identical archive bytes, digest, size and members
for Azure, AWS and Foundry, and unchanged public description behavior.
Permission or request-audit refusal did not reach compression or minting.
A compression failure after the request audit produced no credential or
completion event. A deliberate retry preserved the existing order using a
mock credential provider. The three-target export and recovery focused
group passed 27 tests in each posture. The wider Factory, approval-audit
and local export group passed 81. Ruff and whitespace checks passed.
Both full `python -m pytest -q -n 3 --dist loadfile` runs finished with
5,782 passed and 384 skipped, without a PostgreSQL DSN. The second run set
`MAVERICK_TEST_SECURE_DEFAULT=1`.

The isolated assembly comparison used 120 pairs on the same packages in
both orders. It verified exact archive bytes, definition, ordering and
every ZIP member outside the timing, and two versus one compression calls.
Paired median process CPU fell by 3.78–3.91 ms for Azure, 3.90–3.97 ms
for AWS and 4.16–4.49 ms for Foundry, or about 48–51% of assembly CPU.
The same pinned local process used the same Python and zlib. Timing covers
compression, hash, metadata and base64 only. It does not include package
building, signing, storage, download transfer or page latency. This is not
hosted or Round 4 acceptance evidence.

The exact offline wheel passed signed Chromium using strict encrypted
SQLite. One independent vote released only the target version. The other
same-name version stayed pending, and the viewer and approver were denied
the administrator export. Two deliberate no-key Azure downloads, before
and after a cold restart using the original six signed sessions, each
compressed once and matched their signed completion-audit SHA-256. An
independent offline reader confirmed that both new ZIP files and the
earlier retained runtime's ZIP were byte-for-byte identical. All 17 members
matched the exact released definition, pinned runtime and recipe without
extracting or deploying anything. No key was minted and no provider
request ran. The shared sample stayed unchanged. Installed wheel SHA-256
`70a9307e0294a4509cf5c21fb5e3bad8c798036bb17d5d35993bb5611537f8fd`.

**Next · SS-10 · Keep a timely Factory vote attached during audit recovery.**
This runtime's overdue check reads the pending status even when a timely
final vote is durably saved and waiting for its audit entry. Revalidate the
narrow retention guard from `2e8c407` instead of merging the broader
release-writer branches. A confirmed in-time vote must survive delayed audit
delivery and restart without recording another vote, while an overdue
unvoted version still returns to Tested. Confirm the current workspace,
version, binding and attachment, with no provider action or change to
reviewer authority. The timed PostgreSQL workload needs disposable storage.

## One hundred and forty-second local verification pass

**SS-10 · P1 · Keep a timely Factory vote attached during audit recovery.**
On `a16663d`, a signed native vote accepted before cutoff durably saved the
final decision and returned 202 while Audit was unavailable. After cutoff,
the Factory page incorrectly returned that version to Tested. An overdue
unvoted version returned to Tested as expected. Both checks used the native
decision and Factory paths, with the Audit sink failing only in the fixture.

Local candidate `4c64c154` on `codex/factory-retain-timely-vote` rechecks
only overdue pending approvals. It waits on the
existing World vote lock to see an already accepted final decision, whether
or not Audit has marked it delivered. A version returns to Tested only if the
fresh state is still pending with no final vote, the workspace, card and
attachment match, and the Factory revision is unchanged. Unreadable or
ambiguous evidence does not detach the request. A normal pre-deadline read
does not take this extra lock. This is not an atomic write across the two
stores and does not change who can decide or how release enrolls an agent.

`tests/new/test_factory_approval_expiry_recheck.py` on that candidate passed
all 10 cases in both SQLite postures. They cover approved and denied
final votes, the delivery gap, no or partial votes, an unreadable snapshot,
a mismatched card, concurrent change and the pre-deadline read. The wider
Factory, approval-audit and export suite passed 67 tests. Ruff and whitespace
checks passed. The full `python -m pytest -q -n 3 --dist loadfile` suite
finished with 5,792 passed and 384 skipped in each SQLite posture, without
a PostgreSQL DSN. The second run set `MAVERICK_TEST_SECURE_DEFAULT=1`.

Signed Chromium ran the exact offline wheel against strict encrypted SQLite.
The editor, submitter and viewer could not approve. An eligible approver's
native vote stayed attached through a cold restart past cutoff, retaining
the original event and timestamp. The overdue unvoted control returned to
Tested, and an unrelated draft stayed unchanged. While Audit was unavailable,
the target remained unreleased and had no enrollment. After restoring Audit,
the fixture delivered the original outbox entry through the existing delivery
function without another vote. One signed decision and one exact release
survived a second cold restart. The binding, definition and tests were
unchanged. No access key was minted. Copilot still opened the exact native
review, without an in-panel release action. No provider or shared preview
data changed. Installed module bytes matched the candidate in all three
changed modules. Wheel SHA-256
`782e6caf4e40db9776983ea7a93aedb0bb68901088aa2a8e2a7ccda80750a6e0`.

The PostgreSQL snapshot is implemented but was not run against a live
server on this candidate. The hosted latency gates, live exports, and
separate Factory approval and enrollment writer guards remain open.

**Next · SS-06/SS-10 · Explain an accepted Factory decision waiting for Audit.**
The exact native card can still show an overdue retained request as Expired
and offer Reject even though the accepted decision blocks a second vote.
Copilot opens the exact native card without explaining that no new decision
is needed. Show the pending-Audit state in both authorized exact views and
remove the native decision controls for that state. Use a scoped read, not
the expiry write lock, and include a final vote whose own audit row has
already been delivered while another row is outstanding. Do not expose the
outcome before Audit, add a write entry point, or change the full queue.
Verify that an overdue unvoted control keeps its ordinary options, that the
message survives restart, and that delivering the original vote clears it
without applying a second decision.

**SS-12 · P1 · Trace appearance initialization before first paint.** The
common footer runs `second-shift-ui.js` synchronously. Its appearance setup
reapplies the server-rendered theme and reads computed body color after DOM
writes. Check whether this forces a browser style calculation before first
paint on Home, Outside agents and Approvals. Compare identical signed local
desktop and mobile loads on the exact wheel, measuring navigation and
interaction without tracing, then use separate traces for attribution.
Only change the initialization if the cost is repeatable and material.
Preserve theme, text size, contrast, glass, and immediately usable controls.
Source inspection only so far. This would not qualify the hosted gates.

## One hundred and forty-third local verification pass

**SS-06/SS-10 · P1 · Explain an accepted Factory decision waiting for Audit.**
On `4c64c154`, a real signed vote returned 202 and was durably recorded
before cutoff. After cutoff, the exact native card still said Expired and
offered Reject. Copilot found the right request without explaining why a
second decision was unnecessary. Both projections reproduced the gap in
signed tests.

Local candidate `4485511` on `codex/factory-audit-status` shows a waiting
notice on the authorized exact native card and the corresponding Copilot
result. It removes the stale decision controls but keeps the exact record
link. The World read returns only whether there is a final vote for the
same, still-pending Factory approval in the same workspace. It also covers
a final vote whose Audit entry arrived while an earlier one is outstanding.
If the read fails or can no longer confirm that pending approval, both
views say the status is unavailable and offer no decisions. Neither read
discloses the vote outcome, actor or event ID, records a decision, or retries
Audit. The full queue and existing vote and settlement paths did not change.

`tests/new/test_factory_exact_audit_status.py` passed seven signed tests in
each SQLite posture, covering the original failure, final delivery with an
older vote still outstanding, an unvoted same-name control, failed or moved
evidence, and role and page visibility refusals. The full queue did not call
the new status reader. Five Node controller tests passed, including clearing
an old status on the next lookup and refusing a contradictory status and
action. The neighboring test group passed 81 tests with 10 skipped. Ruff,
JavaScript syntax and whitespace checks passed. The full suite passed
5,799 tests with 384 skipped in each SQLite posture using
`python -m pytest -q -n 3 --dist loadfile` with no PostgreSQL DSN.
The second run set `MAVERICK_TEST_SECURE_DEFAULT=1`.

The exact installed wheel passed a signed Chromium workflow with strict
encrypted SQLite. Native Approvals and Copilot showed the same pending-Audit
message and no decision controls before and after a cold restart across the
original deadline. Copilot's link opened the same exact native card. A
viewer was denied both lookups. The signed admin and approver checks kept
the ordinary unvoted control, which returned to Tested after cutoff.
Opening either pending view left the held record, vote and audit unchanged.
After recovery, the existing audit delivery processed the original decision
and one exact version released. A final cold restart verified the signed
decision as an auditor and the saved enrollment. No second vote, access key
or provider request was created. Seven changed runtime files in the wheel
matched the candidate. Wheel SHA-256
`0fb69cb29f18e640430b3daf6e805b81a2585127f4c70935e8f7997a067cd557`.
The shared sample was not modified. Live PostgreSQL and the hosted latency
gates remain open.

The exact status read does not run on general pages or full-queue requests.
The migrated SQLite schema's query plan seeks the exact parent by primary
key, but it can scan the outbox for a final vote because the existing index
leads with delivery state. This was a plan check, not a latency measurement.
Measure a retained-history fixture and validate any narrow final-vote index
on both backends before qualifying performance for that exact lookup.

**Next · SS-12 · Size the appearance work on ordinary browser revisits.**
Use `4485511` on a quiet local signed SQLite fixture. Start with the actual
server-rendered dark theme and an unthrottled desktop. Use real warm visits
with caching enabled. Measure document response and paint separately, then
trace a small set of separate visits to attribute any pre-paint browser
style work to the appearance helper. A trace alone does not show what an
optimization saves. Require a repeatable attributable cost before building
a one-change comparison. Keep light and system checks separate because
this runtime has no native persisted choice for them. This is a local
diagnostic, not the mixed hosted acceptance run.

## One hundred and forty-fourth local verification pass

**SS-12 · P1 · Isolate the delay before content paints on warm visits.**
The unchanged `4485511` offline wheel started cleanly and passed both
health probes in a private strict encrypted SQLite fixture with 24
synthetic outside agents and 26 waiting approvals. Signed Chromium
156.0.8078.79 used the actual desktop dark Glass appearance at 1360 × 850.
There were three isolated browser-cold document visits and six rotating
warm revisits per page in one context. No network or CPU throttling was
applied. The 18-visit warm block recorded no shared CPU quota throttling.
Each navigation got a fresh signed no-store document, not a reload or a
restored history entry. The shared CSS, UI script and Manrope font were
actual zero-transfer positive-size cache hits on all 18 warm visits.

| Warm page, six visits each | Document complete median | First contentful paint median | Same-visit document-end-to-paint median and range |
| --- | ---: | ---: | --- |
| Home | 25.0 ms | 264 ms | 233 ms (210–256 ms) |
| Outside agents | 24.5 ms | 440 ms | 411 ms (398–477 ms) |
| Approvals | 28.1 ms | 320 ms | 284 ms (237–348 ms) |

Latest LCP at the fixed load-plus-400 ms cutoff matched FCP on the warm
visits. The document and common asset transfer were not the dominant delay
in this local sample. The gap after response is wall time and cannot all be
attributed to rendering work. Cold controls had real common-asset
transfers. A single cold visit per route and six warm visits cannot
establish a latency percentile or a mixed-load performance result.
There were no browser writes, non-fixture requests or redirects.
Timing report SHA-256
`54c347cd0a5cada979743c94c002cebe4b790cec66a370e917377d68e487f2e5`.

Six separate warm Chromium traces placed the shared header geometry read
before the theme color read, with style or layout attributed directly to
both call stacks before FCP. The header read had 3.1 and 29.5 ms of traced
work on Home, 10.1 and 42.4 ms on Outside agents, and 36.6 and 60.4 ms on
Approvals. The theme read had 4.1 to 27.5 ms across the same visits. One
Approvals visit had both after first paint but before contentful paint.
The inclusive and exclusive summaries do not count nested layout twice.
Other main-thread work remained substantial on Outside agents, including
HTML parsing and tasks the traces did not classify. The traces establish
where work happened, not how much of the normal rendering would disappear
if the synchronous reads moved. Trace report SHA-256
`af793198a80fe912d0ebac1bdcc801e16444300cb0dd47355d12cb8544c62063`.

Post-measurement signed checks confirmed Home and Outside agents for admin,
approver and viewer, 26 waiting cards for admin and approver, and a viewer
refusal in Approvals. The baseline app and browser exited cleanly and the
synthetic records were removed. No test altered the shared sample. No
product change, improvement claim, mobile result, or hosted qualification
comes from this diagnostic.

**Next · SS-12 · Test moving the startup header height read off the render
path.** On pages without an initial fragment, try omitting only the eager
height read when ResizeObserver is active. Keep its existing callback and
the immediate read for deep links and the no-observer fallback. Leave
theme, glass, CSS and security behavior unchanged. Compare paired untraced
FCP and document timings in both orders, then use separate attributed
traces to see whether layout work moved or fell. Verify responsive header
wrapping, late approval fragments, skip links, drawer focus, keyboard
dismissal and immediately available Copilot and emergency controls. Reject
a faster change that breaks an anchor. Only then consider the theme read
or the remaining Outside agents parsing and rendering costs.

## One hundred and forty-fifth local verification pass

**SS-12 · P1 · Isolate the eager header height read.** On `4485511`, the
native sidebar script registered its ResizeObserver and immediately read
header geometry even when the URL had no fragment. An offline regression
reproduced one synchronous read where zero were expected.

Local experiment `87eadbe` on `codex/header-observer-startup` skips only
that eager read on ordinary loads when ResizeObserver is available.
The CSS offset stays in place until the existing observer callback measures
the actual height. A direct fragment and a browser without ResizeObserver
still measure immediately. The callback, fallback resize listener, theme,
CSS, layout controls, requests and permissions did not change.

Six Node checks and their pytest wrapper passed, covering no eager read on
the observed path, later height updates, two direct fragment shapes, the
no-observer resize fallback, mobile drawer keyboard state and saved desktop
collapse. The neighboring Home, page access, exact Approvals, Copilot
loading and emergency control tests passed 65 tests with 11 skipped.
Ruff, JavaScript syntax and whitespace checks passed.

**Result · Keep the current startup behavior.** The actual installed
baseline and candidate wheels were measured in A1, B1, B2, A2 order with
fresh copies of the same closed signed SQLite fixture. Each block started
one app and one Chromium at a time using the same 24 agents and 26 waiting
approvals. Each block had three cold controls and six rotating warm
revisits per page. The 72 warm visits verified positive-size, zero-transfer
cache hits for the shared CSS, script and font. No warm block recorded
CPU quota throttling. Session activity did not change within any timed
block. Exact installed runtime bytes were checked. Candidate wheel SHA-256
`7a8b773f320b49efd1dcd17767ef801d8637a463231f32f2da02fa59812600f2`.

| Warm page | Candidate minus baseline median document-end-to-FCP, A1 then B1 | Candidate minus baseline median document-end-to-FCP, B2 then A2 |
| --- | ---: | ---: |
| Home | +27.0 ms | +41.0 ms |
| Outside agents | +0.1 ms | +30.0 ms |
| Approvals | +21.1 ms | +22.6 ms |

Positive means slower. Home and Approvals also had slower navigation-to-FCP
medians in both orders. Outside agents did not show a consistent benefit.
This was a local comparison of four blocks, not hosted p95 or a causal
breakdown of the extra wall time. Comparison report SHA-256
`2cdd703be704d201fd0022c521fa2f458029a6c30c69935013007f51555c70de`.

A separate cold candidate restart passed signed Chromium checks on desktop
and mobile. The exact late approval heading cleared the sticky bar, Back
restored a scrolled hashless page, and the observed header offset tracked
wrapping from 61 to 109 px. Skip links, drawer focus, Escape, exact Copilot
lookup, emergency cancellation and the viewer's refusal all held. A
setup-only probe confirmed zero eager reads on ordinary pages, with the
existing observer setting the offset by FCP within an 8 ms timing
tolerance. Deep fragments and the no-observer path still measured eagerly.
This shows the read still occurs by contentful paint, but does not assign
the extra time to a specific layout or callback. Semantic report SHA-256
`f94a2f061f71cf839525961c8bc69c24cc4dd81c84a092f76c0a250614aefe46`.

No browser action wrote records or contacted a provider. All app processes
and their synthetic state were removed. The experiment was not promoted
or put into the shared sample. The full two-posture suites were not rerun
for this rejected performance candidate.

**Next · SS-12 · Size the cost of the Outside agents roster.** Keep the
unchanged `4485511` build. Compare the existing signed `/external-agents`
route with its native `?platform=foundry` filter on the same 24-agent
fixture. Both read the full roster and platform state before filtering,
but the latter emits four rows instead of 24. Verify the exact Foundry IDs,
unchanged whole-roster counts, and **Show everything** returning the full
list. Measure body size, response time and document-end-to-FCP separately.
Use separate traces for HTML, script and layout attribution. The filter
changes the rendered workflow, so this comparison diagnoses row cost and
does not justify hiding records or changing the default page on its own.

## One hundred and forty-sixth local verification pass

**SS-12 · P1 · Size the cost of the native Outside agents roster.** Used
the unchanged `4485511` installed wheel with a signed strict encrypted
SQLite fixture containing 24 Added agents across six platforms and 26
waiting approvals. No agent had a last-heard timestamp or an access key.
The comparison used `/external-agents` and the existing
`/external-agents?platform=copilot` filter. Copilot Studio was chosen over
Foundry so both requests retained the four Copilot guide configuration
checks as well as the full roster and platform reads. Only the four
expected agent IDs were shown in the filtered view. Both views kept the
whole-roster counts of 0 Watched, 24 Added and 0 Connected.

Unthrottled 1360 × 850 Chromium made 12 pairs of warm visits in one
signed approver context, six in each order after equal warmup. Every visit
fetched a fresh signed no-store document and hit cache for CSS, the shared
script and Manrope. No warm CPU quota period was throttled. The full and
filtered documents took 25.7 and 25.5 ms to finish at the median, with FCP
at 468 and 310 ms respectively. The view with four rows emitted 26,477
fewer decoded HTML bytes (93,906 to 67,429), about 1 KB fewer transferred
bytes, and 479 fewer document elements (1,192 to 713).

| Paired filtered minus full median | Full then filtered | Filtered then full |
| --- | ---: | ---: |
| Document completion | +4.0 ms | −2.5 ms |
| Navigation to FCP | −158 ms | −108 ms |
| Document end to FCP | −176 ms | −105 ms |
| Document end to latest LCP at the fixed cut | −176 ms | −158 ms |

Eleven of 12 pairs improved on document-end-to-FCP. All 12 improved on
document-end-to-LCP at the fixed load-plus-400 ms cut. These are local
paired observations of two different native views, not a speedup of
the full roster or an estimate of hosted p95. Timing report SHA-256
`0110ccdd66c4565489e23d0d6278a832472b4125e25532a0eba407b39171d70e`.

Four separate traces attributed 15–20 ms less HTML parsing and 9–26 ms
less paint-pipeline work to the smaller view in the two opposite-order
pairs after response start. The layout and overall traced paint changes
were not consistent across both orders, and other renderer tasks were
substantial. The traces do not isolate a unique layout, compositor, or
script cause. There were no Last heard timestamps on the roster to exercise
shared date formatting. Trace report SHA-256
`cca7c1d2dbfe050c87286c664af58ab6b68a3db073103ed08b599efd44ae2506`.

Separate signed browser checks used the actual filter form and **Show
everything** to return to all 24 records at the same counts. A viewer read
both views with no management controls. The isolated installed app passed
health and original signed role checks. The workflow and roster data did
not change, and no browser sent a write or provider request. The supported
Outside roster, display access and Copilot tests passed 76 with 14 skipped.
The trace parser tests passed. Copilot lookup while the filter was active
was not separately browser-tested. No product code changed, and the
shared sample stayed running.

**Next · SS-12 · Test less non-content markup without dropping records.**
Measure how much of the full roster's markup and text-node count is
structural whitespace before choosing a targeted template trim. If the
census supports it, test that trim alone on all 24 rows, preserving DOM
elements, visible text, table headers, exact links, filter state and
role-gated actions. Confirm desktop and phone, keyboard access to late
rows, printing and Glass. Reject a change that hides or delays records,
or whose paired warm results do not demonstrate a gain. Other candidates
for separate tests are inert closed connection guides and date formatter
reuse on a fixture with genuinely connected agents.

## One hundred and forty-seventh local verification pass

**SS-12 · P1 · Test removal of roster indentation without changing the
records.** Two offline censuses using production Jinja found 4,251
decoded bytes in 318 structural-only whitespace runs for 24 rows. The
matching Added-only table saved 56 bytes after gzip. This was a case
for testing parsing and DOM work, not for expecting a transfer gain.

Local experiment `8e72949` on `codex/roster-trim-experiment` changes only
whitespace directly between table, row and cell tags in the Outside
agents template. It does not use a runtime HTML minifier, change the DOM
elements, or touch whitespace inside a cell or a control.

The signed regression failed on `4485511` with 39 structural whitespace
nodes in the three-row admin and viewer fixtures and 19 in the filtered
admin fixture. All three candidate cases passed. A separate differential
loaded the pinned earlier template and verified that the remainder of
the roster token stream was identical, including text, attributes, row
order, controls and exact links. The four checks passed in both SQLite
postures. The neighboring Outside roster, display access and Copilot
group passed 76 tests with 14 skipped. Ruff and whitespace checks passed.

The first guarded timing attempt completed the first baseline and candidate
blocks and confirmed identical canonical table and visible text digests.
The second candidate block stopped before any timed visits because a paint
entry was missing in its unmeasured warmup. Those results were preserved
separately and did not qualify a paired result. The recovery started a
fresh four-block matrix with a new identical signed fixture. Only the
paint-entry assertion on the unmeasured warmup was removed. Measured
navigation, cache and paint gates, the fixed cutoff, and the comparison
order were unchanged. No measurements were carried over.

**Result · Keep the existing template.** The recovery completed all
four signed local blocks in A1, B1, B2, A2 order. Each had eight
warm native visits to the full roster from a clean installed app.
All 32 visits verified real cache hits for the CSS, shared script and
Manrope. None of the four warm blocks hit the CPU quota. The candidate
removed all 318 targeted nodes and 4,251 decoded bytes, with about 280
fewer transferred bytes in the actual document responses. The 24 exact
ordered rows, visible text and canonical table digests matched across
the installed wheels after excluding only the intended whitespace.
Both had 1,192 document elements.

| Candidate minus baseline paired median | A1 then B1 | B2 then A2 |
| --- | ---: | ---: |
| Document completion | +2.1 ms | −0.3 ms |
| Document end to FCP | −15.0 ms | +25.9 ms |
| Navigation to FCP | −8 ms | +24 ms |
| Navigation to latest LCP at the fixed cut | −8 ms | +20 ms |

Positive means slower. The trim improved one ordering and slowed the
other. Node and transfer reductions did not establish a paint
improvement. These are local observations, not a new test of the hosted
latency gate. Comparison report SHA-256
`5e07e6dd5c6c132b977c7223a2b399c90c77f93f1d450e69528b3ed3c19e932e`.

An untimed cold restart of the exact installed candidate then passed
signed desktop and 390 px mobile checks for admin, approver and viewer.
The headers, 24 visible rows, role controls and Glass stayed present.
Real Tab and Enter opened the final row's exact detail on both sizes.
Emulated print showed all rows in order. The native filter and **Show
everything** returned the intended rosters, and the read-only Copilot
lookup still found an authorized agent excluded by the native filter.
Chromium closed with zero writes, outside requests or page errors.
Candidate wheel SHA-256
`e6cb4c7147fddf0fbd296af5985171baed6db49f5f1e42232191b871323920c5`.
Semantic report SHA-256
`3ad3503a75bb4534c4bae73f365c51352dad01fc69f1f47506a2e8ab8da8d835`.
The candidate was not promoted or put into the shared sample. The full
two-posture suites were not rerun for the rejected performance candidate.

**Next · SS-12 · Measure timestamp formatting on a connected roster.**
Use the unchanged `4485511` build with 24 synthetic agents that have
real stored last-heard dates well clear of label-rounding boundaries.
Keep a quiet native run separate from attribution of the shared
formatter. Count locale resolution and absolute and relative formatter
construction without changing the measured document or time labels.
If formatter construction is material, test reusing one successful
default-zone absolute formatter per synchronous formatting pass, with
the same full roster. Preserve standalone formatting, explicit zones
and fallbacks, label modes and titles, and the once-a-minute relative
label update. This is a new hypothesis. The Added-only roster did not
exercise it.

## One hundred and forty-eighth local verification pass

**SS-12 · P1 · Measure timestamp formatting on a connected roster.**
Used the unchanged installed `4485511` wheel on a guarded encrypted
SQLite fixture with 24 Connected agents across six platforms and 26
waiting approvals. The local seed wrote each agent's contact with the
existing bookkeeping helper. The stored dates were 25 hours to 25 hours
23 minutes old at setup, so they stayed in the same relative day. No
agent held an access key. The display confirmed the exact 24 saved
timestamps, localized absolute titles, the visible relative label and
the whole-roster 0 Watched, 0 Added and 24 Connected counts.

Twelve warm native Outside agents visits used a signed approver and
Chromium 156.0.8078.79 at 1360 × 850, en-US and UTC with dark Glass.
They did not instrument the formatter. CSS, UI script and Manrope had
zero transfer with positive decoded size on every visit. Document
completion took 35.0 ms at the median. FCP took 546 ms from navigation
(480–720 ms), or 508 ms after the same visit's document completed at
the median (451–684 ms). Latest LCP at the fixed load-plus-400 ms
cut matched FCP. One of 104 warm CPU quota periods was throttled for
0.364 ms. These are local Connected-only observations, not an
estimate of the effect of adding timestamps to the earlier Added-only
roster. Timing report SHA-256
`ad71023d9ce2922fde08add125acde7cf1b1686a833c1d137008e03e736b5779`.

The separate attribution run alternated three visits that timed only
the first native timestamp pass and three that also wrapped the Intl
calls during that pass. In all six, formatting finished before FCP
within the 8 ms clock tolerance. The scope-only median was 54.8 ms
(35.7–57.4 ms). The wrapped median was 32.1 ms (22.4–63.9 ms).
These wall times cannot establish instrumentation overhead or CPU cost.
Every wrapped visit made 24 default-zone date formatter constructions,
24 relative formatter constructions and 48 browser locale-support
checks. The median bounded sums were 3.0 ms for date construction,
0.8 ms for relative construction and 25.7 ms for locale checks.
The locale sums ranged from 15.5 to 48.1 ms, with only three to seven
nonzero clock intervals per visit. They are a noisy attribution lead,
not a promise of 25.7 ms saved. Attribution report SHA-256
`67e50e69c89e75cdeff4373573d60cf5f7aef97bb9d1a01286a69525e1d6d8c0`.

Signed native role checks confirmed all 24 saved timestamps and titles,
the exact four matching rows in the Copilot Studio platform filter,
unchanged totals, and admin-only management controls. The roster,
approval, Audit and session state were unchanged across measurements.
No browser activity wrote records or contacted a provider. The isolated
app and browser shut down and their fixture state was removed. The
Outside roster, display access and Copilot startup tests passed 44 with
three skipped on this unchanged build. No app code, active preview,
or hosted performance claim changed.

**Next · SS-12 · Test reusing the browser locale choice within one
timestamp pass.** Use the Connected fixture and keep all 24 rows fixed.
Measure a matched whole-pass control or a narrow paired native change
that avoids repeating only the same supported-browser locale lookup
inside a single synchronous `mvFormatTimes(root)` invocation. Keep
formatter construction, translated-interface selection, explicit zones,
standalone helpers, fallback text and minute refresh behavior unchanged.
No result may survive into another pass or a changed locale. Verify
visible labels, hover titles and `datetime` across supported and
fallback languages before comparing unwrapped paint. Do not claim a gain
from constructor or locale call counts alone.

## One hundred and forty-ninth local verification pass

**SS-12 · P1 · Test one browser locale lookup per timestamp pass.** The
test-first Node fixture on `4485511` formatted all 24 relative labels
with 24 absolute and 24 relative formatter constructions, but failed
because it did 48 browser language checks instead of one. Local
experiment `d6872b5` on `codex/time-locale-batch` reuses only a clean
successful browser-language choice during the synchronous formatting
pass. A nested pass gets its own scope, and all scopes restore on
return or error. Failed or ambiguous lookups are not cached. Translated
interface selection, formatter construction, standalone calls and
minute refresh behavior are unchanged.

The six Node cases and both default and secure pytest wrapper runs
passed. Coverage includes 48 to one language checks with both formatter
counts unchanged, nested and throwing calls, fallback then recovery,
per-subtree and cross-language freshness, time zones, timestamp modes
and attributes, and the minute interval. Neighboring roster, display
access, Copilot and emergency control tests passed 45 with three skipped.
Ruff, JavaScript syntax and whitespace checks passed.

The first matrix stopped during its fifth baseline observation. The
signed document, exact saved values, visible labels and cache checks
passed, but Chromium reported neither FCP nor LCP within the fixed
load-plus-400 ms observation. The four earlier slots had paint data.
No candidate arm ran, so this does not establish a performance result
or a cause for the missing markers. The incomplete matrix was archived.
A fresh four-block matrix used a uniform load-plus-1,000 ms observation
for both builds, retaining the same paint definitions, sample count,
order and identity checks. No observations were carried over.

**Result · Keep the existing formatter.** The fresh A1, B1, B2, A2
comparison completed eight signed warm full-roster visits per block.
Each installed app used an identical copy of the same Connected
fixture and original signed roles. All 32 visits confirmed warm CSS,
script and font cache hits and the same saved timestamp values, label
text, title text, UTC datetime attributes, normalized HTML and DOM
counts. The only runtime source difference was the shared UI script.

| Candidate minus baseline paired median | A1 then B1 | B2 then A2 |
| --- | ---: | ---: |
| Document completion | +3.2 ms | −4.4 ms |
| Document end to FCP | +18.0 ms | −193.2 ms |
| Navigation to FCP | +20 ms | −198 ms |
| Navigation to latest LCP at the new fixed cut | +12 ms | −298 ms |

Positive means slower. The first pair slowed down and the reverse
pair sped up, so the result did not repeat. The two baseline blocks
themselves had FCP medians of 498 and 718 ms. A2 recorded higher shared
CPU use and one brief throttle period. This is evidence of different
conditions across the blocks, not a causal explanation. The test
did not verify a browser speedup or qualify the hosted gate. Comparison
report SHA-256
`82e329591dcf1e33657fbb4265b063475f956ba5ecb778789a6c4e1d96685333`.

The separate untimed candidate install verified one browser language
check on the initial en-US/UTC pass with the same 24 absolute and 24
relative formatter constructions. Signed approver and viewer showed
the same exact timestamps, relative labels and absolute titles.
An uninstrumented en-GB/America/New_York admin saw the correct
non-UTC titles and the expected management controls. Chromium closed
with no browser writes, external requests or page errors.
Semantic report SHA-256
`c88ca83631a7a128beac263fd29d125e243485c44ef69a9d7ea1f9079cb17d30`.
The candidate was not promoted or installed in the shared sample.
The full two-posture suites were not rerun for this rejected
performance experiment.

**Next · SS-12 · Separate late roster paint from baseline variation.**
Use the unchanged `4485511` connected fixture. First check repeat
visits across fresh baseline-only blocks before judging another
small change. In separate bounded traces, identify which browser
work runs after the timestamp pass and before FCP, including
renderer main-thread work, compositor or raster work where
attributable, and time the trace cannot assign. A scheduler gap is
not a rendering cost estimate. Keep all records, controls and Glass
visible. Select an optimization only if this identifies a repeatable
larger cost. Do not reuse traced paint time as a quiet measurement.

## One hundred and fiftieth local verification pass

**SS-12 · P1 · Check repeatability before another paint change.** Used
the exact unchanged `4485511` installed wheel for both blocks, each
with a fresh app and Chromium instance and a copy of one closed,
encrypted SQLite fixture. The signed approver saw the same 24 saved
Connected agents and timestamps. The fixture also kept its original
26 waiting approvals. Both blocks used two warmups and eight scored
native full-roster revisits with the same load-plus-1,000 ms observation.
All 16 visits returned the exact roster and date labels with verified
CSS, shared UI script and Manrope cache hits.

| Same-build warm median | First block | Second block | Second minus first |
| --- | ---: | ---: | ---: |
| Document completion | 38.5 ms | 48.3 ms | +9.8 ms |
| Navigation to FCP | 700 ms | 966 ms | +266 ms |
| Document end to FCP | 657.7 ms | 889.2 ms | +231.5 ms |
| Document end to latest LCP at the cut | 700.7 ms | 889.2 ms | +188.6 ms |

Navigation-to-FCP ranged from 424–856 ms in the first block and
716–1,236 ms in the second. The median swing exceeded the earlier
220 ms swing between the two unchanged-code blocks of the locale
experiment. The shared CPU measurements differed and each block had
one brief quota throttle, which does not establish what caused
the swing. This is baseline repeatability evidence, not a change in
product performance or an estimate of hosted p95. Timing comparison
SHA-256 `d2ee38d6d4b22481d1b5f5bda14034294fb1c50d8c86a445b04d5e17e38c6bba`.

Four separate bounded Chromium traces matched the end of the first
native timestamp pass to FCP on the same main frame. Three visits had
post-format windows of 666.1, 733.5 and 503.2 ms. The trace attributed
615.4, 229.2 and 470.9 ms of those windows to recorded renderer-main
activity, including task envelopes without a more specific event.
Unassigned wall time was 50.7, 504.3 and 32.3 ms. In the fourth visit
FCP came before the timestamp pass ended, so there was no positive
post-format window. Style, layout, script and paint work varied across
traces. Raster, compositor and GPU process activity overlapped the
windows, but no spans carried a verified link to the exact frame.
The trace neither isolates a single optimization target nor assigns
the unmeasured gaps to raster or scheduling. Trace report SHA-256
`582514fa6a01e9f328a0900951bfe2c6182f1a3fdb9f2282c136acf9a3e32b18`.

Untimed signed admin, approver and viewer checks preserved the exact
24 saved timestamps and total of 24 Connected agents. Only the admin
saw access-key controls. No browser writes, external requests or page
errors occurred. The isolated apps, browsers and synthetic state were
removed. The roster, display access and Copilot startup tests passed
44 with three skipped. No product code or shared preview changed.

**SS-12 remains open.** Do not promote another small paint change
from this baseline without evidence that separates it from run
variation. One independent candidate is the parser-blocking
access-key helper that loads even on a read-only roster. A scoped
test would remove that work only when the existing page permissions
do not allow management, and preserve the read-only connection guide,
exact links, admin key controls and persisted approvals. Verify the
request and startup work are absent for read-only roles before
making any separate paint claim. Do not change Glass, table content,
or the emergency-stop refresh based on these traces.

**Next · SS-06 · Explain an accepted outside-agent decision waiting
for Audit.** In a separate signed SQLite test, a real screened
outside-agent decision returned 202, leaving one durable final vote
and the request pending while the fixture's Audit writer was
unavailable. Reopening the exact native card still offered Reject.
The corresponding Copilot lookup showed neither a decision action
nor an explanation. The two reads did not change the saved vote.
The baseline reproduction and the existing
`test_pending_audit_and_receipt_retry_do_not_record_a_second_acknowledgement`
both passed as observations of current behavior.

On already authorized exact views, recognize an accepted final
decision for the existing supported screening request and say that
no new decision is needed while it waits for Audit. If the evidence
cannot be read, show a neutral unavailable state instead of decision
controls. Partial votes and requests with no final decision must
retain their existing behavior. Read only the exact scoped parent and
outbox evidence. Do not expose the decision outcome or actor, add
write authority, offer a new delivery path, or change the full queue
or the Factory notice. Verify native and Copilot exact views after
restart and confirm that the existing receipt path still delivers the
original decision once.

## One hundred and fifty-first local verification pass

**SS-06 · P1 · Explain a saved outside-agent decision on reopen.** The
baseline test on `4485511` recorded a real signed screened vote with a
202 response while the fixture's Audit writer was unavailable. Reopening
the exact native card still offered Reject. Copilot found the same
request without a notice. Neither read changed the saved decision.

Local candidate `c12e43c` on `codex/screened-approval-audit-status`
reuses the established waiting and unavailable notices on authorized
exact native and Copilot views for ordinary screened outside-agent
requests. The canonical card must match its producer and workspace.
Recognizing a historical card for a notice does not waive the deadline
or binding checks for any decision. Both World readers verify the pending
parent and durable terminal vote in the exact workspace, without
revealing its outcome or author. This includes a final vote whose own
Audit entry was already written while an earlier one is still pending.
If the exact evidence is unavailable, neither surface offers a vote.
The full queue, Factory behavior, voting and receipt-only retry remain
unchanged.

`tests/new/test_screened_approval_audit_status.py` passed 13 cases in
each SQLite posture, including timely and expired accepted votes,
delivered terminal evidence with an older entry pending, fully open
and partial-only cases, protected and unreadable requests, and scope
refusals. The signed receipt test completed the original decision once.
The neighboring approval, Copilot, Factory and Audit group passed 66
tests with ten skipped. The full SQLite-backed suite passed 5,812
with 384 skipped in each posture: default in 145.94 seconds and
strict in 138.48 seconds. The first default attempt was interrupted
near the end. The complete default rerun added only diagnostic
tracing and a test timeout. Ruff and whitespace checks passed.

This is an extra scalar read on eligible exact reviews that still
show ordinary controls. When a decision is waiting for Audit, it
replaces the normal progress and preview reads. The common pages
and queue do not use it. The existing outbox index leads with
delivery, so this probe can scan retained history to find a terminal
event whose own entry was already delivered. The exact candidate
SQLite query plan used the approval's primary key and an outbox scan
in a fresh in-memory schema. This was a plan check, not a latency
measurement.

Signed Chromium ran the exact offline wheel with strict encrypted
SQLite. Copilot recorded one genuine vote and received a 202 while
Audit was unavailable. The native exact view and Copilot both showed
the same waiting notice with no decision actions, before and after a
cold restart with the original signed sessions. Copilot's link opened
the same native request. The viewer was denied access and the ordinary
unvoted neighbor remained unchanged. Opening either view changed no
saved records.

The original Copilot tab then used **Check decision**. The existing
receipt-only retry kept the original reviewed request and returned
204 with the same decision, not another vote. The one signed Audit
event retained the original occurrence time. A further cold restart
confirmed the terminal state and auditor access. The browser did not
issue a key, change an enrollment or contact a provider. Five changed
runtime files matched the installed wheel. Wheel SHA-256
`c5ce10be9e691160d75c17d35f4fbc5c9cd13984cb08e91ba85a5c4309a0a4fa`.
Browser report SHA-256
`7f613906ebe4ac0af3995da5565ff28f214c3787d23c40fc0285b66ae99002ce`.
The isolated fixture was removed and the shared preview was untouched.
Live PostgreSQL remains unverified on this candidate.

**Next · SS-12 · Keep admin-only key actions off the read-only roster
startup path.** The roster currently loads the parser-blocking
access-key helper even for roles with no access-key actions. Test
gating that include on the existing roster management permission and
leaving the read-only connection guide usable when the binder is not
present. Keep the admin roster and detail view, exact Copilot link,
confirmation, saved approvals and key recovery intact. Prove that
read-only roles do not request the key helper and can still open the
exact connection guide and retry a status check. Leave roster filtering
and the administrator's startup receipt recovery in place. Keep a
resource reduction distinct from any measured paint improvement, and
leave Glass and the existing permission checks unchanged.

## One hundred and fifty-second local verification pass

**SS-12 · P1 · Keep admin-only key actions off the read-only roster
startup path.** Signed Viewer and Governance Lead could open the
baseline native roster but both requested the parser-blocking key
helper without having its management controls. An isolated test of the
original guide showed that simply dropping the script would throw
before the guide could focus and check the connection.

Local candidate `69ce9c5` on `codex/read-only-roster-key-assets` uses the
same roster permission that already gates add, mint and removal to
include the key actions only for people who can manage outside agents.
The guide can still focus and check the exact agent without the key
binder. A manager's temporarily disabled guide key still binds, and an
empty admin roster still loads the helper for adding the first agent.
The scorecard, shared filter script, permissions, approval checks,
admin script order and Glass styling are unchanged.

The signed role and Node guide regression group passed eight cases in
each posture, and the neighboring roster, key approval, recovery, and
Copilot group passed 59 with five skipped. Full suites passed 5,820
with 384 skipped in each SQLite posture, default in 132.68 seconds and
strict in 166.63 seconds. Live PostgreSQL was not tested. Ruff and
whitespace checks passed.

Signed Chromium compared the exact installed baseline and candidate
on fresh native roster visits. Viewer and approver each went from
one key-controller request to zero. The baseline resource accounted
for 15,557 decoded bytes, 4,066 encoded body bytes and 4,366 reported
transfer bytes per visit. The administrator still loaded the same
asset once. This verified less startup work for read-only roles,
not a paint time or hosted speed-gate result.

The signed browser exercised the roster button, bookmarked exact
guide and existing Copilot connection link. They opened the correct
record, moved focus to the guide and checked its status. One
fixture-local 503 exposed the retry action; pressing **Check again**
returned 200. The unaffected scorecard still loaded its existing
controller. The administrator opened and canceled the actual key
confirmation. A separately seeded real pending approval and its
original browser marker survived cold startup with strict encrypted
SQLite, and the existing **Check approval** lookup found it. The
browser issued no keys and changed no saved records. The shared
sample preview was untouched.

Candidate wheel SHA-256
`37af322bb686e3173948420b12e8bbc598f088646d626b8d6f071c69ebef620a`.
Browser report SHA-256 baseline
`6aca5a171b1d129f47aeaf30917b5e06855c66158100424a66c2395908ac7fd7` and candidate
`2c42303a4556250f7292f32ee7d4812f7c4da1242b5bb023c06f194f61c408fd`.

**Next · SS-12 · Keep enrollment code off the read-only roster.**
The separate deferred enrollment controller still loads 54,064
source bytes on read-only rosters. Its filter delegate is the one
behavior those pages need. Test an equivalent small handler for both
filters while keeping the full enrollment controller for managers.
Verify manual filter submission, automatic submission and resetting
filters, as well as the exact connection and Copilot links. Admin
filtering must still work after a roster refresh, with one handler and
no change to enrollment, approval or receipt recovery. Verify the
missing request independently of timing and leave Glass unchanged.

## One hundred and fifty-third local verification pass

**SS-12 · P1 · Keep enrollment code off the read-only roster.** The
signed baseline already supported two-dimensional filters, reset and
the exact connection guide. It loaded the full enrollment controller
even for roles with no enrollment form. The only live read-only
behavior in that script was automatic filter submission.

Local candidate `997a514` on `codex/read-only-roster-enrollment-assets`
moves the same filter handler to one nonce-bearing inline script on
the roster. It listens on the document, outside the replaceable
roster, so an administrator's refreshed table does not need a new
handler. The native GET form remains usable without JavaScript.
Only existing roster managers receive the versioned deferred
enrollment script. This does not change the static asset allowlist,
permissions, enrollment confirmation, receipts, exact guides or
Glass. The empty admin roster still supports adding the first agent.

The signed role, CSP and filter regression group passed six cases in
each posture, including three Node cases. Both select changes submit
exactly once on the current form, unrelated changes do not submit,
and the installed handler still works after a replaced form. Signed
Viewer and Governance Lead can filter and reset the exact roster,
and disabled enrollment does not load the controller. The neighboring
transport, roster, approval and Copilot group passed 62 with four
skipped. Full suites passed 5,826 with 384 skipped in each SQLite
posture, default in 173.29 seconds and strict in 167.90 seconds.
Live PostgreSQL was not tested. Ruff, JavaScript syntax and
whitespace checks passed.

Signed Chromium on the exact installed baseline and candidate
verified the Viewer and Approver roster no longer requests the
controller. Each fresh baseline visit fetched it once, accounting
for 54,064 decoded bytes, 12,704 encoded body bytes and 13,004
reported transfer bytes. The candidate fetched it zero times in
both roles. The administrator continued to request one versioned
controller. This verifies a resource reduction, not browser paint
or a hosted speed gate.

The installed browser checked real changes to Level and Platform
with one GET each, **Show everything**, and native **Show these**
with JavaScript disabled. The roster, exact direct link and
Copilot opened the same connection guide. The administrator could
still cancel key confirmation and read the original pending
approval after a cold startup with strict encrypted SQLite.
A separate reviewed synthetic Admin enrollment returned 201. The
native refresh replaced the roster and the next filter made one
GET and showed only the expected Connected agent. Cold startup
retained that signed enrollment and the original pending approval.
No keys were issued or providers contacted. The isolated fixtures
were removed and the shared sample preview was unchanged.

The candidate wheel SHA-256 is
`29210268821205d82fa934093a710709fba6f848b959c8b5e39cd71eff657632`.
Browser report SHA-256 baseline
`8b845a8db8ae1e44cb5478268ecfefc1828ce8601fbb3251b9267186f5752ae3` and candidate
`359578f14f95201c3067fa6eb19a3ad77dbb73ea83ed78aa7d58635762148d32`.

Admin refresh and persistence report SHA-256
`913256a1eeac3167e0a2b960ad6560ed73f0e82504a3c5b2a565006b830482b3`.

**Next · SS-12 · Measure the exact terminal-vote lookup on retained
Audit history.** The exact pending approval notice uses an outbox
presence test that can scan old rows because the existing indexes
lead with delivery. Test that predicate on realistic retained
SQLite data before proposing a migration. If a narrow terminal-vote
index helps, check index construction, write overhead and exact
workspace isolation without changing delivery or approval behavior.
Keep an already-delivered final vote with an older pending entry
in the comparison, as well as absent and partial-only cases. Measure live
PostgreSQL with the restricted tenant role if a local fixture is
available. Do not convert a query-plan change into a browser p95
claim or change write/receipt paths to make the reads faster.

## One hundred and fifty-fourth local verification pass

**SS-12 · P1 · Measure retained Audit history on exact approvals.**
Used the same installed `997a514` wheel in every arm. The approved
SQLite schema and application code did not change. B added a
terminal-only index by approval ID solely to disposable copies.
Both arms had matching closed and analyzed databases. The sparse
outbox had 1,002 rows and the dense outbox had 50,002. Older
synthetic history came before the recent terminal vote in scan order.
The actual signed targets were an unvoted outside-agent approval
and a delivered final vote whose older partial vote was still
waiting for Audit. Untimed fixture setup used the real app to
record both votes and signed the terminal event out of order for
that specific status scenario. Historical ballast was synthetic.

The exact World query scanned the outbox for both targets without
the index and sought by approval ID with it. Parent lookup stayed a
primary-key seek; results stayed false for the open card and true
for the saved final vote. The indexed dense copy used another
266,240 database bytes. This did not measure write overhead, index
build cost or live PostgreSQL.

Each volume ran A1, B1, B2, A2 as independent local app starts.
Every arm recorded 32 complete signed HTTP responses per surface
and state after warmup, for 1,024 measured requests in total.
The read client used one persistent connection and uncompressed
responses. Order rotated across the four cells. Exact normalized
response fingerprints and the stored approvals, votes and signed
Audit output matched. The runtime used strict encrypted SQLite. Both arms held the old
synthetic Audit attempt and disabled the same background jobs.

| Dense SQLite median, milliseconds | A1 → B1 | A2 → B2 |
| --- | ---: | ---: |
| Native exact, open | 13.19 → 8.06 | 12.59 → 8.38 |
| Native exact, waiting for Audit | 12.89 → 8.25 | 12.80 → 8.44 |
| Copilot exact, open | 21.00 → 18.16 | 20.90 → 18.64 |
| Copilot exact, waiting for Audit | 12.43 → 7.64 | 11.65 → 8.33 |

Dense medians improved 2.26–5.14 ms in both run orders and dense
local p95 deltas were favorable in both orders for all four cells.
The sparse forward comparison improved all four medians, but the
reverse comparison was mixed. No arm recorded a cgroup CPU quota
throttle. The environment was shared. This is serial local HTTP
cost, not browser paint or a hosted speed-gate result. **Keep the
existing schema for now.** The dense gain is real in this setup,
but the absolute savings do not establish that adding an index
pays for the migration and write overhead in the target deployment.

Signed Chromium on a separate indexed dense copy opened the exact
native and Copilot card as Governance Lead. The open approval
remained actionable, the saved decision showed the pending-Audit
notice without new vote controls, and Viewer was refused. The
original signed sessions worked after a cold app restart. No
approval, vote, key or signed Audit record changed in the browser
proof. The isolated apps stopped, their disposable homes were
removed and the shared preview remained unchanged. The existing screened and Factory detail tests passed
20 cases in each SQLite posture, including receipt recovery.

Evidence SHA-256 for the SQL plan
`905277eff604b8dd4f10949b1d5d945d9d82bbbec80671f66806024201660c7a`,
HTTP comparison
`3e724ea2a0a2bf3feb1f9971502e603bf1788b8d3cd1f947f777b247ac697949`,
and browser proof
`80056221f005f18b592a9e62f91f7a5bb4063f9f415313fa096eecc62e887b14`.

**Next · SS-12 · Measure the remaining open Copilot review scans.**
The indexed dense open Copilot card still took 18–19 ms, versus
9–10 ms in sparse indexed runs. The open card prepares both vote
choices, reading the existing undo count for each. Both counts
scan retained history even with the terminal-only index. Measure a
separate undo-aware access path with the terminal index fixed so
the effects remain distinct. Verify a real existing undo round and
identical reviewed action identities, receipt behavior and scope.
Compare both read paths against the unchanged schema before
proposing any migration. Keep the locked write and replay checks
intact, and measure startup and write cost separately.

## One hundred and fifty-fifth local verification pass

**SS-12 · P1 · Measure the two open-review undo history scans.**
The exact `997a514` Copilot review prepares both vote choices. Each
asks for the same retained undo count to derive its decision ID. The
existing delivery index and the prior terminal-only index cannot
seek that count. Changing or assuming a zero round would change
receipt and replay behavior, so the experiment changed indexes
only on disposable SQLite copies. The shipped code and schema
are unchanged.

A kept the original schema. B added the previous terminal-only
index. C kept that index and added a second partial index on
approval ID for `status='undone'`. Both corpus sizes kept identical
records and signed Audit bytes across their three variants. The
sparse outbox held 1,003 rows and the dense outbox 50,003, including
older synthetic ballast ahead of the new exact approvals. The
outside-agent test used a real open review, a real saved final
vote with an older Audit attempt still pending, and a real open
review with one explicitly modeled retained undo row. This
revision does not expose a live Undo path for ordinary external
screens. The modeled row was not an actual Undo or signed history.

At both sizes, the exact bound SQLite count scanned in A and B
and used a covering approval-ID seek in C. The separate terminal
lookup still sought in B and C. Both current action IDs were
identical across the six layouts. Changing just the stored undo
round changed the ID as intended. On a separate discarded app
copy, the stale reviewed command was refused without a write.
A fresh current-round vote signed one new event and a receipt-only
request reused that event ID without a second vote.

Both sizes ran A1, B1, C1, C2, B2, A2 with independent installed app
starts, 32 complete signed HTTP responses per surface and state
in each arm, and balanced warmups. All 2,304 measured GETs returned
the expected exact action or notice and matching normalized bodies,
and the stored decision and Audit fingerprints did not change. No
arm saw cgroup CPU-quota throttling. This is serial SQLite HTTP in a
shared local environment, not paint, deployment latency or a
substitute for hosted load gates.

| Dense Copilot HTTP medians in ms | A1 → B1 → C1 | A2 → B2 → C2 |
| --- | ---: | ---: |
| Open without modeled history | 22.01 → 20.31 → 10.04 | 24.10 → 19.62 → 9.08 |
| Open with one modeled undo | 22.58 → 20.70 → 10.96 | 23.94 → 18.73 → 8.74 |
| Saved decision waiting for Audit | 13.09 → 9.62 → 9.84 | 14.51 → 8.65 → 7.85 |

The undo index by itself improved dense open Copilot medians by
9.74–10.54 ms across the two states and orders, and measured local
p95 by 11.01–16.00 ms. The dense native and waiting-for-Audit
controls showed incremental median differences within 0.81 ms.
At sparse size the effect was mixed and the added index had no
repeatable benefit. C added 4,096 database bytes over B in the
dense fixture. This supports measuring deployment and write cost
before picking a production index. An exploratory combined
partial index also served both predicates in a synthetic plan,
but no longer covered the undo count and was not timed.

Signed Chromium in a separate indexed dense copy kept both open
cards actionable and sent the existing Copilot links to the same
native records. The saved decision still showed the waiting notice
without fresh actions. Viewer was refused. The original signed
sessions, reviewed revisions, saved approval data and signed Audit
bytes survived a cold app restart. Forty-six existing screened
approval and receipt tests passed in each SQLite posture. The
isolated apps stopped, their disposable homes were removed, and
the shared sample preview was unchanged.

Evidence SHA-256 for the SQL plan and stable IDs
`dca4f5d2fc6959807009ef3bc3e801286d2975b7987f4be75686aa9cd412b6ad`,
HTTP comparison `f3fed61916292174e9b65741a92f8aa98b1a63dd5b440aab9600da23c50c4193`,
modeled-history compatibility `054e0f2f2e822f404f5e81b91e614d086c396ca5293b373c31d59759cf4c37d7`,
and browser proof `957437b8d1b03e11b1545247843947bb0237fcc4a6cd8bf31113e61fc67a1a0c`.

**Next · SS-12 · Test the cost of the approval indexes before
shipping them.** Test a repeatable upgrade from the current SQLite
schema with real encrypted rows and retained history. Compare the
no-index and two-index paths for vote commit, signed Audit delivery,
retry, rollback and cold reopen. Measure index build, lock time
and disk growth separately from authenticated response times.
For PostgreSQL keep the test limited to the actual tenant-scoped
query and role, including prepared plans, when a local database
is available. Do not change authorization, undo behavior or Audit
commit order to make the timings work. There is no current live
Undo walkthrough for an ordinary outside-agent approval, and this
benchmark does not add one.

## One hundred and fifty-sixth local verification pass

**SS-12 · P1 · Measure approval index upgrade and write cost.**
The previous dense SQLite trial roughly halved local open Copilot
review time when both approval outbox indexes were available. This
pass used the same verified `997a514` wheel and disposable closed
v61 worlds with 1,003 or 50,003 outbox rows. The protected fixture
used strict at-rest encryption and a signed Audit ledger. Older
outbox ballast was synthetic. The proposed v62 migration added
only the terminal status and undo-round partial indexes. It was
registered in the installed process for the experiment, not in the
source branch or shared preview.

The comparison uses the real WorldModel initializer, production
pre-migration backup and versioned SQLite transaction. It separates
the first open from an immediate reopen. Vote diagnostics separately
measure atomic acceptance and actual signed delivery on distinct
synthetic records. Browser verification uses the upgraded app with
its normal review, permissions and receipt handling. None of these
runs measures hosted latency or live PostgreSQL.

The first WorldModel open at 1,003 outbox rows went from a 3.07 ms
median to 8.99 ms with migration. At 50,003 rows it went from
4.82 ms to 144.21 ms. In the dense upgrade, the backup alone took
122.13 ms at the median and the rest of the migration took 21.81
ms. Tests ran four normal and four upgrade opens per size in
opposed orders. Dense immediate reopen was 4.77 versus 5.32 ms at
the median, without a consistent paired difference. This was
startup of the local store on tmpfs, not app startup on production
storage. The dense upgraded database grew 270,336 bytes and kept
a separate private 28,454,912-byte v61 backup with matching
records. The default SQLite backup is best-effort, although it
succeeded in this trial.

A deliberate failure in the second index statement proved that
the first index and version update did not survive rollback.
The original version opened, the corrected upgrade retried and
opened again without replacing the original backup, and a short
competing writer released safely. The old runtime refused to open
v62 rather than rewriting it. Its read-only compatibility check
left only SQLite sidecars with no committed WAL bytes. The main
file, version, business rows and backup were unchanged. Fault and
lock exercises were separate from the timings.

Actual locked votes, signed delivery and fresh-process receipt
checks passed in all eight write arms. Each timed arm accepted
16 first votes and 16 final votes on separate approvals, with
256 timed votes in all. Delivery includes the signed Audit append
and its database marker, so these measurements must not be added.

| Dense SQLite operation, median ms | A1 → B1 | A2 → B2 |
| --- | ---: | ---: |
| Record first vote | 7.85 → 1.18 | 4.64 → 0.97 |
| Record final vote | 7.82 → 1.22 | 5.32 → 1.08 |
| Sign and deliver first vote | 8.76 → 2.11 | 5.80 → 1.68 |
| Sign and deliver final vote | 10.35 → 4.04 | 7.39 → 3.24 |

Dense commit medians improved 3.67–6.67 ms and dense signed
Audit delivery 4.12–6.65 ms in the two orders. Sparse commit
medians instead increased 0.06–0.39 ms. Signed singular events,
original receipts and final state survived fresh-process reopen.
The proof used the normal locked backend methods and SQLite
WAL/NORMAL on tmpfs. It is not an HTTP write or production-disk,
fsync or power-loss proof.

In signed Chromium, actual installed app startup upgraded a
fresh dense v61 copy and kept its private compatible backup. The
same Governance Lead and Viewer sessions kept their expected
native and Copilot exact permissions. One reviewed Copilot
confirmation signed a partial vote and left the request at one
of two. After a cold restart, a signed receipt-only API
retry returned the original receipt without another vote or
Audit entry. The backup and unrelated records did not change.
Thirty-four existing migration, approval and receipt checks
passed in each SQLite posture. All disposable runtime copies
were removed and the shared preview remained unchanged.

SQLite evidence supports these indexes on a high-retention world,
not for an untested production rollout. PostgreSQL startup does
not make a coordinated backup, and its Undo lookup binds a status
parameter. A generic prepared plan cannot assume that parameter
matches the Undo partial-index predicate. The terminal predicate
is fixed in the SQL, but its real scoped plan was not measured.
The cached PostgreSQL image previously failed at the local VFS
root copy for lack of storage; the daemon still has insufficient
space for that copy, so it was not started again. No PostgreSQL
upgrade, live Azure operation or hosted gate was verified.

Evidence SHA-256 for startup
`a334893fffa45ebf362f2ae03fdb9e7ac807b6a82aebd8434079e1499076ace3`,
rollback and lock diagnosis
`de1a308842532e18ffe2d65c72cf0c4b0fd9f5c08e2c4dbb4b1a6a349c80cc8a`,
write comparison
`0c48d076372edcb88e7675abc95b91b6c4b44f567c04fbe426aeeb405ab1debf`,
and browser receipt proof
`d5e885fb5defe25a995d51ab961657962d8db4d648bec4f5008f22252bc9727c`.

**Next · SS-12 · Test one undo-round read for both exact Copilot
vote previews.** This is a request-local read optimization with no
schema change. Keep both reviewed decision identities and the
native review path intact, and never use a preview snapshot to
skip the fresh and locked write checks. Measure the open Copilot
card on the unchanged schema with sparse and dense history, zero
and modeled nonzero Undo rounds, and a saved decision waiting on
Audit as a control. Cover stale review refusal and the signed
receipt retry. Keep index rollout open for true restricted
PostgreSQL custom and generic plan tests plus a production backup
and rollback plan when a disposable database is available.

## One hundred and fifty-seventh local verification pass

**SS-12 · P1 · Share one undo round across exact Copilot previews.**
The signed baseline exact Copilot lookup returned both review
options but read the same undo round twice. Test-first evidence
on the old route recorded the same approval ID twice. Local
candidate `d1cdb59` on `codex/copilot-preview-shared-round` reads
it once for both review identities. The two actions keep their
own existing decision IDs and review revisions. Only the already
authorized exact GET can pass those preview IDs to its guard.
Native review, the single-ID read and the fresh locked write
recheck are unchanged. There is no shared cache, schema change
or index rollout.

Seven focused cases passed in each posture. Zero-round and
modeled later-round review revisions match the old single-ID
path. A pending-Audit notice and refused Viewer access do not
read vote identities. An unreadable round returns a neutral 503
without offering a vote. After the modeled round advances, stale
approve and reject requests are refused, one fresh vote is
signed, and receipt-only retry returns the same decision. The
PostgreSQL cursor mock verified one count with the existing exact
workspace or legacy root scope. No live PostgreSQL was available.
The neighboring approvals, Factory, Copilot and Teams tests
passed 123 with two skipped. The full suites passed 5,833 with
384 skipped in each SQLite posture, default in 153.36 seconds
and strict in 141.04 seconds. Ruff and whitespace checks passed.

The exact installed A/B/B/A comparison used closed, matching
unenhanced v61 worlds at 1,003 and 50,003 outbox rows. There were
no new indexes. Each arm had 32 timed signed HTTP responses per
surface and approval state after balanced warmups. All 1,536
response bodies matched after normalizing only changing render
metadata, and saved approvals, signed Audit bytes and sessions
were unchanged. The local serial benchmark timed complete
responses, not paint or a hosted workload.

| Dense Copilot exact response median, ms | A1 → B1 | A2 → B2 |
| --- | ---: | ---: |
| Open, no prior modeled Undo | 21.36 → 17.73 | 21.97 → 17.77 |
| Open, with one modeled Undo | 22.49 → 17.21 | 20.97 → 17.80 |

Open medians improved by 3.17–5.28 ms in both run orders on the
dense world. Sparse median improvements on the open route were
smaller and sparse tails were mixed. None of eight arms recorded
CPU quota throttling. This result does not requalify the hosted
speed targets. HTTP report SHA-256
`916c968837487cdca66b40651b85c7c96b8c0b5330907689eb05ff2ea0ea8994`.
The exact candidate offline wheel SHA-256 is
`d574d02de3867ca97eee66519f327b9ed8e650b3c5836cd1bb1693428ebda704`.

Signed Chromium ran that installed candidate on a separate
unchanged-v61 copy. Original Governance Lead and Viewer sessions
worked as expected. Native and Copilot opened the same exact
cards, the saved decision still hid actions while Audit waited,
and Viewer could not read the card. One confirmed Copilot vote
recorded one signed partial approval. After a cold app restart, a
receipt-only API request in the signed browser session returned
the original decision and tally without a duplicate vote or
Audit entry. The modeled historical Undo marker was not a live
Undo action. Neighbor records and the schema stayed unchanged.
The isolated apps were stopped and the shared preview was not
changed. Browser report SHA-256
`3de7b9c287f392469deb1762dab10ba7b83f22cacfdfd3bd5afc63da87d05b9b`.

**Next · SS-07 · Make the reviewed agent Resume findable in Audit.**
The existing signed two-cycle Pause and Resume test records both
successful Resumes, but only Pauses have exact historical Audit
receipts. First verify a native Auditor can open the original
signed event after an individually reviewed Resume that really
cleared the current enrollment's ordinary pause. Generic, Fleet,
stale, no-op, protected and failed actions must not earn an exact
link. Reuse the historical safe agent ID and recorded UTC time,
keep Viewers and unrelated workspaces out, and prove two cycles
keep separate links and the same results after cold restart. No
new action or Audit event is needed. Verify Copilot separately
once the native receipt works. Hosted performance gates and the
PostgreSQL index experiment remain open.

## One hundred and fifty-eighth local verification pass

**SS-07 · P1 · Find individually reviewed agent Resumes in Audit.**
The signed baseline performed two real reviewed Pause and Resume
cycles. Both Resumes succeeded and had distinct signed Audit rows,
but the Auditor's native list did not link to either row.

Local candidate `6337e3f` on `codex/native-reviewed-resume-audit`
marks the one existing successful event only when a reviewed
ordinary external Resume removes the exact enrolled pause and
confirms trust restoration. It checks the original revocation
before moving its generation or restoring trust. The flow
introduces no new mutation, permission, or extra Audit event.
Generic, Fleet, unowned legacy, no-op, stale or failed actions
do not receive the marker. Old unmarked history is not reclassified.
Where Audit definitely writes no record, there is no link to open.

A currently authorized Auditor can open the exact authenticated
row from the native list. The detail displays the safe agent ID
and recorded UTC time, says it is history rather than current
state, and keeps explicit **Verify**. It does not show the actor,
reason or raw fields. Opening the receipt authenticates the one
signed row without automatically verifying the whole chain.
Generic list and export behavior are unchanged. Copilot can still
perform the existing reviewed action but its Audit picker stays
unavailable for this type in this pass.

Twenty-eight signed Pause and Resume cases passed in each SQLite
posture. They include different exact links after two successful
cycles, a later pause that leaves older receipts historical,
Viewer and other-workspace refusal, changed page visibility and
missing signature keys. The real writer comparison test left the
stale pause, trust and control generation unchanged. Definite
Audit no-write left no receipt. The neighboring control-plane,
Audit, revocation and Copilot group passed 258 with 13 skipped.
The full suites passed 5,849 with 384 skipped in each SQLite
posture, default in 152.98 seconds and strict in 150.80 seconds.
Ruff and whitespace checks passed. No live PostgreSQL was tested.

Signed Chromium ran the exact offline candidate. The existing
Copilot agent review performed two real reviewed Pause and
Resume cycles. The original Auditor opened both different native
links after a later pause and after cold restart. The exact agent,
UTC time and historical wording stayed the same. The Viewer was
refused, the Copilot Audit picker returned no Resume entry, and
only deliberate **Verify** actions checked the whole day. A
canceled review and a submitted stale review wrote nothing. The
ordinary native Resume was signed but did not earn a link. The
same-label neighbor and shared sample preview were unchanged.
The isolated app and browser were stopped. The wheel SHA-256 is
`cca2502f55d1e176fe8f067c0c146f4d9be93ff2fcc08d92a1531fc750698908`,
and the browser report SHA-256 is
`4049d38516d9bd4e2b22603eebb50c544304f3f40b9cf0369f31d7f5a7ab61ac`.

**Next · SS-07 · Open the same reviewed Resume receipt in Copilot.**
Reuse the existing exact day-and-hash Audit picker with current
Audit permission, page visibility and workspace checks. Return
only the verified historical label, safe agent ID, UTC time and
native link. Prove two reviewed Resumes on the same agent lead to
their own past records, with no action controls, new write, or
wider search. Refuse unmarked, generic, wrong-workspace or
unverifiable records, and keep the existing native explicit
**Verify** action after navigation. Verify signed browser and
cold restart. Hosted speed qualification remains open.

## One hundred and fifty-ninth local verification pass

**SS-07 · P1 · Open the same reviewed Resume receipt in Copilot.**
The signed baseline created two different reviewed Resume rows
that both opened in native Audit. The otherwise valid exact
Copilot lookup returned 404. The separate controller baseline
hid an exact result with the new historical label.

Local candidate `0ce150e` on `codex/copilot-reviewed-resume-audit`
opts the existing Audit picker into the same signed native
reader. It returns only **Agent resumed**, safe agent ID,
recorded UTC time and the canonical exact native link. The
picker accepts that label and displays **Recorded**. It still
requires both exact locator fields and a matching link, with
current Audit permission, same workspace and page visibility
checked before reading. No new startup request, route,
permission, mutation or producer change was added. A pasted
native Verify query does not automatically check the whole day.

The focused signed Pause and Resume group passed 28 cases in
each SQLite posture, and all nine Node picker cases passed.
Coverage includes both different Resume rows, unchanged later
pause and Audit bytes, private role/workspace/policy denials,
missing signer refusal and recovery, and unmarked or incompatible
rows that still return 404. The controller refuses a mismatched
or foreign link, shows no mutation controls and opens the exact
bare native link. The adjacent Audit, Copilot and startup group
passed 109 with 11 skipped. The full suites passed 5,849 with
384 skipped in each SQLite posture, default in 165.29 seconds
and strict in 152.89 seconds. Ruff, JavaScript syntax and
whitespace checks passed. No live PostgreSQL was tested.

Signed Chromium used the exact installed wheel and two genuine
reviewed Resumes. The Auditor opened both precise historical
records through native Audit and the Copilot picker before and
after cold restart. Each repeated the correct agent, UTC time
and exact link. Opening from Copilot did not verify the day or
write a record. Explicit verification remained native. A generic
Resume stayed unlinked and a picker refusal cleared the previous
card. A subsequent valid lookup worked. Viewer was denied, the
same-label neighbor did not change, and the original signed
ledger stayed unchanged after the read walkthrough. The isolated
app stopped and the shared preview stayed unchanged.

The exact wheel SHA-256 is
`82aadb235fc4cf93a6990dfe67b2ab172e27819a6b26d3e6a8f78a7fc6ca3b20`,
and the browser report SHA-256 is
`b5f5266d4109d4dd09f93fb8ed5f96270f6dac4f7fe629d598bed53da031fe4c`.

**Next · SS-08 · Tell administrators when a Settings save could
not be confirmed.** The shared atomic writer can replace the
file and then fail while syncing its parent directory. Ordinary
Settings save and reset still report that nothing changed and
skip their normal cache refresh when that happens. The native
platform settings flow already distinguishes this outcome.
Reproduce a post-replace failure for a harmless signed Admin
save and reset. Preserve the current admin, origin, lock and
Audit-before-write checks. Return a private uncertainty response
that survives any secondary failure diagnostic, refresh cached
configuration and ask the administrator to reload and read the
value before retrying. Do not update the row optimistically or
retry automatically. Check both stored values after reload and
restart, after a definite pre-write refusal, and with Viewer or
wrong-origin access. Keep Copilot's existing Warning Days flow
and provider **Test connection** unchanged.

## One hundred and sixtieth local verification pass

**SS-08 · P1 · Tell administrators when a Settings write could
not be confirmed.** The signed baseline wrote a harmless fixture
value and then raised a synthetic error after the real replacement.
The value was in the file even though the endpoint told the Admin
that nothing had changed.

Local candidate `96c3578` on `codex/settings-save-unconfirmed`
keeps definite serialization and mandatory pre-write Audit failures
separate from an attempted atomic write whose result is uncertain.
It invalidates cached configuration before the best-effort failure
diagnostic and returns a private tagged 503. An error from the
secondary Audit diagnostic cannot turn uncertainty into a false
no-change claim. Existing Admin, same-origin, writer locks and
mandatory Audit-before-write checks are unchanged.

The native row asks the administrator to reload and check the saved
value. Save and Reset on that row stay blocked until reload. The
same guard prevents a second confirmation while a write is pending
and protects the reviewed Warning Days submit on its own row. The
UI does not repaint an unconfirmed value, send a success event or
retry. It also treats a lost transport or malformed successful
response as unconfirmed. A definite refusal does not require reload.
No provider test, panel layout or separate Warning Days API changed.

Fifteen signed backend cases passed in each SQLite posture. They
include real replacement before injected uncertainty on Save and
Reset, plain private responses, invalidated warm config scope,
secondary Audit failure, no writer before definite primary refusal,
Viewer and origin restrictions, and unchanged neighbor values.
All five Node cases passed. The neighboring Settings, Warning Days,
platform and Copilot group passed 294. The full suites passed
5,865 with 384 skipped in each SQLite posture, default in 152.65
seconds and strict in 149.73 seconds. Ruff and whitespace checks
passed. No live PostgreSQL was tested.

Signed Chromium used the exact offline release and original Admin
and Viewer sessions. A confirmed Save changed the fixture value
from 11 to 19. A confirmed Reset then removed that override and
restored the deployment value 7. Each real atomic replacement
finished before the injected error. Each response was a private
unconfirmed 503, and both native controls blocked further attempts
on that row. A fresh signed read, a full reload and a cold reopen
showed the actual value in each case. The UI made no automatic
retry and emitted no saved event. A separate definite Audit refusal
did not reach the Settings writer, and Viewer could not change the
setting. No provider was contacted. The isolated copies were removed
and the shared preview remained unchanged.

This simulates a visible replacement followed by an error. It does
not claim that an unconfirmed write always replaces the file or survives
power loss. Exact wheel SHA-256
`ff8282c3498b85540551f87e8a0ce809809ad394916db47eeefc98605a6581eb`,
and browser report SHA-256
`fb9d9e280a201c1310c8c2034e9c355e2a9c1e94fc6cfddfe9ea35a228d81145`.

**Next · SS-06 · Explain accepted decisions in the full Approvals
queue.** The prior exact-card fix leaves the full queue able to
offer a vote on an already accepted screened or Factory request
that is waiting for Audit. Capture the signed queue baseline.
Reuse the same read-only notice for already authorized canonical
cards, with a single bounded scoped batch rather than one lookup
per card. A terminal vote whose own signed entry already exists
still counts when an earlier Audit entry is outstanding. Keep
ordinary unvoted cards actionable. Verify Viewer refusal, the
unchanged original receipt retry, and cold restart across native
and Copilot. Measure the ordinary and affected full queue on
sparse and dense retained history before shipping the batch.

## One hundred and sixty-first local verification pass

**SS-06 · P1 · Explain accepted decisions in the full Approvals queue.**
The signed baseline recorded a screened decision and returned 202
while the Audit writer was unavailable. The exact card showed that
no new decision was needed, but the full queue still offered Reject.

Local candidate `2ae5983` on `codex/approval-queue-audit-status`
checks terminal intent for already-authorized pending Factory and
ordinary screened cards in a scoped batch. It reuses the decoded
screen card. A saved terminal intent hides both controls and
shows the existing waiting notice. Missing or unreadable evidence
shows the existing unavailable notice instead of a vote. This
includes a signed final event whose older Audit entry is still
outstanding. Partial votes with no terminal intent, unvoted
neighbors and unrelated producers keep their existing controls.
The exact native and Copilot reads, locked votes, receipt-only
retry, schema and result fields are unchanged. The notices never
return an outcome, voter or event ID.

SQLite uses one statement per nonempty slice of at most 500
selected IDs without an optional JSON extension. The normal
queue uses one statement, and queues without eligible cards
use none. PostgreSQL uses one set-based statement with the
existing strict workspace predicates on the approval and outbox.
An exact SQLite plan check found one noncorrelated retained
outbox scan, not one scan per card. It did not time PostgreSQL.
Plan report SHA-256
`d369875870614edc183f3e39312188ddfb5b9a6fb8fa7284ac69b74f0bb6e825`.

Twenty-nine focused cases passed in each SQLite posture. Covered
cases include both producers, a mixed queue, a signed final entry
with an older pending entry, an actionable partial vote, private
and Viewer refusals, and unknown batch results with no controls.
Opening a queue card changed no stored decision or Audit row. The
original signed actor recovered the held receipt once. Neighboring
Approvals, Copilot and Teams tests passed 133 with nine skipped.
Ruff and whitespace checks passed.

The signed serial A/B/B/A comparison completed 320 GETs across
ordinary and affected queues at each density. Five canonical
cards were present in each fixture. Ordinary copies had no
outstanding Audit entries, and affected copies preserved a real
signed final entry with an older outstanding entry. Retained
ballast was synthetic. Only the held card's expected notice,
controls and deadline presentation changed. The first two
attempts were archived after exact HTML comparison refusals.
An untimed diagnosis isolated the new template blank line and the
intentional disappearance of the held card's **Decide by** time.
The accepted sparse ordinary cell and three fresh completed cells
used the resulting narrow comparison with unrelated cards, stored
records, Audit and sessions unchanged.

| Local full queue median, ms | First order | Reverse order |
| --- | ---: | ---: |
| Ordinary, 1,000 retained rows | 13.83 → 10.44 | 9.70 → 9.68 |
| Ordinary, 50,000 retained rows | 11.48 → 14.69 | 10.13 → 14.62 |
| Affected, 50,002 retained rows | 9.80 → 15.47 | 9.71 → 15.12 |

The affected sparse cost was 0.80–0.86 ms. For dense ordinary
history the added median cost was 3.21–4.49 ms, and for the affected
dense fixture it was 5.42–5.67 ms. Tail differences varied by run
order. This is the measured local cost of truthful controls, not
a speed improvement or a hosted load result. No quota throttling
was recorded in the accepted arms. HTTP comparison SHA-256
`02987443352bfb3730031cc53a7c13f8e9126398a2bc48bd3e7741886def62c9`.
The candidate wheel SHA-256 is
`2829d21db080581ae91433f1f6d2bcc323c8f708302e73bad7785a2ae4184d7c`.

On the exact installed wheel, signed Chromium showed the notice on
both a screened request and a Factory request in the full queue,
native exact view and Copilot. There were no new decision controls
or automatic receipt writes. Unvoted neighbors and a signed one-of-two
partial stayed actionable, and Viewer was refused. The Factory case
used the native draft, test and submit flow with a scripted local
model and no provider, tools or enrollment. The terminal vote returned
202. After a cold restart, the original signed actor recovered the
original screened receipt once through the existing same-origin
receipt API. A repeat returned the same receipt identity without a
duplicate vote or Audit entry. Factory, other approvals and unrelated
Audit rows stayed unchanged. The shared preview was untouched.
Browser evidence SHA-256
`338404136f445cf15f083164835531790520362cdfe751be451900bb02bdc0d0`.

The full test suite passed 5,874 cases with 384 skipped in each
SQLite posture, default in 156.34 seconds and strict in 144.87
seconds. Live PostgreSQL was not exercised.

**Next · SS-12 · Measure ways to remove the queue's retained scan
cost.** Use the same installed wheel and grouped query in both arms.
Compare stock v61 with a disposable index on
`approval_audit_outbox(approval_id) WHERE final_status IS NOT NULL`.
Include empty, ordinary and affected queues at both corpus sizes.
Require zero batch calls for an empty queue, unchanged per-card results
and a terminal-index seek on the same grouped query. Check the terminal
vote whose signed entry already exists, the partial-only card and the
unknown batch read. Use opposing run orders. Look for at least 2 ms off
both dense medians in both orders with no worse dense tail and no sparse
or empty regression above the larger of 2 ms or 10%. These are local
experiment criteria, not the hosted speed targets. Keep index rollout
separate from the comparison until startup and write cost, restricted
PostgreSQL plans and the backup and rollback path are verified.

## One hundred and sixty-second local verification pass

**SS-12 · P1 · Test the targeted index on the full Approvals queue.**
Both arms use the exact installed `2ae5983` wheel and the same
bound grouped query. A uses analyzed stock v61. B uses a disposable
v61 copy with one partial index on `approval_audit_outbox(approval_id)`
where `final_status IS NOT NULL`. No application source, migration or
shared preview changed. The experiment does not skip a delivered
terminal vote whose earlier Audit entry is still pending.

The six fixture cells cover an empty queue, five ordinarily actionable
cards and five cards with a real screened final vote already signed
while its older partial entry is still waiting. Each uses 1,000 or
50,000 retained base rows. The affected fixtures have two extra real
outbox rows. Half of the synthetic retained rows have terminal intent.
A and B preserve the same logical records and signed Audit bytes.
The exact read executed zero batch statements for either empty cell and
one per nonempty cell. A scanned the outbox once. In B the same statement
sought the partial index by approval ID, with no per-card query. At 4,096
bytes per page the indexed copy used three extra pages at sparse size
and 65 at dense size. This is database footprint, not startup or write
cost. Fixture and plan report SHA-256
`2eb54f0784fcc35fe5d04cf796abc74e4569eef11a34ae208100175c45c335ab`.

Forty focused tests passed across stock and indexed copies in both
SQLite postures. The signed cases preserve the held and partial states,
role and visibility refusal before lookup, and neutral no-write behavior
when a batch result is missing or unreadable. A 501-ID check kept the
same two bound statements, with no scalar fallback. The SQLite schema
version stayed at 61. These checks use the previously full-tested exact
wheel and do not retest a product change.

On one strict SQLite wheel, the signed serial comparison completed
24 independent starts in opposing orders and matched all 768 timed
responses and 144 equal warmups. Every pair matched complete decoded
HTML except its attested nonce and current clock. Approvals, votes,
sessions and signed Audit were unchanged. No app arm was throttled by
CPU quota. These are local HTTP responses, not browser paint, concurrent
load or hosted qualification.

| Local queue, ms | A then B median | B then A median | A then B p95 | B then A p95 |
| --- | ---: | ---: | ---: | ---: |
| Ordinary, 50,000 | 15.80 → 9.91 | 16.41 → 9.59 | 20.75 → 16.60 | 25.62 → 11.73 |
| Affected, 50,002 | 14.44 → 10.71 | 14.12 → 9.41 | 20.19 → 16.18 | 17.13 → 12.02 |
| Empty, 50,000 | 6.20 → 6.34 | 6.33 → 6.36 | 10.58 → 9.01 | 10.38 → 11.08 |
| Ordinary, 1,000 | 9.69 → 9.50 | 8.88 → 8.14 | 14.87 → 19.66 | 11.03 → 11.20 |
| Affected, 1,002 | 9.74 → 8.28 | 9.63 → 9.06 | 12.77 → 10.39 | 18.78 → 13.86 |
| Empty, 1,000 | 5.83 → 6.63 | 5.76 → 6.34 | 7.57 → 8.89 | 7.87 → 8.32 |

**The local index gate missed.** Both dense queues cleared the median
and tail guard in both orders. The sparse ordinary p95 rose 4.79 ms
in the first order against a 2.00 ms bound. The reverse change was
0.17 ms. With 32 readings per arm, p95 is the second-slowest sample.
The experiment cannot identify the cause of the first-order tail change.
Keep the stock schema and existing queue behavior. Do not retime away
the miss or claim that the dense win is a release speedup. HTTP comparison
SHA-256 `3cba5af7f6496490d45248afe15f2cb56fe71817789c8fd1f6cb3239881e50fb`.

Signed Chromium on a separate indexed dense copy kept the same
full queue, exact native cards and Copilot notices after a cold
restart. Both a screened and a Factory held decision were read-only.
Unvoted and partial cards remained actionable, and Viewer was denied.
The one experimental terminal index and schema v61 survived restart.
The original signed actor recovered the original screened receipt via
the existing receipt API. Repeating it kept the same identity without
a second vote or Audit entry. The browser issued no automatic write or
off-fixture request. Other records and signed Audit entries matched.
Browser evidence SHA-256
`40ffce88359f620f9efdf6a8746798df730c17a452c769bb63fab7f0eebf5d39`.

A separate local PostgreSQL 16.16 startup smoke cleared the earlier
storage blocker. The already cached image exported to tmpfs without a
network pull or a new container. Its packaged server started from tmpfs
with TCP disabled and answered on an owned private Unix socket. The
throwaway database stopped and was removed. No Second Shift queries,
restricted role, index, migration or hosted load were tested there yet.
The cached-image and socket smoke manifest SHA-256 is
`22cb2af2ef5a6582bfda34d5d488ead0ef0fbcafd8151a8a1a0f1cf0139ce1d0`.

**Next · SS-12 · Run the exact queue lookup under PostgreSQL
workspace isolation.** Keep v61 and the SQLite experiment miss as
recorded. Start the cached server in another private disposable Unix
socket directory. Test the existing exact grouped statement with and
without the terminal predicate index, using a restricted non-bypass
role, forced row security on both tables and identical workspace binds.
Capture forced custom and generic plans. Check absent, foreign, partial
and held final cases and the unbound-scope refusal. Report any query-plan
change separately from application and hosted HTTP latency. Do not
propose installing the index until the design clears the HTTP guard and
has a verified backup, rollback and write-cost plan. The Round 4 speed
gates remain open.

## One hundred and sixty-third local verification pass

**SS-12 · P1 · Check the exact Approvals queue lookup on PostgreSQL.**
The locally cached PostgreSQL 16.16 server ran in a disposable data
directory. TCP was disabled and the private Unix socket used mode 0700.
The bootstrap role set up the fixture and was not used to measure or
verify queue access. The application revision was `2ae5983`. The
production schema, application source and shared preview did not change.
The private server startup proof SHA-256 is
`69fcf4a9e4b54b04c136d9d08449468498672cc2098d61b7370f93ed93c72e54`.

Both copies held 25,509 approvals, three signoffs and 51,005 outbox
rows. The same physical database contained the 50,005-row primary
workspace and 1,000-row second workspace. The matched stock v61 copy
had no terminal-only index. The experimental copy added just the
partial approval-ID index tried in SQLite. An actual nonowner login
without superuser or RLS bypass executed the installed backend method.
Forced row security was active on both approval tables. Direct reads
without an app workspace filter verified the same restriction, and
an unbound session could not read either table.

Exact results matched. A screened request with a genuinely signed
final vote still showed a held decision while its older Audit entry
was outstanding. Unvoted and partial-only cards had no terminal vote.
Foreign, missing and ineligible IDs were omitted, and repeated IDs
produced one result each. The Factory marker tested storage projection
only. Empty inputs issued no grouped query and the unscoped plan did
not touch the outbox. Both copies kept their identical approval,
signoff, outbox and signed Audit records. Fixture proof SHA-256
`6c99a75aba8486448f553c60181d66c3423d15a8debed08c2457c7190e290818`.

The exact installed statement and binds were captured through a real
backend call. Fresh prepared statements ran with forced custom and
forced generic plans. The prepared counters confirmed the selected
mode. Both modes used the partial approval-ID seek in the indexed
copy. Stock dense custom scanned the outbox. Stock dense generic
probed the existing pending index. Indexed lookups were executor
operations inside one grouped statement, not separate app queries.

| Dense SQL diagnostic | Median stock → indexed, ms | Shared buffer hits stock → indexed |
| --- | ---: | ---: |
| Ordinary, custom | 7.174 → 0.142 | 909 → 9 |
| Ordinary, generic | 10.427 → 0.057 | 1,082 → 7 |
| Held decision, custom | 6.807 → 0.089 | 907 → 13 |
| Held decision, generic | 8.581 → 0.165 | 2,162 → 13 |

Each plan mode used three warm-cache `EXPLAIN ANALYZE` samples with
buffer counts and per-node timing disabled. A separate prepared read
confirmed the exact result. These small samples prove the access path
and indicate reduced database work. They do not qualify HTTP latency,
write overhead, migration safety or hosted performance. No index was
shipped. The experiment databases and roles were dropped and the private
server was stopped after all checks. The shared preview stayed ready.
Plan evidence SHA-256
`738044d62d1f5659dab0d8d93b9ba600993db925cdccb80c9c1c46294b7ec7bd`.

The focused suite passed 51 tests in each test posture. It covered
actual PostgreSQL locking and approval drift, direct grouped
lookups under explicit scope and forced row security, receipt and Audit
delivery order, and adjacent SQLite queue and exact-view behavior. A
scratch test adapter changed only the regression helper's expected
transport from loopback TCP to the owned Unix socket. It preserved
restricted role creation and fixture cleanup, and did not change
application code or the test assertions. These were correctness runs,
not timings. Log SHA-256 values are
`63dfa54a760232c9daa7fa91f5c87c78b25437db16098cee1f78ef9d960fb2aa`
(default) and
`2d53872177876986ec74867dbfc0298ff8380e05a41d7f33314894a880b5a2d9`
(strict).

A separate signed Chromium walk used the exact installed wheel and a
restricted PostgreSQL login on the private socket. A real screened vote
had returned 202 and was held before Audit delivery. Approver saw the
same read-only notice in the full queue, exact card and Copilot. An
unvoted neighbor stayed actionable and Viewer received 403. Original
signed browser sessions and protected approval and Audit data survived
a cold application restart. Three World tables had active forced row
security. The browser made no decision, receipt or off-fixture request.
This was not a Factory or receipt replay walkthrough, and did not
restart the PostgreSQL server. Browser proof SHA-256
`383039f3e7fe8b016a5b6dafb2e554502044dd1eed26702e3a22e989c120b30c`.

**Next · SS-12 · Resume the reduced mixed-traffic check.** The
original 505-request harness from the 132nd pass is still available.
Use a fresh isolated copy and replace only its failed Docker database
custody with the now-verified private PostgreSQL runtime. Keep the
pinned revision, signed schedule and read-only reconciliation fixed.
Run the offered mix of Home, Outside agents, Approvals, agent turns and
Teams decisions, then check untouched cards and exact terminal receipts
after a four-worker cold app restart. This is a diagnostic on shared
local resources, not the Round 4 speed check. Carry forward the approval
index rollout work separately. The sparse SQLite tail miss and the startup,
write-cost, backup and rollback gates remain open. No index or deployed
schema change is approved by this plan check.

## One hundred and sixty-fourth local verification pass

**SS-12 · P1 · Resume the frozen reduced mixed-traffic workload.**
This repeated the staged 132nd-pass workload against exact historical
revision `d6d01c0`, not the current Approvals build. All 746 files and
links in the application source archive matched. The offered schedule, decision protocol and durable acceptance rules
were unchanged. Disposable fixture custody moved from Docker and TCP
to cached native PostgreSQL
16.16 on an owned Unix socket. Four native HTTP workers ran on CPUs 0
and 1, PostgreSQL on CPU 2 and the driver on CPU 3. They shared the host
four-CPU and 16 GiB cgroup. These are not independent production caps.

The first two preflights stopped at initial enrollment before any
timed offers. A scratch diagnostic recorded only exception types and
code locations. It found the required signer unavailable in new app
workers. The seed's Audit signer had consumed the one-time environment
value before the scratch fixture assembled the child environment.
The archive's reference runner already preserves that synthetic key
in memory across seed and worker launch. The scratch runner now uses
the same pattern in its existing private pipe. It kept signing, strict
at-rest encryption, forced PostgreSQL row security and the original
acceptance rules. No shared preview, product source or secret file
changed. The app exception hook was removed before timing. Two other
preflights diagnosed the same strict-client comparison refusal under
httpx 0.29, which serializes the exact root without a terminal slash.
Accepting only the two equivalent root spellings kept other hosts,
paths and queries out. A final preflight mistook an inline script
selector for an admin mint control. The driver now checks the actual
attribute in the frozen HTML. It still rejects real mint and add
controls for operators. None of these attempts started timed offers.

The socket guard refused other named Unix sockets, PostgreSQL TCP,
IPv6 and off-origin DNS in a guarded child. Unnamed worker socketpairs
still worked. Kernel per-port Landlock was unavailable, so this trusted
local fixture used the sealed exact-address preload and seccomp. Teams
used the offline connector fixture with genuine decision verification
and signed Audit persistence. No provider was called.

The first measured attempt delivered all 505 logical operations and
605 complete HTTP responses by 120 seconds with no retries or failures.
Its stricter post-run verifier refused all five Teams receipts and
withheld the cold app restart. The frozen backend writes and signs a
versioned, workspace-bound receipt ID, but the scratch verifier and
its old tests expected a bare hexadecimal digest. This is a verifier
mismatch, not evidence of a lost vote or an excuse to qualify the
first run. The repaired verifier derives the exact full ID for the
expected approval, workspace, actor, denial and round zero and still
requires one matching outbox record, terminal state and verified signed
Audit tuple. Nine hermetic checks passed. They reject wrong IDs even
when both test records share the wrong value, and reject another
approval or later round. First measured attempt SHA-256
`d6f8c5a23a0b53fa62ee31338082c2df5ef25e79f1c82ac0be307be6759f6b9d`.

The fresh run completed all 505 logical operations inside the fixed
120 seconds. There were 400 signed page visits, 100 two-step agent
workflows and five local Teams decisions, producing 605 complete HTTP
responses. There were no failed, late, missing or outstanding logical
operations, no marked-busy responses and no retries.

| Timed operation | Count | Median, ms | p95, ms | Maximum, ms |
| --- | ---: | ---: | ---: | ---: |
| Home response | 134 | 27.66 | 54.47 | 142.76 |
| Outside agents response | 133 | 24.62 | 39.38 | 101.59 |
| Approvals response | 133 | 30.10 | 50.86 | 118.91 |
| Agent screen and report together | 100 | 81.00 | 116.61 | 149.48 |
| Local Teams decision response | 5 | 64.45 | 106.96 | 106.96 |

Page and Teams timings end at the complete HTTP body. The two-phase
agent row ends after both bodies are verified. The screen and report
HTTP p95s were 63.63 ms and 52.86 ms separately. With five local Teams
samples, the nearest-rank p95 is also the maximum. These are neither
browser paint nor the hosted speed gates.

An independent restricted connection after the timed app stopped
matched all 100 run reports to their goals, episodes and idempotency
ledgers. All five terminal Teams decisions matched exactly one delivered
outbox entry and one verified signed Audit record each, with no false
acknowledgements. The other 21 approval records were unchanged. All
four native workers then restarted. Original signed identities read
back the exact 21 still-pending and five terminal approval bindings
without repeating a decision. This was a signed HTTP application
restart, not a Chromium or PostgreSQL server restart. Both process
groups, the owned PostgreSQL fixture and private input material were
removed. The shared preview stayed ready.

Qualified result SHA-256
`189ef7151b2ed4574ac58334f3a901893dc48c7d41c22e0b44278c0025d14cf1`.
Aggregate evidence records startup, full response bodies, exact
reconciliation, cold readback and owned cleanup. This is a baseline
for the frozen historical revision at the reduced load. It does not
qualify the current build, 500-person steady load, simultaneous
arrivals or the original hosted tail.

**Next · SS-12 · Compare the current build on the same signed
workload.** Keep the proven historical fixture, schedule and exact
receipt checks as a baseline. Run the current revision under matched
local resources and report complete HTTP body timing, release debt,
failures and cold readback separately. This still cannot qualify the
hosted Round 4 gates. Keep the proposed Approvals index out of the
release until its prior gates are addressed.

**Follow-up · SS-04 · Verify readiness when required signing is
unavailable.** In the historical fixture, the four database-backed
readiness checks succeeded before the first required signed write
refused a missing signer. The fixture handoff is fixed. Test the
current build with intentionally absent and restored signing
configuration before deciding whether its readiness should also
check signer availability. Do not introduce a write, provider call
on each health request, or local key fallback in the process.

## One hundred and sixty-fifth local verification pass

**SS-12 · P1 · Compare the current Approvals build on the reduced
signed workload.** The historical arm is the qualified `d6d01c0`
run from the 164th pass. The new isolated arm uses exact `2ae5983`
with all 768 archived files checked. The workload, accounting,
credential and decision setup, read-only receipt verifier and
retry policy were unchanged. The native harness pins four app workers
on CPUs 0 and 1, PostgreSQL 16.16 on CPU 2 and the driver on CPU 3,
under the same shared four-CPU and 16 GiB cgroup. Each arm uses fresh
private PostgreSQL custody, strict encryption, forced row security
and the offline Teams connector. No terminal index, hosted access,
provider call or shared-preview change was involved.

Nine hermetic exact receipt checks passed on the current archive.
The guard required the new fixture's exact PostgreSQL Unix socket
and only the loopback application port. Thirty-three nonbinding
checks passed, including refusal of the previous fixture socket.
These are two separately timed local runs with many revision changes
between them, not paired causal trials for any one patch.

Both runs completed the same 505 logical operations and 605 complete
HTTP responses inside 120 seconds. Neither needed a retry or had a failed,
late, missing or outstanding logical operation. The signed preflight
checked the exact agent roster and approval bindings, and tested viewer,
auditor and operator refusals. The current app also passed the strict
post-run verifier. A fresh restricted connection matched all 100 run
reports, and matched all five decisions to one delivered outbox entry
and one verified signed Audit record each. Four fresh workers then read
back the original exact five terminal bindings and 21 untouched pending
cards with signed identities, without repeating a write. This was an
application restart with signed HTTP checks, not a browser or database
restart. The isolated database, native workers and private input material
were removed. The shared preview remained ready.

| Local operation | Count per arm | Previous p95, ms | Current p95, ms | Previous → current max, ms |
| --- | ---: | ---: | ---: | ---: |
| Home complete body | 134 | 54.47 | 47.58 | 142.76 → 107.00 |
| Outside agents complete body | 133 | 39.38 | 44.23 | 101.59 → 89.66 |
| Approvals complete body | 133 | 50.86 | 50.27 | 118.91 → 84.55 |
| Agent screen complete body | 100 | 63.63 | 59.68 | 110.03 → 110.69 |
| Agent report complete body | 100 | 52.86 | 49.14 | 97.36 → 81.78 |
| Agent two-step logical workflow | 100 | 116.61 | 113.49 | 149.48 → 160.25 |
| Offline Teams complete body | 5 | 106.96 | 122.50 | 106.96 → 122.50 |

Home's lower tail and Outside agents' higher p95 do not establish
causation. The slowest page p95 moved from 54.47 to 50.27 ms, while all
three page medians rose by 0.97–2.15 ms. The Teams p95 is a maximum of
five observations. These serially run workload arms are useful local
baselines, not browser paint, simultaneous-arrival or hosted capacity
results. The hosted Round 4 gates remain open.

Current qualified result SHA-256
`7a9b95fb6b199d3c3587f9b8dbdccc4243069584b5220822a03aa5519a936487`.
Historical qualified result SHA-256
`189ef7151b2ed4574ac58334f3a901893dc48c7d41c22e0b44278c0025d14cf1`.

Independent comparison SHA-256
`17b8618ea28b71546a59995825ac24721ed25059964939a0a085f3166c381f67`.

**SS-04 and SS-05 · P0 · A rejected enrollment left an unaudited
agent.** A separate signed check on the installed `2ae5983` wheel
explicitly required off-host signing, with no signer supplied, on
a disposable encrypted SQLite fixture. `/livez` and `/readyz` both
returned 200. A signed same-origin Admin request to the ordinary
legacy enrollment path returned 500 from the real signer refusal.
The exact authorized read still found the agent. Its managed trust,
enrollment sidecar and roster entry had persisted, with no signed
enrollment entry. A health request itself created no Audit entry or
local key. The ordering is visible in
[enrollment](../maverick/external_agents.py) at lines 982–995 and
[readiness](../maverick_dashboard/app.py) at lines 2465–2476 of the
verified revision. This is not evidence about reviewed enrollment
or that the same failure leaves identical state on PostgreSQL.

A cold restart with the synthetic signer retained the original
sessions and unchanged first target. A different enrollment returned
201 and yielded exactly one independently verified signed enrollment
entry. The first request was never replayed, and no private signing key
file was created in either phase. Both private app processes and their
fixture files were removed. Readiness evidence SHA-256
`0b50a7cc7bb3d340b0ccf53c6ba888287911667a194179e82496b7ed4bbf0bc3`.

**Next · SS-05 · Keep ordinary enrollment inactive when required
Audit refuses.** Reproduce the legacy request first. Use an exact audit
and enrollment boundary that does not publish trust or a usable roster
entry on an unconfirmed write. Return a clear refusal, and test retrying
the same intended enrollment after signer recovery without duplicate
trust or Audit state. Extend the check to PostgreSQL and both default
and strict postures. Separately check readiness under required signing
without writing an Audit event, generating a local fallback or calling
a provider on every health request. Liveness should remain independent.
A readiness change alone would not prevent the inconsistent write.

**Carry forward · SS-12 · Probe the mixed burst at target scale.** Keep
these qualified local references and investigate representative
simultaneous arrivals with matched resource controls. Keep hosted
qualification and the terminal-index rollout gates open.

## One hundred and sixty-sixth local verification pass

**SS-05 · P0 · An Audit refusal must not enroll or edit an agent.**
The signed baseline confirmed that ordinary enrollment and existing
edits wrote trust and roster data before Audit. A missing required
signer returned 500 after saving a new agent. An unconfirmed append
could return 201 after making the changes. With signing disabled and
off-host custody still required, the baseline even accepted an unsigned
enrollment entry. The two live PostgreSQL failure cases reproduced the
500 and 201 respectively. Viewer denial remained enforced.

Local candidate `6528328` on `codex/enrollment-audit-refusal` requires
a confirmed enrollment authorization inside the existing authority
fences, after validating the exact merged trust entry and before either
trust or sidecar publication. Mandatory off-host custody uses the strict
signed writer. Audit rejection or unconfirmed append gives a private
503 without changing enrollment. The new Audit phase is authorization,
not a completion claim. Historical rows retain their wording. A
separate store-failure test preserves the difference between evidence of
authorized publication and a successful enrollment. This does not make
the two stores one transaction or establish exactly-once handling for
ambiguous Audit I/O. Reviewed manual and discovery staging, existing
roles and credential preservation checks are unchanged.

The exact pin passed 15 focused signed SQLite cases in each posture.
These include both required signer configurations, false and typed
Audit refusals for new and existing agents, Viewer denial, a later
store refusal and legacy Department Keep behavior. Two real PostgreSQL
16.16 cases passed in each posture with forced row security. The refusal
left both workspaces' committed authority and Audit data unchanged. The
same request after recovery enrolled once with one verified signed
record. The foreign same-ID record stayed unchanged. PostgreSQL proof
SHA-256 `5ef75028aae917378e0cbf3efa7052ddd03739972aaa6d0ba9bd4e02e5eea1ae`.

Signed Chromium on a separately installed strict encrypted SQLite
wheel sent the actual same-origin legacy enrollment request. It was not
a walk through the reviewed wizard. Before retry, the private 503 left
the agent absent from the exact read, managed trust, enrollment sidecar,
roster and signed Audit. After a cold app restart with the required
signer restored, the original signed Viewer was denied. The original
signed Admin retried the same body once and got 201. The exact agent
persisted with one independently verified signed authorization. No
local signing key was generated. Both app processes and fixture files
were removed, and shared port 3000 stayed ready. Installed wheel
SHA-256 `2f025a08a41e82af15c63ea24557cdc594272e438a3d7094949d57d2d96c745c`
and browser proof SHA-256
`4c7454f569284bc3038b4c3903b5c9238fc4badcfcd29595d01de33a32558e66`.
Both health endpoints still returned 200 without the signer in this
isolated proof. Readiness is a separate open item, not a write safeguard.

The final local tip is `d97c311`. It changes only the switch-off test
fixture after the browser-tested product commit. The fixture enrolls
with Audit working before inducing the separate switch-off failure.
Both complete SQLite test runs passed 5,870 with 400 skipped each.
Default ran in 214.55 seconds and strict in 228.85 seconds. The
separate live PostgreSQL checks above supplement the full runs.
Whole-repository Ruff and whitespace checks passed. Evidence manifest
SHA-256 `72960d6cca0fc9e2c809dc30af8f8590815b52944297d5f4cfe74014102362fd`.

**Next · SS-04 · Check required Audit signer readiness per worker.**
Keep the enrollment write gate independent. At clean worker startup,
validate any mandatory supplied signer without writing an Audit entry,
provisioning a local key, exposing key status details or calling a
provider on every request. Keep liveness independent. Cover missing,
invalid and already-consumed injected keys, explicit signing disabled
under required custody, and a bounded wrapped-key startup check with a
fake provider. Keep optional local signing and database readiness
unchanged. A readiness result is not proof of the live Audit chain or
publication of a business record.

**Carry forward · SS-12 · Probe the mixed burst at target scale.** Use
the two verified reduced references and matched resources. Hosted speed
qualification and the terminal-index rollout gates remain open.

## One hundred and sixty-seventh local verification pass

**SS-04 · P0 · Check required Audit signer readiness before traffic.**
The signed lifecycle baseline returned ready with missing or invalid
mandatory key material and with signing disabled despite a required
external key. Those cases reproduced independently of the already-fixed
enrollment write boundary. The local `38b815a` candidate on
`codex/required-signer-readiness` now checks required key material once
in each dashboard worker's lifespan. No Audit writer or key-provisioning
loader is created for the check. The same configured signing precedence
and injected Ed25519 key decoder are used. An already-consumed valid key
is recognized in its worker cache. An invalid supplied key does not fall
through to a second source or a locally generated key.

If wrapped material is configured, only the startup task can ask its
configured provider. The readiness verdict has a five-second deadline.
The SDK call may outlive that deadline. Its late result cannot change
the worker's verdict, and probes never retry it or wait for it. Repair
required signing configuration and start a fresh worker to recover a
failed startup check. This is verified local key capability at startup,
not ongoing provider health, Audit-chain integrity or journal
writability. Provider error messages and key material are not included
in readiness responses or the new diagnostic. Optional local signing
remains lazy. A mandatory configuration that skips lifespan cannot
report ready without startup proof. The liveness and database-only
health endpoints are unchanged, and a good signer does not bypass
existing database and workspace checks.

Eleven lifecycle cases passed in both postures, including a held fake
unwrap, a late success that could not overturn timeout, repeated probes,
bare-client refusal, and true database independence. Thirteen new
material cases and 18 existing key-injection cases passed in each
posture. The fake provider exercised success, wrong size and failure,
without disclosing the private test diagnostic. No actual provider was
contacted. Nine PostgreSQL readiness cases passed in each posture using
a private PostgreSQL 16.16 Unix socket, including live read-only and
workspace key mismatch checks. The adjacent app and launcher group
passed 74 with four optional cases skipped. The private PostgreSQL
cluster and other fixtures were stopped and removed.

Installed signed Chromium verified the exact candidate. Without the
required signer, anonymous and signed attempts got the same generic,
no-store 503 from `/readyz`, with `/livez` and `/healthz` still 200.
A cold app restart with only the signer restored returned 200 from all
three. Original signed Admin and Viewer permissions remained intact.
Repeated reads did not change world state, Trust, the enrollment
sidecar, the Audit log or key inventory. No enrollment mutation was
attempted. The enrollment guard's shipped files were unchanged. The
shared preview stayed ready. Browser proof SHA-256
`872abb35abb54b68e75853d81dae5520c6b6442dd77452908ce4347e21e0dc83`,
installed wheel SHA-256
`74ca0a52ef169bb332da448751b0b30f84c3a3fd434be55408b4c84538485c30`,
and material test proof SHA-256
`bd40589cc2a0ce1f159df036dd3fddd4e6107815b162b52ad8b0a492b3bf6ba0`.

Both full SQLite test runs passed 5,894 with 400 skipped each.
Default ran in 223.42 seconds and strict in 225.60 seconds.
Whole-repository Ruff and whitespace checks passed. Evidence
manifest SHA-256
`1e909e79bd6f53ba29d85e7ad7e36d58f6ee99da4c88b364c1376bd6c8392dbf`.

**Next · SS-12 · Verify a signed simultaneous-arrival workload.**
Keep the verified 505-operation steady runs as the references. Use a
matched, isolated setup and the Round 4 100-arrival workload to locate
the largest remaining contribution to slow page tails. Use 100
distinct signed users across Home, Outside agents and Approvals.
Keep one common release and all 100 originals in the denominator.
Check repeatability on the same build before changing it. Track arrival
accounting, complete pages, route breakdown and failed requests, and
verify saved state and signed decisions after restart when the workload
includes writes. Separate local measurements from hosted qualification
under the Azure resource limits. Keep the terminal-index rollout gates
open.

## One hundred and sixty-eighth local verification pass

**SS-12 · P1 · Measure 100 signed simultaneous page arrivals.**
Both arms used the exact archived `38b815a` build, with all 773
archived files verified. A1 and A2 each started a fresh private
PostgreSQL 16.16 database and four native app workers under the same
shared four-CPU and 16 GiB cgroup. The app ran on CPUs 0 and 1,
PostgreSQL on CPU 2 and the driver on CPU 3. PostgreSQL used only
an owned Unix socket. App HTTP stayed on its exact loopback port.
This is separate from Azure's ingress, hardware and resource split.

Each wave parked the same plan of 100 distinct signed Operator
originals behind one release barrier. The fixed route split was
34 Home, 33 Outside agents and 33 Approvals. Four workers passed
readiness first, followed by the same signed role and page preflight.
The measured `aiohttp` transport opened a fresh connector and had
capacity for all originals. Its implicit connection retry was
disabled, and there were no application retries, redirects or timed
writes. Twenty pure driver and store-witness tests passed. The
readiness and process checks used untimed connections, not worker
pinning of the actual 100 requests.

| Arm | Valid complete bodies | Strictly under two seconds | Release to valid body p50 / p95 / max, ms | Release to offer p95, ms |
| --- | ---: | ---: | --- | ---: |
| A1 | 100/100 | 100 | 811.95 / 1310.85 / 1373.81 | 19.64 |
| A2 | 100/100 | 100 | 797.23 / 1232.69 / 1303.65 | 19.21 |

| Page | A1 p95, ms | A2 p95, ms |
| --- | ---: | ---: |
| Home | 1263.39 | 1231.83 |
| Outside agents | 1255.81 | 1261.91 |
| Approvals | 1371.17 | 1263.63 |

Both arms cleared the local reference of at least 95 valid full
responses out of all 100 originals strictly under two seconds.
There were no failed or missing responses, and no measured quota
throttling in either window. Approximate driver release-to-offer
p95 was 19–20 ms, well below the full-body tail. These are common
release-to-complete-body measurements. They neither locate the
remaining delay among transport, slot admission, database and
rendering, nor establish actual simultaneous arrival at the app.
They do not qualify browser paint, hosted capacity or the separate
serial and 500-person steady gates.

Untimed signed checks exercised the exact Operator, Admin, Viewer
and Auditor access before traffic and after a cold four-worker app
restart. The independently scoped store witness verified all 26
pending cards, 25 agent ledgers, signed Audit byte hashes and all
103 session identities and revocation epochs after each wave and
restart. It excluded only the expected activity fields of signed
GETs. There were no new votes, reports or business Audit entries.
Both private databases, input material, workers and sockets were
removed. The shared preview remained ready.

The matched A1 and A2 result SHA-256 values are
`3771636daa14afb23d2249cb9f4d2dd490ba8dffab0d61ed65fb7b2e97cb91e5`
and `fba84174259ae611dec9a77830a2a7d281a93fed4631e4d55ed7b26196eeb96d`.
The aggregate comparison SHA-256 is
`905926f80986fcd4ad607e2bbb3e3f225e127d980db7bbece3ca84a13876413b`.

**Next · SS-12 · Qualify the larger mixed steady workload.** Keep
these exact 100-arrival local references and the earlier two-minute
steady references. Increase toward 500 signed people and 100 agents
with the documented pacing and exact signed receipt checks, under
explicitly recorded resource controls. Keep any local reduced arm
separate from hosted Round 4 qualification. If page tails exceed the
reference, run a separately labeled matched observer to split client
offer, ASGI arrival and actual display-slot wait before changing the
product. Preserve the full denominator and failure counts, and leave
the terminal-index rollout gates open.

## One hundred and sixty-ninth local verification pass

**SS-12 · P1 · Verify the 500-person and 100-agent steady workload.**
The exact archived `38b815a` build met the local steady reference.
All **2,000 of 2,000** original pages returned valid complete bodies
strictly under 1,000 ms. The comparison requires 1,900 of all 2,000,
plus zero failed page or Teams requests. Both failure counts were zero.
No code was changed on the measured build.

The 120-second plan started from one clock. Each of 500 distinct signed
Operators opened a page every 30 seconds, alternating among Home,
Outside agents and Approvals. Each of 100 distinct agents screened and
then reported a completed task four times. Five offline Teams decisions
were spaced across the same window. This scheduled 2,405 logical
originals and 2,805 HTTP requests at full completion. All originals
finished by 120 seconds. None was sent late, failed, or remained
outstanding. A 30-second drain was available but not needed. HTTPX
used a fixed pool of 128 and no implicit retry. Only explicitly
marked, busy agent requests could retry, at most twice. No request
needed that retry, and all 2,805 HTTP responses were read in full.

| Page | Valid originals | Offer to complete body p50 / p95 / max, ms | Due to complete body p95, ms |
| --- | ---: | --- | ---: |
| Home | 667/667 | 28.13 / 44.55 / 165.46 | 47.39 |
| Outside agents | 667/667 | 28.51 / 46.77 / 132.14 | 51.03 |
| Approvals | 666/666 | 28.45 / 45.69 / 112.11 | 47.58 |
| All pages | 2,000/2,000 | 28.38 / 45.41 / 165.46 | 48.01 |

All 2,000 pages also stayed strictly under one second measured from
scheduled release, including any driver delay. Both counts compare
unrounded timing on the full denominator. Body time ends when the
client has read the complete response. Only time from bodies that
subsequently passed the signed page and content checks counts toward
the reference. These are signed HTTP timings, not browser paint.
The HTTP body p95 was 57.10 ms for screening, 71.10 ms for run
reporting and 121.57 ms for the five offline Teams replies. Whole
screen-and-report turns had a 127.24 ms p95.

All 773 archived product files matched. Four native workers ran on
CPUs 0 and 1, a private PostgreSQL 16.16 cluster on CPU 2, and the
driver on CPU 3. PostgreSQL used an owned Unix socket only. Native HTTP
stayed on the fixture's exact loopback port. They shared a four-CPU,
16 GiB cgroup. The boundary samples recorded no quota throttling.
Sorted worker CPU time was approximately 0.51, 0.64, 21.01 and 49.62
seconds. This shows uneven CPU use in this run, but those samples do not
measure worker request assignment or locate time spent waiting. The
shared preview was not used for traffic.

Thirty-two pure tests covered fixed schedule accounting, the strict
one-second edge, incomplete bodies, permitted and refused retries,
and incomplete, duplicate or mismatched durable receipts. Untimed
signed native checks covered Operator, Admin, Viewer and Auditor access.
After the timed workers stopped, fresh restricted PostgreSQL readback
and the exact per-agent ledgers matched all 400 run reports to their
goals and episodes without false acknowledgments or partial effects.
Five distinct Teams denials matched their saved card state, decision
outbox rows and signed Audit entries, and 21 exact pending cards were
unchanged. After a cold app restart, native HTTP returned the same 21
pending cards and five exact bound denials. A second independent
restricted reconciliation reverified all 400 reports and the Teams
state. Both worker groups and the private database and fixture files
were removed. The sample preview remained ready.

The aggregate result SHA-256 is
`b721916c7422909c43faec06428dfcc562fbe910301e59af317ebb94ca4d823a`.
The evidence manifest SHA-256 is
`ced7120225740e21267ce8d85621d447a2a12d4a0b62f06caed57eb72cc6c794`.

**Remaining · SS-12 · Qualify the current build at release capacity.**
This test used 503 saved identities, five offline Teams decisions, the
previous local HTTPX transport and a shared resource budget. Azure was
not used. Keep this result separate from the hosted Round 4 run with
20,000 saved people, ten Teams decisions in the release runner, and
separate resource budgets for the 4-vCPU, 8 GiB app and 2-vCPU,
8 GiB database. The current build still needs the serial under-200 ms
pass and all target-resource checks. Preserve the 100-arrival local
references and run 500 simultaneous arrivals separately from steady
traffic. If a page tail misses, a matched observer can separate
scheduled release, native arrival and display-slot wait without
replacing the original result. The terminal-index rollout gates
remain open.

## One hundred and seventieth local verification pass

**SS-12 · P1 · Verify the local serial under-200 ms target.**
The archived `38b815a` build returned **144 of 144** valid complete HTTP
bodies strictly under 200 ms. The first four rounds separately returned
**24 of 24** under the limit, matching the release runner's operation
sequence and sample count. They are the prefix of this run, not a
second independently started or hosted run. There were no failures,
missing calls or retries in either count. No product code changed.

One native HTTP client used one signed Operator and one synthetic
reporting agent. Each round opened Home, Outside agents and Approvals,
then screened and reported a task before sending a fresh, bound offline
Teams denial. Only the three pages were warmed on the measured client.
The first screen, report and Teams call remained in the measured series.
Distinct card owners let the app keep its normal per-agent queue cap.
The 50 preflight cards included 24 measured cards and 26 pending
controls. The same-build fixture retained 503 signed identities and 100
enrolled agents, with one active Operator and one reporting agent.

| Operation | First four max, ms | All 24 p50 / p95 / max, ms | Valid and strictly under 200 ms |
| --- | ---: | --- | ---: |
| Home | 46.03 | 27.28 / 37.49 / 46.03 | 24/24 |
| Outside agents | 28.29 | 22.75 / 31.12 / 97.12 | 24/24 |
| Approvals | 38.78 | 30.68 / 38.78 / 43.85 | 24/24 |
| Screen | 63.18 | 23.88 / 32.73 / 63.18 | 24/24 |
| Report run | 61.17 | 43.08 / 47.92 / 61.17 | 24/24 |
| Teams decision | 107.16 | 44.05 / 53.28 / 107.16 | 24/24 |

The serial harness timed complete bodies before semantic validation,
then counted only valid results against all planned calls using
unrounded timings. It used HTTPX with no retry and no concurrent
timed calls. This is not browser paint or a reproduction of Azure's
ingress or shared listener. All 773 archived files matched. Four
per-worker listeners ran on CPUs 0 and 1, private PostgreSQL 16.16 on
CPU 2 with a Unix socket only, and the driver on CPU 3. They shared the
four-CPU, 16 GiB cgroup. No quota throttling was observed in the
measurement window.

Thirty-nine pure tests covered the raw 200 ms boundary, missing and
invalid responses, mismatched receipts, duplicate or missing signed
Activity notes, and mutation-free baselines. Signed role and page
preflight ran outside the stopwatch. A fresh restricted reconciliation
matched all 24 run reports to their exact goals, episodes and per-agent
replay ledger. All 24 Teams denials matched delivered outbox receipts,
signed decision entries and separate signed Channel Activity entries.
None of the 26 pending controls changed. After a cold app restart the
native HTTP readback returned those 26 pending rows and all 24 exact
bound denials. Independent store reconciliation then reverified the
reports and decisions. The worker groups, private cluster and sockets
were removed. The sample preview remained ready.

The aggregate result SHA-256 is
`00507d4fcc49eb54a00e19532016a85cf6afc19fa400bf93effb3c85d5f01778`.
The evidence manifest SHA-256 is
`d4fa47517f9e0e7ff3c4a4ed96df649e80d9b6e0a598216e41f1d25211580cbb`.

**Remaining · SS-12 · Separate heavy arrivals from hosted qualification.**
Keep the current-build serial, steady and 100-arrival local results as
references. A 500-arrival observation on the same build can check
whether the worst page still spends most of its time waiting for a
display slot. Record the untouched baseline and any separate observer
before choosing a product change. Keep browser paint independent from
HTTP latency. The hosted checks still need the release runner, 20,000
saved identities, the kit's separate app and database resource caps
and the deployed listener. The terminal-index rollout gates remain
open.

## One hundred and seventy-first local verification pass

**SS-12 · P1 · Find what holds up 500 simultaneous signed page arrivals.**
The same archived `38b815a` build returned all 500 valid pages in both
fresh runs. Overall p95 was 6.48–6.67 seconds. Home was the slowest
route by p95 in both. A third, separately instrumented run found that
waiting for a display slot accounted for a median **96.3%** of client
time among the 25 slowest paired requests. That locates the queue in the
observed run. It does not show that increasing the slot limit would help.

| Arm | Valid originals | Under two seconds | Overall release to valid body p50 / p95 / max, ms | Home p95, ms | Outside agents p95, ms | Approvals p95, ms |
| --- | ---: | ---: | --- | ---: | ---: | ---: |
| Untouched A1 | 500/500 | 120 | 3694.02 / 6484.40 / 6821.92 | 6613.08 | 6365.70 | 6501.83 |
| Untouched A2 | 500/500 | 115 | 3895.00 / 6674.25 / 7047.91 | 6842.35 | 6674.25 | 6617.61 |
| Separate observer | 500/500 | 119 | 3769.66 / 6533.32 / 6882.77 | 6562.65 | 6506.41 | 6370.77 |

The two-second counts for 500 arrivals are descriptive. Round 4's
two-second speed gate applies to 100 arrivals, not this diagnostic.
Each run used one common release for 500 distinct signed Operators,
with 167 Home, 167 Outside agents and 166 Approvals originals. A new
aiohttp connector supported 512 connections, with no redirects, no
implicit retry, no pinned measured connections and a 20-second
deadline. There were no failed, missing, replaced or late originals.
The fixture held 100 enrolled agents and 26 pending cards. Timed
traffic was page reads only, not a mixed write or Copilot workload.

The observer joined all 500 valid client bodies to native worker
timings on the same host clock. All four workers reached four occupied
display slots. P95 was 91 ms from release to client offer, 137 ms from
offer to outer ASGI entry, 6.20 seconds waiting for a display slot, and
408 ms holding the slot. The 96.3% tail share uses each request's own
slot wait and client duration from offer to full body. The separate
p95 values do not add up to one request. The observer measured
application entry, not wire arrival, and did not isolate rendering,
database or authorization within the slot. Its overall p95 fell
between the two untouched runs. It did not replace either result.

All 773 archived files matched. Four native app workers ran on two
pinned CPUs, PostgreSQL 16.16 on a third using a private Unix socket,
and the driver on a fourth. The four-CPU, 16 GiB budget was shared.
The two untouched runs used 12.59 and 13.10 worker CPU-seconds around
their windows without observed cgroup quota throttling. These are
boundary samples, not per-route CPU profiles. Browser paint and the
hosted Azure resource split were not measured.

Thirty-four pure tests covered fixed arrival accounting, complete and
failed body validation and the read-only store proof. Four observer
tests covered semaphore delegation, cancellation, clean shutdown and
paired aggregation. Signed role checks and a fresh store witness
verified all 26 exact approval bindings, 100 ledgers, 503 session
identities and revocation epochs, and 391 signed Audit rows after each
wave and again after cold app restart. Only expected session activity
fields were excluded from equality. There were no new votes, reports,
goals or business Audit entries. The private workers and database
were removed. The sample preview remained ready.

Result SHA-256 values for A1, A2 and the observer were respectively
`567cf75fd2b384c89a40a3af97df94adfe0f9f633c42cc05965b7e4697ef8b87`,
`35644d065794e39613db3177df162a1cd8c2075a73a26f48de28d70571cd3bb4`
and `c17ab811f826f4b7e4714472f9ec2523a678ed4ad9ca0015655b937181399284`.
The aggregate evidence manifest SHA-256 is
`1198fcadea24918f8c7078cbe1cedf861af5eff6e9cb8e70103853479cd96e20`.

**Next · SS-12 · Reduce work while a page holds its slot.**
First profile the strict 100-agent roster path shared by Home and
Outside agents. Separate PostgreSQL wait, trust and sidecar decoding,
row construction and the Outside agents template. Also retain the
Approvals control so a faster roster does not hide a slower queue.
Earlier measurements used smaller rosters and do not locate that
work at 100 agents. If there is material removable CPU cost, measure a
small change against both untouched workload orders while keeping
authorization, fresh trust checks and exact record visibility intact.
Compare browser paint separately. The hosted release and
terminal-index rollout gates remain open.

## One hundred and seventy-second local verification pass

**SS-12 · P1 · Measure CPU while signed pages hold a display slot.**
The exact `38b815a` archive returned all 500 valid complete bodies in a
fresh untouched arm and a separate profiled arm. Overall p95 was
7.054 seconds untouched and 7.072 seconds profiled. There were no
retries, failed or missing bodies, or observed quota throttling.
The added timings do not establish a product speed change.

Each arm kept the previous signed arrival shape and resource budget.
Five hundred Operators released 167 Home, 167 Outside agents and 166
Approvals reads together. There were 100 enrolled agents and 26 pending
approval cards. Four native workers used two pinned CPUs, the driver
used its own CPU, and private PostgreSQL 16.16 used its own CPU and an
owned Unix socket. All 773 archived files matched. No real provider,
browser paint or Azure resource qualification was part of this test.

The profiler joined all 500 accepted originals to ordered native
stamps across four clean worker shutdowns. Each page had its exact
synchronous handler and top-level template measured once. These are
median milliseconds of thread CPU, except the last column. Child
measurements nest inside their parents and are not additive.

| Route | Handler CPU | Exact Jinja render CPU | Strict roster read and assembly CPU | Approval preparation CPU | Roster query client wall |
| --- | ---: | ---: | ---: | ---: | ---: |
| Home | 15.90 | 1.30 | 2.83 | 3.24 | 5.90 |
| Outside agents | 16.75 | 7.10 | 3.93 | — | 4.61 |
| Approvals | 18.74 | 4.02 | — | 8.73 | — |

Home's approval number is its own section builder. The full
Approvals number includes card preparation, audit notices and viewer
context, so these are different operations. The roster query column
is elapsed time inside the PostgreSQL client cursor call. It is not
server CPU or an isolated measure of database execution. Within the
strict roster, managed JSON decoding took 0.71–0.75 ms and enrollment
JSON decoding took 0.66–0.73 ms of median CPU. Projecting the roster
rows took 0.85–0.91 ms. Outside's separate roster sorting and display
model at 0.37 ms is not the same cost as its 7.10 ms template.

Two scratch candidates kept the strict inputs and failure behavior.
Rebuilding the managed JSON object with a faster common path saved
0.011 ms in one order and lost 0.009 ms in reverse on an exact
100-agent synthetic document. The old duplicate loop still supplied
the same error when needed. Returning the already validated enrollment
dictionary instead of copying it had a paired median advantage of
0.002 ms at 100 rows in the sealed rerun, with both faster and slower
pairs. Neither result warrants a product patch or a full 500-page
candidate comparison. There was no weakening of trust, validity
checks, visibility, session revocation or current authority reads.

The two native arms each reverified the same 26 bound pending cards,
100 ledgers, 503 session identities and revocation epochs, and 391
signed Audit rows after the wave and after cold app restart. No
business write was timed. Thirty-four pure burst and storage tests,
three profiler tests, and 34 decoder tests passed. The private
workers, database and profiler data were removed. The sample preview
remained ready.

Baseline and profiled result SHA-256 values were
`701b2096147e4a3e85b78996dc6662aa7ed229b9eb13b905676af668567e7556`
and `83c5bb84297cace6fe01c640a61e7224096d056f6ce9240eeb2fb3f1236d2842`.
The aggregate evidence manifest SHA-256 is
`6ea65deb4878cbf65767f806bca66f23f0f80a84bd110964b5d95deffff8890e`.

**Next · SS-12 · Reduce a measured presentation cost.** Split the
8.73 ms Approvals context into card validation and binding work,
redaction, current decision notices and viewer context before picking
a change. Keep the signed exact-review and mutation refusal rules
unchanged. Measure the real 100-row loop separately from the Outside
agents page shell. A rendering candidate must preserve exact rows,
filter counts, record links and role-specific controls. Use the
untouched workload and both paired orders only when there is
measurable CPU to remove. The hosted release and terminal-index
rollout gates remain open.

## One hundred and seventy-third local verification pass

**SS-12 · P1 · Locate work inside Approvals preparation.**
The exact `38b815a` build returned **500 of 500** valid bodies in a new
approval profile. It kept the same signed workload and compared with
the retained untouched baseline, not a re-run of the baseline.
Overall p95 was 6.976 seconds in the profile and 7.054 seconds in
the untouched run. This difference is not a product improvement.
No product code changed. There were no failed, missing or retried
requests, or observed quota throttling.

The profile joined all 166 Approvals, 167 Home and 167 Outside agents
calls to the correct worker and matching response. Approvals had 26
fresh, bound, single-quorum outside-agent cards and no decision
outbox rows. It checked exactly 26 safe card decodes per response,
52 outer redaction calls, and one each of the grouped notice and
viewer-progress paths. Two separate PostgreSQL reads remained in
place. Queue authorization and the existing page-local reuse of
secret scans operated unchanged.

| Approvals phase | Median thread CPU, ms | Median elapsed wall, ms |
| --- | ---: | ---: |
| Full queue preparation | 12.46 | 94.54 |
| Decode 26 bound cards | 8.64 | 38.94 |
| Validate cards, inside decode | 8.00 | 35.91 |
| Recompute and compare the card commitments | 0.73 | 0.90 |
| Label redaction during validation, including its scans | 2.51 | 10.09 |
| Direct scans of card mapping fields | 1.38 | 3.14 |
| Outer action and scope redaction | 0.47 | 0.59 |
| Check current decision notices | 1.43 | 27.05 |
| Prepare viewer progress and notes | 1.27 | 18.84 |

These timings come from the instrumented arm. Phases nest and the
medians must not be added. The digest span measures computation of
the binding digest. The decision-notice and viewer timings include
the relevant client database calls and are not PostgreSQL server CPU.
Home's own approval redaction took 0.08 ms of median CPU in this
profile. The Outside agents template remained a separate control at
6.76 ms median CPU. A new outer redaction memo would not address the
main Approvals work.

**Scratch comparison.** The existing scanner already reuses results
by exact text within a display. The candidate let an unchanged regex
run only when its proven required case-sensitive literal was
present. Patterns without such a guard and changed pattern lists
fell back to normal scanning. It preserved matches, spans,
redacted output and refusal behavior in 171 synthetic cases covering
all 23 active formats. On a representative 26-card projection using
the archived code, median paired CPU savings were **1.47 ms** in the
first order and **1.46 ms** in reverse. This was an in-process
comparison with no database or HTTP. At those savings, the 166
Approvals calls account for about 0.24 worker CPU-seconds in this
burst, not a measured whole-platform speedup. Keep the experiment
unshipped and avoid changing redaction solely on this result.

All 773 archived product files matched. Four native workers ran on
two pinned CPUs, with PostgreSQL 16.16 and the driver on separate
cores inside the same shared four-CPU, 16 GiB cgroup. Thirty-four
pure workload and storage tests, four profiler tests and five
candidate parity tests passed. Scoped native checks and an independent
read verified the same 26 bound cards, 100 agent ledgers, 503 session
identities and revocation epochs, and 391 signed Audit rows after the
wave and after cold app restart. The private workers, database and
profile files were cleaned up. The sample preview remained ready.
This does not verify browser paint, Azure resource limits or real
identity and Teams services.

The approval profile SHA-256 is
`7021ca42e14f7c39f4a1b1eb27fcaa3dcaa0a00a2057615fec034fea6e1b5f10`.
The scratch comparison SHA-256 is
`5ea7cd1af32c296f4a7caaf227e448e1907d55bb3ca42f82b8543e696cf516b3`.
The evidence manifest SHA-256 is
`de4704f3fd586a897c3449319435f5a46f54b1d126938df38e1525b7c59583f9`.

**Next · SS-12 · Find a larger change without weakening verification.**
Separate the 100-row Outside agents loop from its page shell to
measure removable display work. Preserve exact rows, filtering,
record links and role controls before any candidate comparison.
Retain the approval scanner evidence for a later controlled native
comparison if there is enough combined savings to move the burst.
Keep canonical binding validation, fresh eligibility and Audit
checks out of display shortcuts. Existing repeated-marker and
combined-vote query trials did not hold up in both orders. The
hosted release and terminal-index rollout gates remain open.

## One hundred and seventy-fourth local verification pass

**SS-12 · P1 · Measure and simplify the 100-row Outside agents render.**
The archived `38b815a` profile returned **500 of 500** valid complete
bodies. It joined all 167 Outside agents requests to exactly one
complete 100-row roster loop each. That inner loop used **4.70 ms**
median thread CPU and 20.66 ms median elapsed time. Whole Outside
agents Jinja rendering used **7.10 ms** median CPU. In the paired
requests, the loop accounted for **68.2%** of Jinja CPU at the
median. The remaining template and route costs cannot be calculated
by subtracting unrelated percentiles.

| Native route / phase | Median thread CPU, ms | Median elapsed wall, ms |
| --- | ---: | ---: |
| Outside agents synchronous handler | 16.21 | 94.24 |
| Outside agents roster projection | 0.36 | 0.37 |
| Outside agents full Jinja render | 7.10 | 32.87 |
| Outside agents actual table loop | 4.70 | 20.66 |
| Home Jinja control | 1.29 | 4.43 |
| Approvals Jinja control | 3.92 | 15.76 |

The compiler probe timed only the original loop and did not render
the template twice, add per-row timers or change escaping. All four
workers shut down cleanly. Compared with the retained untouched
7.054-second p95, the profile's overall p95 was 6.791 seconds.
The difference is variation between untouched and instrumented runs,
not a product improvement. There were no failed or missing bodies,
retries, or observed quota throttling.

**Scratch candidate.** Use item lookups for the roster's known plain
row dictionaries and compute fallback lifecycle labels only when
needed. This removes failed attribute lookups before retrieving the
same fields. It does not hide rows, change query filters or counts,
change permissions, or render speculative controls. The exact
archived table body used the native filters and autoescaping. Its
100-row Operator-shaped input had 74 added and 26 connected agents.
The broader panel comparison and six contexts verified byte equality
for rows, escaping, state, admin controls, filtering and unavailable
platform status. Missing optional fields and lifecycle text that
resembles a dictionary method were covered. The identity object's
own attribute access was left unchanged.

| Candidate | Paired process CPU saved, stock first | Paired process CPU saved, candidate first |
| --- | ---: | ---: |
| Item access plus lazy lifecycle text | 1.78 ms | 1.82 ms |
| Same change plus six row-local aliases | 1.52 ms | 1.58 ms |

The simpler variant cut isolated body-render CPU by 46–49% in the two
orders. Extra local aliases did not improve on it in their own
comparison. These are warmed in-process render measurements, not
native HTTP or browser results. At the measured saving, 167 roster
pages account for about 0.30 worker CPU-seconds in the 500-request
wave if the gain transfers. Keep the simpler version as a staged,
reviewable patch. It applies to the exact archive and to the
current workflow checkout without changing the shell or static
script wiring. It has not been applied to product code or deployed.

The same signed, PostgreSQL-only fixture used 500 distinct operators,
100 enrolled agents and 26 pending cards on the existing shared four
CPU and 16 GiB limits. All 773 archive members matched. Thirty-four
pure harness and store tests, six profiler tests and ten independent
candidate tests passed. After the wave and after a cold application
restart, the role checks and independent store proof reverified the
same bound approvals, ledgers, 503 session identities and revocation
epochs, and signed Audit rows. No business writes were timed. Private
runtime data and workers were removed. The sample preview remained
ready. Browser paint and Azure release qualification were not
measured.

The row profile SHA-256 is
`72ca76fbf9fe568aeb3facc15b85d5b778a49338c2497aa85e4c723d921add48`.
The scratch comparison SHA-256 is
`37e04ffc4ebd165ba8be8974d5f655b617493319f605f5ff29383eca7736dfb8`.
The unapplied patch SHA-256 is
`59723840452546bf301c7c9414254464791c20dcc4376224d9852eba06dc51d5`.
The evidence manifest SHA-256 is
`7150df5a395d6761b3e9004b2f5b5ebf1f537697d3370ea68edd8e3f9bb46020`.

**Next · SS-12 · Verify the small render patch on signed native
requests.** Compare stock and the staged simpler template with no
profiling in the request path. Check actual HTTP and complete
worker CPU on a 100-row Operator roster, plus sparse and
Administrator parity with exact rows, controls and links. Check the
role-specific browser workflow and cold startup before promotion.
Do not repeat a full 500-arrival experiment for this patch alone
unless the native evidence makes that comparison useful. Keep the
separate approval scanner result as evidence, not a rollout. Any
decision to show fewer records initially changes the workflow and
is separate from this exact-output patch. Hosted speed and
terminal-index rollout gates remain open.

## One hundred and seventy-fifth local verification pass

**SS-12 · P1 · Check whether the Outside agents render patch helps
the actual app.** Keep the stock renderer. Although isolated table
rendering improved in the earlier test, the candidate's native
HTTP p95 and whole-worker CPU were higher in both paired orders.
The candidate was not promoted and no product files changed.

| Arm in run order | Version | Complete verified bodies | Full-body HTTP p50 / p95 / max, ms | Worker CPU per original, ms |
| --- | --- | ---: | --- | ---: |
| A1 | Stock | 64/64 | 25.49 / 36.26 / 41.35 | 23.40 |
| B1 | Candidate | 64/64 | 27.30 / 38.58 / 104.22 | 24.93 |
| B2 | Candidate | 64/64 | 25.82 / 42.08 / 44.83 | 24.81 |
| A2 | Stock | 64/64 | 24.84 / 35.90 / 39.15 | 23.45 |

Candidate p95 was 2.31 ms higher when tested second and 6.18 ms
higher when tested first. Whole-worker CPU per original was
respectively 1.52 ms and 1.36 ms higher. No original was retried,
replaced, excluded or lost. These short, paired observations are a
reason not to advance this candidate. They do not establish why
whole-page results diverged from the isolated Jinja rendering test.

The four arms used fresh native app processes and the same strict
encrypted PostgreSQL fixture on a private Unix socket. The verified
773-file stock archive was `38b815a`. The candidate differed only
inside the sealed roster table loop. Four loopback workers ran on
two pinned cores, with one each for PostgreSQL and the driver,
inside a shared four-CPU and 16 GiB cgroup. There were 16 warm serial
GETs per worker in each arm after setup and preflight. Independently
owned worker connections and kernel CPU counters were checked outside
the timed calls. Actual compressed HTTP bodies were read in full.
No request-path profiling, real provider traffic or observed quota
throttling occurred. These are local warm page timings, not the
500-arrival workload, browser paint or hosted release qualification.

All 256 timed table bodies matched. Six signed full-page cases also
matched across modes after normalizing only the verified CSP nonce
and the bounded signed session clock. They covered the full roster
for Operator, Administrator and Viewer and the Operator's 26-row,
one-visible-row and empty filters. Global totals, exact View and
Connect targets, safe escaping and role controls remained the same.
The one-visible-row filter was backed by the same 100-agent
enrollment set, not a separate sparse database. Separate read-only
checks verified the anonymous redirect and the Administrator-only
enrollment review.

After a cold candidate app restart, guarded Chromium repeated the
signed filters and exact native Connect and scorecard navigation.
Copilot found the same agent and opened the same scorecard.
Administrator controls remained visible and Viewer could not
open Approvals. No write request or off-origin request was
attempted. The browser closed cleanly. This is workflow evidence,
not browser timing. Forty-one scratch harness tests passed.
Independent reads reverified all 26 bound pending cards, 100 agent
ledgers, 503 session identities and revocation epochs, and 391 signed
Audit entries. The private app workers, browser and database were
removed. The sample preview remained ready.

Native result SHA-256
`64a7373fcdd1308833435458329e5d736929850157598cb4a2b751f01c42d105`.
Paired comparison SHA-256
`54916d9214bcc5f0f9f2e16b4e9ab75fd61ab55eb245c70f7134399272c5445d`.
Browser evidence SHA-256
`63567b38decd762639203a936e9d84069823c0d14247911764934cb1e4d84e2d`.
Evidence manifest SHA-256
`ae9e193386872537845486948945492ca8dda21c3a3246a316ada3746535b355`.

**Remaining · SS-12 · Target larger savings with a workflow
decision.** Do not re-run the rejected syntax patch to replace these
results. Reducing the initial roster payload, such as showing one
page of rows while retaining full-set filters, counts, search and
exact links, changes the user workflow. Confirm that direction before
implementation. Keep work on unchanged workflows and the existing
hosted and terminal-index verification gates independent of that
decision.

## One hundred and seventy-sixth local verification pass

**SS-06 and SS-12 · P1 · Reuse one validated card in exact approval reads.**
An eligible approver can still open the same saved request in Approvals or
Copilot, see the required action, and distinguish a card ready for a decision
from one whose final decision is waiting for Audit. A Viewer must still be
refused. A read must not alter the request, vote, Audit entry or receipt.

The native exact page and Copilot exact GET now each decode a valid ordinary
screened card once instead of twice. Only a successful decode tied to the same
saved detail is reused in that read. A failed decode, legacy detail or changed
detail takes the existing fallback. The fresh expiry check, current Audit
status, permissions, binding, conditional reads and decision writes remain
unchanged. The full queue and roster layout are unchanged.

**Automated.** Both signed baseline tests observed two decodes and passed
with one after the change. Twelve new tests cover the native and Copilot reads,
including a transient first-decode failure, changed detail, expiry during a
read, and the existing Audit-pending response. The full default and
secure-default suites each passed 5,920 tests with 386 skipped. Ruff and
whitespace checks passed. The changed build was not tested on live PostgreSQL.

**Manual and Copilot browser paths.** The offline wheel started on strict,
encrypted SQLite with a required Audit signer and a disposable signed
fixture. In guarded Chromium the approver opened the exact unvoted and
Audit-held cards natively, found both in Copilot, and followed each link to
the same native card. The unvoted card retained its controls. Neither entry
point showed decision controls on the Audit-held card. Viewer received 403 on
both native and Copilot reads. Exact native pages retained private no-store,
no-referrer and the narrow CSP. No exact review URL was sent as a Referer and
there were no unexpected writes, off-origin requests or full queue loads.
The browser evidence qualified after bounding the driver's response and
shutdown waits. It is not a browser latency measurement.

**Clean install and restart.** An isolated install from the offline wheel
became ready, was stopped, and became ready again from the same encrypted
store. The two signed roles repeated the same browser checks after restart.
The two encrypted approval rows, retained terminal Audit intent, signoffs,
enrollment files and signed journal matched before and after both reads.
The private listeners, browser profiles and runtime data were removed. The
existing sample preview on port 3000 remained ready and was not changed.

**Local latency.** Each arm used a fresh single-worker process and the same
SQLite data and signed session. Each route had 32 serial complete HTTP reads
per arm after four warmups. The four arms ran stock, candidate, candidate,
stock. Bodies matched across arms, after normalizing only the verified CSP
nonce and bounded session clock in the native page. A separate check in each
arm verified the held card and Viewer denial. There were no missing or retried
originals, session row changes or observed CPU quota throttling.

| Exact read | Full-body p95, stock then candidate | Full-body p95, candidate then stock | Worker CPU per read, stock then candidate | Worker CPU per read, candidate then stock |
| --- | ---: | ---: | ---: | ---: |
| Native | 12.89 → 8.40 ms | 9.16 → 14.30 ms | 7.82 → 7.00 ms | 7.13 → 9.41 ms |
| Copilot | 11.66 → 12.48 ms | 12.73 → 17.10 ms | 8.51 → 8.26 ms | 8.92 → 10.62 ms |

The native p95 fell in both orders. Copilot p95 was mixed despite the one
fewer decode. This is a small local serial trial, not evidence that release
or hosted speed targets are met. The product commit is `ab3bba4` on the local
branch `codex/exact-approval-decode-reuse`, based on `38b815a`. It has not been
merged, deployed or loaded into the shared preview.

Signed browser report SHA-256
`08d68aa452068db8cd024bbea99969b622f5540b48d6c01e303c3b3757b1daeb`.
Direct HTTP and CPU report SHA-256
`840afbb8ebf5c93ad639cc27984428aa8472934c708c929b645986e004ace675`.
Evidence manifest SHA-256
`7a222f0545b3db60bf4520ed3992b44f194f556f7c0dbd03c9939c780d6920ab`.

**Remaining.** Keep the broader load, hosted release and terminal-index
verification open. The initial Outside agents roster layout still needs a
separate scope decision before changing which rows are shown on first load.
Keep further verification on unchanged workflows independent of that choice.

## One hundred and seventy-seventh local verification pass

**SS-08 · P1 · Keep a newer Settings draft when a previous save finishes.**
An administrator can make another edit while a confirmed Save or Reset is
waiting. The original acknowledgement updates the saved source and schedule
truth, not the newer text, number, selection or checkboxes. The row says the
confirmed change was saved and that the newer draft was not. A new Save still
requires its own confirmation. An edit during confirmation requires a fresh
review before any request. Cancellation stays write-free and returns keyboard
focus to the opener. Unconfirmed delivery still requires reloading to check
what was saved. The per-section Settings layout and server authority are unchanged.

**Automated.** The original controller overwrote a newer text, number or
checkbox draft in three delayed-response cases. The platform schedule listener
also repainted its master select even though the row had kept a draft. Six new
controller cases cover those paths and drafts changed during both Save and Reset
confirmation. All 15 controller cases passed, including earlier cancellation,
refusal, retry and uncertain-delivery coverage. The full default and secure-default
suites each passed 5,920 tests with 386 skipped. Ruff and whitespace checks passed.
An acknowledged schedule value
still updates the pending-check indicators and the scope of the next platform
review without repainting the user's newer draft.

**Manual and Copilot browser paths.** On an installed offline wheel, a signed
Administrator used the section navigation and Copilot's exact Drift settings
link. Both opened one native section. Copilot did not edit anything. Cancel
returned focus and wrote nothing. The driver paused delivery of actual native
HTTP acknowledgements after the app had saved. The save to 17 left the newer
21-day draft intact. The reset to 14 left the newer 27-day draft intact. Each
newer value only took effect after its own confirmation. A separate read checked
saved values while the drafts were still in the form. Viewer received 403 from
native Settings, the settings API and Copilot lookup. There were no off-origin
requests, unexpected writes or browser errors.

**Clean install and restart.** Two fresh app processes became ready from the
same strict SQLite workspace with a required Audit signer. Cold browser reads
showed 27 days with no extra writes. Independent offline readback found only the
expected setting override, unchanged deployment configuration and four signed
entries from the fixture Administrator. The signed histories matched before
and after restart. The disposable signed fixture, private browser and workers
were cleaned up.

**Try it.** The existing sample preview on port 3000 was left unchanged. A
separate preview of this build is ready in the Cloud desktop at
`http://127.0.0.1:18076/settings#section-drift`. It uses six synthetic agents and
isolated data. Start with **Learning period**, change it, and choose **Save**.
Cancel to see the form return focus without saving. With the browser's network
throttling enabled, confirm a change and type another value while it is saving.
The newer value should remain in the form and require a new confirmation.

The product change is `375889a` on local branch `codex/settings-draft-recovery`,
based on `ab3bba4`. Neither the shared sample preview nor any hosted environment
was changed. Real platform providers and PostgreSQL were not exercised by this
verification. Signed browser report SHA-256
`1b97fd6246b47514ba680cd3520b659e90eb5ec0b0646e2456df1873345b1415`.
Evidence manifest SHA-256
`b5adfc1d97aadea856d621ac159e27caa6e05b0657f25feed16cd15eb6eb385b`.

**Next · SS-09 · Verify exact Drift navigation from the existing Agent lookup.**
The current panel opens the scorecard and connection guide. Native Home can
already land on the exact agent's Drift section. Reuse that destination without
adding a data read or provider action to Copilot. First guard the exact Agent
lookup against late replies after edits, context changes and browser restoration.
Check two same-name records, Viewer permissions, hidden and foreign-workspace
refusal, and same-page fragment navigation without covering the result.

## One hundred and seventy-eighth local verification pass

**SS-09 · P2 · Open the exact agent's Drift section from Copilot.**
Someone who can read an enrolled outside agent can open its native **Behaviour
and configuration changes** section from an exact Agent lookup. Agents with
identical labels must open different scorecards by ID. Copilot must not preload
or copy findings, add controls, or open a link after an unsuccessful, stale or
inaccessible lookup. The native scorecard still governs the read and actions.

**Implementation and automated evidence.** The panel builds a fragment link
from the existing validated scorecard URL. This adds no endpoint, API field,
provider call or write. Agent lookup now checks the latest input and request
generation before showing a result, including a delayed access response.
Restoring a cached page that includes the link clears that result and requires
looking up the agent again. A plain link activation on the same scorecard
closes the panel and follows the native fragment without replacing the
page. The target is a named, focusable region. The older panel without
this link is still supported.

The baseline controller test was red because it did not offer the exact link.
Five new cases cover canonical links, malformed and untrusted response data,
input changed away and back, denied or failed lookup, stale replies after
browser restoration, and same-document activation without a write. A neighboring
fixture explicitly exercises the older panel without the optional link.
All 33 focused Node controller checks passed. The full default and
secure-default suites each passed 5,920 tests with 386 skipped. Ruff and
whitespace checks passed.

**Native and Copilot browser paths.** A signed Viewer reached the same native
scorecard from Outside agents and from Copilot. Two agents shared the same
label. Their distinct IDs opened the target with the saved version finding and
the neighbor with no baseline. Keyboard activation on an already-open scorecard
closed Copilot, focused the visible Drift region and did not reload the document.
A narrow viewport also reached the right section from a different page. The
Viewer's native Drift controls stayed disabled. A signed Auditor with Outside
agents hidden did not see the Agent option and received 403 on the native and
Copilot routes. A missing-agent lookup returned 404 and left no stale link.
Copilot did not preload the native scorecard, include findings, or make any
business write or off-origin request. Driver-only assertions were tightened
against actual rendered cell, label association and selector semantics before
the passing run. No product bytes changed after packaging.

**Clean install and restart.** The offline wheel became ready from a strict
SQLite fixture with a required Audit signer. A second app process repeated the
same signed workflow on the same saved records. The two enrollment records,
Trust, drift history, visibility settings and signed Audit file hashed the same
before and after both starts. The isolated signed test service and browser
were cleaned up. Real providers and PostgreSQL were not used in this pass.

**Try it.** In the Cloud desktop, open `http://127.0.0.1:18077/`. From Copilot
choose **Agent**, enter `resort-concierge` and choose **Find agent**. Then choose
**Open behaviour and configuration changes**. The local preview uses six sample
agents and does not change the earlier previews on ports 3000 and 18076.

The product change is `11c9a09` on local branch `codex/copilot-agent-drift`,
based on `375889a`. It has not been merged or deployed. Signed browser report
SHA-256 `0cf42db102322b8890c946c83253be21abdf22957b8a51de23a87975b2a6c192`.
Evidence manifest SHA-256
`ec93a56abc7c1e02646c7382b253fcdae8454ef75d34a489f3584a208fe36efc`.

**Next · SS-12 · Qualify a duplicate Trust read on Administrator Home.** The
PostgreSQL roster already validates the Trust record, then the key-expiry
section fetches and validates it again for two display fields. Evaluate reuse
only after a successful request-local roster read. Check the same role, tenant,
fallback and next-GET freshness, and leave key enforcement untouched. Use signed
Administrator Home for measurement and Operator Home as a no-change control.
This is a local candidate, not evidence about the larger burst or hosted gates.

## One hundred and seventy-ninth local verification pass

**SS-12 · P1 · Reuse one successful Trust read on Administrator Home.**
An eligible Administrator must still see the same exact expired and expiring
keys, in the same order, with no warning for revoked or out-of-window keys.
An Operator must not receive the key-warning section. Unavailable Trust must
still give an error, and the next request must see a newly committed change.

PostgreSQL Home already obtains a strict Trust snapshot together with the
roster. The candidate projects only unrevoked expiry dates from that exact
snapshot for the Administrator display, without a second Trust fetch and
parse. The projection is private to the request. It does not modify key
validation or enforcement, include tokens, or make Operator calculate a key
projection. SQLite still takes the original strict Trust path. The warning
window and display clock remain separate from the roster snapshot.

**Automated.** A signed Administrator baseline test correctly rendered the
warning but recorded both the batched Trust read and a second named read.
Six regressions now cover next-GET changes, Operator scope, Drift disabled or
unavailable, independent fallback after a failed combined read, strict Trust
refusal and recovery, and the original two SQLite reads. The focused tests
passed in both security postures, with PostgreSQL document I/O simulated for
those cases. The full default and secure-default suites each passed 5,926 tests
with 386 skipped. Ruff and whitespace checks passed.

**Real PostgreSQL statements.** In a separate untimed signed Home test on
private PostgreSQL 16.16, an Administrator went from one batched and one exact
standalone Trust statement to one batched statement. Operator stayed at one
batched statement with zero standalone Trust reads. The observer counted only
completed statements for the fixture workspace and printed no SQL values.

**Local latency.** Four fresh native workers ran in stock, candidate, candidate,
stock order against the same 100-agent restricted PostgreSQL fixture. There were
32 warmed, original full-response reads for Administrator Home and 16 for
Operator Home per arm. All response bodies matched after normalizing only
Home's verified signed session clock. The timing used no data-path probes,
retries or replacement requests. There was no observed CPU quota throttling.

| Arm | Admin HTTP p50 / p95 / max, ms | Admin worker CPU per read, ms | Operator worker CPU per read, ms |
| --- | ---: | ---: | ---: |
| A1 · Stock | 21.38 / 40.69 / 41.79 | 21.95 | 16.16 |
| B1 · Candidate | 21.01 / 43.10 / 46.90 | 21.35 | 15.97 |
| B2 · Candidate | 23.87 / 45.13 / 47.42 | 22.93 | 18.10 |
| A2 · Stock | 22.49 / 58.05 / 69.27 | 24.34 | 15.45 |

Administrator whole-worker CPU fell by 0.59 and 1.41 ms per original in the
paired orders. Administrator HTTP p95 was mixed. Operator is a no-change
control, not a workload for which this change claims a speedup. The proven
improvement is one fewer database read and lower local worker CPU in these
two orders. This is not a browser timing, mixed burst or hosted qualification.

**Native browser and cold startup.** In guarded Chromium, the signed Admin saw
all three warnings with the expected dates, severity and order, then opened
an exact agent scorecard without touching key controls. Revoked, far-future
and foreign-workspace synthetic agents were not included in warnings. The
signed Operator loaded Home without the warning section. There is no separate
Copilot key-warning action in scope for this display. Both roles repeated the
same workflow after an installed app cold restart. The scoped Trust, roster
and signed Audit witnesses matched. The isolated app, browser and database
were removed. No external request or business write occurred in the browser.

The product change is `257c4df` on local branch `codex/home-key-snapshot`, based
on `11c9a09`. It was not merged or deployed. The existing SQLite sample previews
on ports 3000, 18076 and 18077 remained ready and unchanged. Those previews do
not demonstrate the PostgreSQL-specific speed change.

PostgreSQL, browser and latency report SHA-256
`92f630882cd3612b001e7f8e79f53486e63cea587555d389c73af9dea56a0460`.
Evidence manifest SHA-256
`d90689a4db71dfbfad192c65a001eb816a60437ecc0d97a8e778cd9adc6e8877`.

**Remaining.** Keep the simultaneous 500-arrival and hosted targets open. A
next unchanged-workflow performance candidate is the already staged Approvals
card scanning reduction from the 173rd pass. Qualify it on native queue reads
with votes, expiry, Audit fallback and full response parity intact. The first
roster page layout remains a separate scope decision.

## One hundred and eightieth local verification pass

**SS-06 and SS-12 · P1 · Keep protected approval scans unchanged.**
The staged literal prefilter was not promoted. The earlier comparison ran the
alternate scanner anywhere the approval display's scan cache was active.
That context also covers structured card validation. Mapping-field integrity
checks would therefore take the shortcut too, even though the page is read-only.
The earlier timing cannot establish a presentation-only gain. No product files
changed, and there was no candidate native timing or deployment.

**Observed on the current installed build.** Eight signed Operator visits to
the real PostgreSQL queue passed through the stock scanner. All 26 card decodes
per page ran while the display cache was active. The median page contained 442
validation scans, including 293 cache hits, and 26 outer label scans. Validation
scan CPU took 3.17 ms at the median. Outer-label scanning took 0.42 ms with the
observer installed. This is an upper bound on the observed scanner work a
strictly outer-label shortcut could remove, before any shortcut overhead. Queue
preparation measured 9.30 ms median thread CPU. These observations do not show
that a separate label scanner would speed up the native page. Nothing was logged
from the scanned text or returned matches.

**Uninstrumented reference.** The same exact stock wheel, one native worker and
an isolated PostgreSQL 16.16 fixture served 32 warmed, sequential signed queue
reads on one connection. All 32 complete bodies contained the same 26 cards.
They matched after normalizing only the verified CSP nonce and bounded session
clock. Full-body HTTP p50 was 23.01 ms, p95 28.27 ms and maximum 33.10 ms.
Whole-worker CPU was 20.10 ms per original. No retries or quota throttling were
observed. This is a current local baseline, not an improvement or a browser,
burst or hosted measurement.

**Automated and browser checks.** The focused scanner, approval card, Audit
outbox, native queue and exact Copilot tests passed in both security postures,
with 125 passed and 54 skipped in each. Expiry and retry behavior are covered by
these automated tests. In guarded Chromium a signed Operator opened and canceled
an exact review from the 26-card queue. The actual Audit-held card stayed
read-only in the queue, native exact view and Copilot. The Copilot links opened
the same two native records without loading the full queue. A signed Viewer
received 403 from the queue, exact review and Copilot lookup. This browser
fixture did not contain an expired card. It sent no business write or off-origin
request.

**Clean install and persistence.** Two fresh app processes read the same private
PostgreSQL fixture, first from the installed offline `257c4df` wheel and then
after a cold restart. Both repeated the signed native and Copilot checks. The
scoped approvals, retained final decision intent, signoffs and signed Audit
witness matched. The app, database and private browser were removed. The
existing previews on ports 3000, 18076 and 18077 remained ready and unchanged.

Stock scope, timing and signed browser report SHA-256
`96fdf4f7584732236257dddef7c0af9b9746b1be5ea2c006d8918d9cbd42635a`.
Evidence manifest SHA-256
`92c1c47ac511da5f2871e540cac022aee91ec848c25acf781ccb9b3231581662`.

**Remaining.** Do not widen this prefilter to validation. Leave the stock
scanner in place and spend the next performance pass on a larger redundant
read, render cost or first-use asset that does not change permissions, saved
cards, or which roster rows are shown. The hosted and 500-arrival checks
remain open.

**Next · SS-05 and SS-06 · Check the exact access-key approval after an Audit
interruption.** Source review found that the exact pending-Audit notice covers
Factory and ordinary screened requests, but does not recognize the existing
bound access-key approval type. Verify a signed accepted decision whose Audit
delivery is pending, check that reopening the authorized exact link does not
invite another vote, and recover through the original receipt. Preserve the
key issuance authority and do not issue a key as part of this proof.

## One hundred and eighty-first local verification pass

**SS-05 and SS-06 · P1 · Reopen an exact access-key approval safely after an
Audit interruption.** The authorized reviewer should see that a decision is
already recorded and waiting for Audit. Reopening must not invite another vote
or issue a key. A fresh request remains actionable in its native review. If the
current decision state cannot be checked, the exact views should say so without
showing decision controls. The original receipt still handles recovery.

**Two confirmed defects.** A genuine signed approval request was parked and a
separate reviewer saved a final vote with a native 202 while Audit was withheld.
The stock native exact page still offered vote controls and exact Copilot lookup
omitted the pending-Audit state. The first guarded, tenant-bound SQLite attempt
also exposed a closed database handle. Parking a request closed the shared cached
world, and the next write failed. The existing credential status reader had the
same ownership error. Both sites now close only caller-owned handles.

**Behavior and scope.** Exact native and Copilot reads now recognize the saved,
bound access-key request and check current pending parent and retained terminal
intent in one scoped read. No key or current Trust metadata is needed to explain
an already-saved vote. The notice also works after that card's voting deadline.
An unreadable result uses the existing neutral notice. Only exact views changed.
The full Approvals queue, permission checks, vote rules and key authorization,
issuance and consumption rules remain as before. Copilot does not gain a vote or
key control for this request type.

**Automated.** Signed tests check both exact reads, an aged held card and a fresh
neighbor, a neutral read failure followed by a successful read, and the original
native receipt recovery. Recovery writes exactly one signed Audit decision for
the original event and does not issue a key. The tenant-bound SQLite test parks
a request, reads its status, parks a second, reads again and verifies both cards
and readiness on the same app. The same four exact approval cases passed on
actual PostgreSQL 16.16 with row-level security enabled and a restricted
non-superuser role, in both ordinary and secure-default modes. Each case used
its own database in the private Unix-socket cluster.

**Manual and Copilot browser paths.** The candidate wheel was installed offline
and started on strict encrypted SQLite with signed Audit. An authorized
Approver reopened the exact held and open key requests natively and found the
same records in Copilot. The held card had no decision controls on either
surface. The fresh card still had native controls, and Copilot offered only the
native link. Viewer received 403 on both exact native and Copilot reads. Native
responses remained private and no-referrer. There were no full queue preloads,
business writes or off-origin requests in the browser.

**Clean install and restart.** After a cold app restart both roles repeated the
checks against the original two encrypted pending records and retained Audit
intent. Independent readback confirmed that the approval rows, signoffs, signed
Audit and enrollment/Trust state remained unchanged, with no issued key or
issuance receipt. The private app, browser and temporary PostgreSQL cluster
were removed. Existing sample previews stayed ready and were not changed.

**Full regression and release boundary.** The full automated suite passed in
both ordinary and secure-default modes, with 5,931 passed and 390 skipped in
each. Ruff passed on the changed files. Installed application bytes match the
six changed product modules in local commit `5a6e1e5` on
`codex/key-approval-audit-notice`. No deployed instance or sample preview was
updated, and the branch was not pushed or merged.

Browser and signed restart proof SHA-256
`ed8620a09b65c0f60a0fd95cb59e6cf80586cbf47a5a342e7e360d1452b2ed35`.
PostgreSQL proof SHA-256
`ca462d4b222666d29702567ae09db351cdc05de71e83e3e452fe804ee7029c8f`.
Evidence manifest SHA-256
`f55063cc48dd6debfd7032df94c276d34b37030c6a23985cfdd43c405fe31e62`.

**Next · SS-06 · Match the full queue to the exact access-key review.** An
authorized reviewer should see the same read-only waiting-for-Audit status on
an already visible, terminal-voted access-key request in the full Approvals
queue. An untouched neighbor must remain actionable. Classify only already
readable bound mint cards, and batch checks by exact approval ID and saved
requester inside the active workspace. Keep the batch within the SQLite
parameter limit and retain explicit tenant checks for both the parent and
terminal vote on PostgreSQL. Verify that a retry does not add a vote, issue a
key, disclose unrelated rows, or add one database read per card. Leave the
credential guide and issuance policy unchanged.

## One hundred and eighty-second local verification pass

**SS-06 · P1 · Match the full queue to the exact access-key review.** An
eligible reviewer can see when a final access-key decision is already saved
and waiting for Audit. The queue must not invite another vote on that request.
A fresh authorized request in the same list keeps its decision controls. The
existing exact native and Copilot paths retain the same behavior.

**Confirmed and fixed.** A signed administrator parked a real bound request,
and a different approver saved a terminal decision with Audit delivery held.
Before this change, the exact page showed the notice but the queue still
displayed its vote controls. The queue now includes already readable,
successfully decoded access-key cards in the same read-only evidence batch as
Factory and screened requests. The store matches each approval ID to its saved
requester on the active pending parent. On PostgreSQL, the parent and retained
outbox marker each keep their exact workspace filter. No per-card evidence read
or sealed-text SQL search was added. If status is unavailable or no matching
result returns, the card says it could not be checked and has no vote controls.
No role, eligibility, credential guide, vote, issuance or consumption rules
changed.

**Automated.** Signed tests distinguish an expired held card from a fresh
neighbor, two different requesters, and an ordinary screened card in the same
batch. They refuse a Viewer before lookup, cover a failed batch and a missing
or unknown result, and check a successful next read. Retrying the original
native decision twice returned the same receipt and left exactly one signed
decision in Audit. The held card disappeared from the pending list without
issuing a key. Storage tests put a mint-heavy batch against SQLite's actual
999-bind ceiling, reject mismatched or no longer pending parents, and
distinguish a partial vote from a retained terminal marker that already
reached Audit while an older vote is still pending.

**Manual and Copilot browser paths.** A signed Approver opened the two exact
access-key requests on strict encrypted SQLite, and Copilot found both exact
native links without preloading the queue. The Approver followed **See all
waiting approvals** and saw exactly two queue cards. The held card showed
**Waiting for Audit** with no vote controls. The fresh card kept native
Approve and Reject. An authenticated Viewer received 403 for the queue,
both exact native links and both Copilot reads. The browser made no business
writes or off-origin requests.

**Clean install and restart.** The same checks passed after an offline wheel
install and a cold restart using the original signed sessions. Independent
readback after both app stops confirmed unchanged encrypted approval and outbox
records, signoffs, signed Audit, enrollment and Trust state. Neither a key nor
a key issuance receipt was created. The isolated browser and test app were
removed. Existing sample previews were left ready and unchanged.

**Full regression and release boundary.** Both full suites passed with
5,938 passed and 395 skipped, and Ruff passed. On physical PostgreSQL 16.16,
the restricted Unix-only fixture passed all nine focused cases in ordinary and
secure-default modes. Those runs enabled row-level security for the signed
workflow and used a separate RLS-off fixture to verify the explicit parent and
outbox tenant predicates. The physical cluster and app were removed. The
installed application matched local commit `1e24088` on
`codex/key-approval-queue-notice`. No preview or deployed instance was
updated. The branch was not pushed or merged.

Browser and signed restart proof SHA-256
`34e02d6174b156c561e091e5992d4755e32855876b0512981fdb02ec29f6c5f2`.
PostgreSQL proof SHA-256
`9da83e2af1608819157183dfb95cff996991d998023b7ba2bf395a9661e3592a`.
Evidence manifest SHA-256
`995dd6d27ffe56a73eecbd7b2b067e56f82b0457f1cc116472c7f40798e8d797`.

**Next · SS-05 · Explain the same Audit wait to the requester.** The
administrator's existing **Check approval** still says the request is waiting
for a decision in the same signed fixture where Approvals and Copilot see a
saved decision. The requester should see the difference only for their current,
exact, unspent access-key request after the existing workspace, agent, surface
and credential checks. Keep the request pending and key creation disabled until
Audit delivery takes effect. Preserve expired, stale, unreadable and mismatched
request behavior. Verify the same saved request after a refresh, a cold restart,
and a retry of the original review receipt, without issuing a key in the proof.

**SS-12 · Performance candidate, not a measured gain.** The earlier signed
26-card profile measured one notice query and one viewer-progress query per
queue visit. Check whether authorized native queue reads could use one
PostgreSQL connection checkout for those two statements without changing the
statements' workspace scope, notice fallback, or which actionable cards get
progress. Measure the checkout count and query plans first. Require matched
full-page latency and CPU improvement before promotion. The hosted and
500-arrival speed items remain open.

## One hundred and eighty-third local verification pass

**SS-05 · P1 · Explain the Audit wait to the requesting administrator.** A
requester can reopen the same exact access-key request in the connection guide
or roster and tell an unvoted request apart from a saved decision that Audit
has not yet recorded. Key creation remains unavailable until approval is
effective and the requester confirms the separate key action.

**Confirmed and fixed.** With a real signed approval or rejection accepted and
Audit delivery held, **Check approval** used to say the request was waiting for
a decision. It now says a decision was saved, is waiting for Audit, and no key
has been created. The private status endpoint still reports `pending` and
adds only `decision_status: audit_pending` for a confirmed terminal vote. A
fresh, approved or denied request keeps the original response shape. The read
uses the same scoped store after the existing role, requester, agent, surface,
workspace, expiration, and current unspent credential checks. A failed or
inconclusive terminal read returns the existing private retry response. The
browser refuses malformed or contradictory status and never treats it as
approval. Neither issuance nor issuance recovery changed.

**Automated.** Signed tests cover held approvals and rejections, a fresh
neighbor, unreadable or inconclusive data and the same read after recovery.
The existing resume refused to issue a key while Audit was pending. A second
administrator, a wrong agent or surface, a non-admin and expired or replaced
enrollments did not receive the notice. They were refused before its terminal
read. Repeating the original review recorded one signed Audit decision and
the requester saw the settled status. The JavaScript tests cover an interrupted
read followed by a manual retry of the same request, malformed responses, the
exact review link, and the separate confirmation even after actual approval.

**Manual and Copilot browser paths.** The signed requester checked both exact
records on the roster and in the connection guide. Only the held request
showed the Audit wait. The held and fresh requests both kept **Check approval**
and their own exact links, with no Create key control or token. A real tab
reload recovered the held reference from session storage, and its link
opened the matching native review without loading the full queue. A second
signed administrator received the same 404 used for a missing request.
Approver and Viewer received 403 at the requester endpoint. Approver still
found both records in Copilot, with the held notice and the same exact
native links. No browser write or off-origin attempt was observed.

**Clean install and restart.** The same four roles repeated the checks after
starting the offline-installed wheel and after a cold app restart. Both
checks used the original signed sessions and persisted fixture. Independent
readback confirmed the encrypted approval and outbox records, signoffs,
signed Audit, enrollment and Trust state remained unchanged. No key or
issuance receipt was created.

**Full regression and release boundary.** Both full suites passed with
5,943 passed and 400 skipped, and Ruff passed. Physical PostgreSQL 16.16 passed
five focused cases in each mode under a restricted role with row-level
security. The first secure attempt reached the runner timeout after four
passes. A fresh private cluster passed all five on the unchanged revision,
and the original timeout remains unexplained. All isolated test services
were removed. The installed application matched local commit `a042259` on
`codex/key-approval-requester-notice`. Existing sample previews remained
ready and unchanged. No branch was pushed or merged and no deployment was
updated.

Browser and signed restart proof SHA-256
`0e1edf97298f8d2f3792d013fe0f911cd14114909b92018806357e7687967fb6`.
PostgreSQL evidence manifest SHA-256
`2ecc39392f5572f3761d6cf365b7d39bebc10c1254c1c0f1b620ef74d67af280`.
Full evidence manifest SHA-256
`7bf247c94903c209102a441053586d6d58cb94271f9a2c7cb8bb938b46aff3d8`.

**Next · SS-12 · Measure queue reads under signed PostgreSQL roles.** Count
physical checkout and return operations for the existing batched notice and
signoff queries separately from the pending list and named-document reads.
Verify open, mixed, all-held, legacy-only, empty and Viewer cases before
attempting any change. Do not hoist the fresh page permission check or
request extra progress for held or hidden rows. Hold the candidate if one
lease would change the independent failure fallbacks, keep an idle lease
across unrelated work, or miss the prior matched 26-card performance screen.
The hosted and 500-arrival speed items remain open.
A socket-free observer prototype is ready for that check. Its six unit tests
passed, but no signed physical checkout count or new timing was measured.

## One hundred and eighty-fourth local verification pass

**SS-12 · P1 · Measure PostgreSQL queue checkout boundaries.** Verify where
the two display-only reads actually acquire a connection and whether it is
worth holding one through the intervening work. Preserve role and content
checks, exact notices, vote progress and independent failure behavior.

**What the unchanged build did.** The installed `a042259` wheel matched all
303 product files before and after the observation. The signed matrix used
a restricted role on actual PostgreSQL 16.16 with forced row-level security.
All physical checkouts were matched to returns. Named documents and other
pools had one checkout each per case and are not included below. The route's
pending-list read is separate from both targeted reads.

| Full Approvals queue | Role | Visible cards | Pending list | Audit notice | Signoff progress |
| --- | --- | ---: | ---: | ---: | ---: |
| New requests | Approver | 26 | 1 | 1 | 1 |
| New and waiting for Audit | Operator | 2 | 1 | 1 | 1 |
| All waiting for Audit | Operator | 2 | 1 | 1 | 0 |
| Older unstructured requests | Approver | 2 | 1 | 0 | 1 |
| Empty | Approver | 0 | 1 | 0 | 0 |
| Denied with 403 | Viewer | 0 | 0 | 0 | 0 |

**Why the reads stayed separate.** On the one observed open and one mixed
visit, checking out the second connection took 0.015 and 0.018 ms. The gap
from returning the first connection to requesting the second was 0.204 and
0.304 ms. Those two warm in-process samples include instrumentation and
scheduling. They are not tail latency, database execution time, or a measure
at saturation. The gap includes the current progress permission recheck.
Combining scope or transaction boundaries would change behavior. Holding
a connection through the gap while keeping two transactions could instead
increase pool occupancy. An older matched test that removed a different
checkout had slower 26-card p95 and higher CPU in both orders. This pass
did not build a combined reader, change product code or show a speedup.

**Verification.** Eligible signed pages matched the corresponding complete
uninstrumented bodies after normalizing only verified nonce and session clock
fields. Viewer saw no queue data. The mixed fixture showed neither the local
private request nor a foreign-workspace one. A separate readback verified
unchanged approvals, outbox, signoffs, named business records and signed
Audit. Six socket-free probe checks and 25 focused product checks in each
posture passed. The existing exact-wheel browser and cold-restart proof on
strict SQLite still covers the manual and Copilot views. Chromium was not
rerun for this unchanged build's PostgreSQL matrix. The private cluster and
temporary homes were removed, and the sample previews stayed ready.

PostgreSQL matrix SHA-256
`3508223e9ca6c2d7c8e03fe645a54b775fdf2d6a6372ebf0ac2036bf07ebc06c`.
Physical custody evidence SHA-256
`460ed5a13b2b65a3084ec374a0fa5c7d31243065faa440b6f44cb30a65f317e8`.

Full evidence manifest SHA-256
`8957177a0f8599fd2f8de58f7b2738fd735c3d4d769504392935f84c7f3d4eb7`.

**Next · SS-12 · Look for a larger cause of the 500-arrival delay.** Earlier
signed trials put a median 96.3% of client time in display-slot wait for the
25 slowest paired requests. Attribute admitted work on the current build,
starting with authorization and render time versus response send time. Use
the same 500 signed originals and untouched comparison, and keep the
in-flight limit unchanged during observation. Separately, a prior dense
PostgreSQL plan suggests checking the terminal-vote index on current
mint-inclusive queue reads with a large retained Audit history. It does
not address the empty-outbox burst or authorize an index rollout. The
hosted and 500-arrival speed items remain open.

## One hundred and eighty-fifth local verification pass

**SS-12 · P1 · Locate the work holding display slots during a burst.**
Measure the current build on the same 500 signed originals, with no product
or slot-limit change. Compare untouched responses against the separate
observer arm before choosing where to spend optimization work.

**Each arm returned 500 of 500 valid full bodies within the 20-second
window.** The exact `a042259` source archive ran with four native workers
on two pinned CPUs and four display slots per worker. PostgreSQL 16.16
used a private Unix socket on a third CPU and the driver used a fourth.
The 4-CPU, 16-GiB quota was shared. Each arm opened 167 Home, 167 Outside
agents and 166 Approvals pages from one release barrier. It had its own
fresh synthetic fixture and connector, with no redirects, retries,
replacement originals or timed writes.

| Run | Valid originals | Strictly under 2 s | Overall p95 | Home p95 | Outside agents p95 | Approvals p95 | Worker CPU around burst |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Untouched A1 | 500/500 | 68 | 12.305 s | 12.114 s | 12.384 s | 12.518 s | 24.117 s |
| Observer | 500/500 | 82 | 8.367 s | 8.259 s | 8.479 s | 8.245 s | 16.404 s |
| Untouched A2 | 500/500 | 98 | 8.086 s | 8.097 s | 8.085 s | 7.969 s | 15.989 s |

The untouched p95 values bracket the observer and differ by 4.219 seconds
on the same build. Worker CPU samples are whole-process boundary deltas,
not CPU attributed to a route. The shared quota recorded one throttled
period in A1 and none in the later runs. These observations do not show
which condition caused the spread, that the observer made the app faster,
or that the older build's p95 difference came from a code change.
The two-second screen here is diagnostic. The Round 4 simultaneous-
arrival gate applies to 100 people, not this 500-arrival run.

**Observed slot phases.** All 500 driver responses joined to one correctly
ordered worker record and all four workers reached, but did not exceed,
four concurrent slots. For the slowest 25 paired originals, the median
share of client time spent waiting for a display slot was **97.278%**.
Once admitted, **99.625%** of occupied slot time was before outer ASGI
response emission at the median of the individual request shares. The
separate p95 values were 7.994 s for slot wait, 527 ms for occupied slot
time, 522 ms for pre-emission and 15 ms for outer ASGI emission. Home had
the highest pre-emission p95 at 574 ms, versus 476 ms for Outside agents
and 418 ms for Approvals. The percentiles are not added or divided across
requests. The pre-emission time includes authorization, dispatch, route
work, rendering, compression and scheduling. It is not an attribution to
one of those components. The emission stamps are ASGI callbacks, not
TCP arrival, browser paint or client receipt.

**Verification.** The fixture and driver passed 34 offline tests, the
observer passed seven more, and the stock display and native launcher
checks passed 55 in each posture. A separate store read after each burst
and after native cold restart verified the same 100 agent ledgers, 26
approval cards, 503 session identities and revocation epochs, and 391
signed Audit rows. Signed role controls checked denied queue access and
restored readback after restart. The earlier browser and Copilot coverage
for the same release still applies. These were signed native HTTP
requests, not a new browser or hosted test. The private workers, database,
socket and fixture homes were removed. The sample previews stayed ready
and no product change was shipped.

Aggregate result SHA-256 values for A1, the observer and A2 respectively
`eb96d4d7a475dd4a5070e0588816a32e85bf8b74587a49696e4f49c3a69b12bc`,
`30095323ba2dea4f2d535c3449fcf6677afdf8e5ceca7132476c9004f518ae60`,
`b708c57429b1a7e896292d868713af0b8ff6a0c6f3bcf266591492b2a2a3409f`.
Full evidence manifest SHA-256
`ea55a55dec60b13a93847bcddb93d6d2a84980d3b6bb9630f51864d0002835fc`.

**Next · SS-12 · Split pre-emission work by cause.** Measure how much of
the occupied slot is spent waiting for workers or PostgreSQL, and how much
is spent doing the configuration, authorization, route/template and gzip
work itself. Start with signed Home and keep Outside agents and Approvals
as controls. Pair timings for the same originals, mark before compression
to separate it from rendering, and use uninstrumented repeats to screen
observer overhead and run-to-run noise. Do not raise the slot limit or move
permission checks based on this trace. The Round 4 hosted speed gates and
the separate 500-arrival latency item remain open. The dense terminal-vote
index check is still a separate database experiment.

## One hundred and eighty-sixth local verification pass

**SS-12 · P1 · Locate the pre-emission work inside signed Home.** Before
changing authorization, gzip or admission, distinguish dispatch wait, actual
worker execution and CPU, and the main rendering phases on the current build.

**Local exact-build controls.** Each of the three completed native HTTP arms
returned 500 of 500 valid bodies within the 20-second window on `a042259`.
The fixed mix was 167 Home, 167 Outside agents and 166 Approvals. Four native
workers used four display slots each. The app, private PostgreSQL and driver
kept the same affinity split under the shared 4-CPU, 16-GiB cap. The workload
sent no retries, replacement originals or timed writes.

| Run | Valid | Strictly under 2 s | Overall full-body p95 |
| --- | ---: | ---: | ---: |
| Unobserved, possible early overlap with focused tests | 500/500 | 98 | 7.916 s |
| Quiet unobserved repeat | 500/500 | 81 | 8.590 s |
| Corrected fine observer | 500/500 | 91 | 8.192 s |

The overlapping control is retained, not counted as a quiet comparison.
The observer lies inside the range seen in the last pass's untouched
controls as well. That does not establish a speed gain or quantify observer
overhead. The 500-at-two-seconds screen here is descriptive and is not the
Round 4 100-arrival gate.

**Home phase results.** All 167 Home pages and the 333 control-page originals
joined to complete fine traces. For Home, the biggest measured worker span
was the page itself, particularly building its data, rather than the Jinja
template or compression. p95 before the compression body callback was about
560 ms after the slot opened.

| Home span | Median elapsed | p95 elapsed | p95 executing-thread CPU |
| --- | ---: | ---: | ---: |
| Config prime, submit to worker entry | 4.0 ms | 26.3 ms | Not measured |
| Identity, submit to worker entry | 3.7 ms | 27.2 ms | Not measured |
| Identity across its worker await and binding | 31.5 ms | 101.9 ms | Not measured |
| Page, submit to worker entry | 1.4 ms | 20.9 ms | Not measured |
| Page worker, actual execution span | 145.6 ms | 278.4 ms | 29.3 ms |
| Workspace and page policy, inside worker | 10.3 ms | 35.8 ms | 3.4 ms |
| Home builder, inside worker | 120.1 ms | 233.7 ms | 22.4 ms |
| Revocation read, inside Home builder | 3.6 ms | 30.9 ms | 1.2 ms |
| Jinja render, inside worker | 6.1 ms | 27.2 ms | 2.6 ms |
| Gzip callable | 0.7 ms | 23.2 ms | 1.3 ms |

The spans nest. Neither adding the p95 values nor subtracting the CPU
percentile from the wall percentile measures a single request's wait.
Dispatch includes scheduling as well as worker admission. The long builder
span still includes database I/O, lock waits and thread scheduling. No
PostgreSQL statement, pool or lock interval was isolated by this observer.
All Home and Approvals bodies compressed inline. All Outside agents bodies
used the offloaded gzip branch, with 59.9 ms p95 over the gzip await.
These are worker and ASGI timings, not TCP delivery or browser paint.
No product code or preview changed.

**Verification and recovery.** Fifty focused tests passed in each posture
(two skipped each). Eight offline observer tests passed after correcting a
scratch wrapper that collided with FastAPI's separate `function=` argument
on the first observer preflight. That run stopped before any timed offers.
Its inputs, failure and cleanup were preserved, and a regression using the
pinned dispatch passed before the single corrected run. The corrected arm
joined all 500 client bodies through four clean workers and found no
missing or invalid phases. All completed arms retained the same durable
approvals, agents, sessions and signed Audit through cold restart. Private
test services were removed. Existing browser evidence still applies to
the unchanged build. Shared previews remained ready.

Corrected observer report SHA-256
`d7e6b7fc740cae9c85c1c171bd9d81b9a8e2754ae8e0aa6782ee13afdd9ad650`.
Full evidence manifest SHA-256
`ed6ca58f25b280e6d60ce3b541edc64c69ea324560300cab79de88878036f2e1`.

**Next · SS-12 · Separate the Home builder's database, lock and CPU cost.**
Start with the major Home display sections and the current role gates.
Measure real PostgreSQL pool admission and client query/fetch time, and
separately measure waiting for the local revocation lock versus executing
its read. Keep permissions and failure independence unchanged. Use the
same workload and quiet baseline before attempting a verified reduction.
The hosted speed gates and the separate 500-arrival latency item remain
open. The dense terminal-vote index remains a separate experiment.

## One hundred and eighty-seventh local verification pass

**SS-12 · P1 · Separate Home's database work from lock wait.** Measure
the current request's real pool calls, SQL client calls and native revocation
lock without changing the page, policy, queries or four-slot limit.

**Local exact-build control and observer.** Both arms used `a042259`,
167 signed Home, 167 Outside agents and 166 Approvals originals, four
native workers, private PostgreSQL 16.16 and the same affinity split under
the shared 4-CPU, 16-GiB cap. Each verified 500 of 500 bodies by its
20-second boundary with no retries, redirects, replacements or timed
writes. The quiet control was 10.315 s full-body p95, with 78 under two
seconds. The observed arm was 8.556 s p95, with 90 under two seconds.
Neither registered shared CPU throttling. The timings are inside the
spread of the earlier untreated exact-build references and do not
establish that the observer made the app faster. The two-second screen
here is descriptive, not the Round 4 100-arrival gate.

**The largest traced Home subsection was Drift and Models.** The
Home builder was 272.5 ms p95 elapsed and 21.4 ms p95 of executing-thread
CPU. The nested Models call was 108.7 ms p95 elapsed. The connection
acquisition itself was small, unlike the time after checkout.

| Same-request Home subsection | Subsection elapsed p95 | Its observed pool checkout p95 | Its observed connection hold p95 |
| --- | ---: | ---: | ---: |
| Models inside Drift and Models | 108.7 ms | 0.051 ms | 95.7 ms |
| Approvals | 102.9 ms | 0.042 ms | 87.1 ms |
| Revocation read inside blocked agents | 26.0 ms | 0.052 ms | 20.2 ms |

The full Drift and Models subsection was 176.0 ms p95. Inside Models, 504
execute calls across the 167 requests took 85.0 ms p95 in aggregate per
request. Fetch-all took 0.007 ms p95. The real revocation lock enter call
had 0.001 ms median wall and 6.8 ms p95, while the held phase was 26.0 ms
p95. This puts the larger measured leads in work during the leases, not
waiting to get a connection or changing the revocation lock. These spans
overlap, and the percentiles cannot be added or subtracted to produce a
single request's cost. Execute and fetch report client-thread wall time,
including possible scheduling. Pipelined execute can enqueue and fetch
can collect results. This is neither PostgreSQL server CPU nor proof of
which individual Models statement was slow.

**Verification.** All 500 requests joined coarse and fine traces, and all
167 Home requests matched database and real lock observations across four
workers. There were no invalid phases. The driver and fixture passed
34 offline checks. The database observer passed six socket-free checks,
including the real reentrant lock and psycopg calling shape. The
signed approval, agent, session and Audit state matched before and after
both arms and after native cold restart. The test cluster, socket, workers
and private homes were removed. Existing signed browser evidence for the
unchanged build still applies and the sample previews stayed ready. No
product code or actual deployment changed.

Observed aggregate SHA-256
`04f29f7fe77bae458a72182309d4133e966dc9b25ebc373251707abb1bc2bfc0`.
Full evidence manifest SHA-256
`8867fcf61ca5359ab59901d795a55934208627efda67ccd0517664b6942ce9f4`.

**Next · SS-12 · Test one fewer round trip on the Models read.** Keep the
fresh catalog and RLS authority check before sending a content query. In a
bounded model-list candidate, try pipelining only the existing
transaction-local tenant bind and exact SELECT after that check. Preserve
selector, retained-file and crypto checks, row validation, workspace scope,
failure messages and fallback when pipelining is unsupported. First verify
real statement order and failure behavior, then compare signed matched
full responses before promoting anything. Do not cache the catalog
authority, skip the permissions or substitute database CPU from this
trace. Keep the hosted release, 500-arrival p95 and dense terminal-vote
index work open.

## One hundred and eighty-eighth local verification pass

**SS-12 · P1 · Test a narrower PostgreSQL exchange for Home Models.** An
eligible Home user must get the same exact model finding and navigation
under the same current workspace access. A failed authority check must
withhold model findings without hiding independent agent drift. Keep the
candidate only if two opposed signed runs improve Home full-body p95 by
at least 5% each, the other two routes regress by at most 5%, and every
route's client offer p50 and p95 shift by at most 50 ms.

**Not promoted.** The isolated `3b1f873` trial combined the exact bounded
Home-only model SELECT and the transaction-local workspace bind in a
PostgreSQL pipeline. It first waited for the fresh catalog check. It
drained the pipeline before fetching returned rows and did not change the
authority checks, commit, rollback or pool reset. Other callers, local or
explicit adapters and unsupported libpq use the original read. A failed
read is not replayed. The real statement-order proof is not a count of
physical network round trips.

**Signed native latency.** Four fresh native PostgreSQL 16.16 runs used the
same 500-original workload and completed all 2,000 validated response
bodies. Each run included 167 Home, 167 Outside agents and 166 Approvals
reads. None seeded model rows. This times the actual empty Models path
under contention, not a populated register. No quota throttling, redirects,
replacement requests, retries or timed writes occurred.

| Run | Home p95 | Outside agents p95 | Approvals p95 | All routes p95 | All routes under 2 s | Worker CPU |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| A1 · Stock | 8.199 s | 8.357 s | 8.167 s | 8.199 s | 99/500 | 16.069 s |
| B1 · Trial | 7.446 s | 7.523 s | 7.528 s | 7.523 s | 108/500 | 14.658 s |
| B2 · Trial | 8.075 s | 8.439 s | 8.181 s | 8.202 s | 76/500 | 15.657 s |
| A2 · Stock | 7.476 s | 7.473 s | 7.400 s | 7.422 s | 102/500 | 14.700 s |

Home's measured p95 decreased 9.18% in the first order and increased
8.00% in the reverse order. Client offer p95 shifted by 151–154 ms in the
reverse pair and both control pages exceeded the regression screen.
Client offer is transport entry, not observed wire or server arrival. The
reversed measurements are descriptive and fail the placement screen, so
this is not a comparable speedup or proof of a pipeline-caused regression.
The local 500-at-two-seconds column is not the Round 4 100-arrival gate.

**Correctness and cold restart.** Two baseline regressions failed as
expected before implementation. The new tests verify exact bounded SQL,
selector and adapter fallback, current catalog rechecks, and rollback
without replay after sync and fetch failures. The five focused suites
passed 131 tests, with two skipped, in each security posture. Ruff and
whitespace checks passed. In a separate guarded real
PostgreSQL fixture, a restricted role with forced row-level security read
the intended encrypted findings in two workspaces with the same model ID.
The catalog check preceded both pipelined statements, unsupported mode
returned the same result, and a refused catalog admitted neither bind nor
content before recovery. The four performance arms reverified existing
signed approval, session, agent and Audit data on a native cold restart.
The trial wheel built and installed offline. No candidate browser or Copilot
pass was run after the performance gate failed. Existing native and Copilot
browser signoff still applies to the unchanged sample build. Test apps and
Unix sockets were removed. No new app build was promoted or deployed and
all three sample previews stayed ready.

Paired result SHA-256
`984868a47640a368b3c602ed82dc1888bcaaa7176e59ca9101c0d92ef98080de`.
Performance evidence manifest SHA-256
`a51c162c9dfc0652b0f3022152b7c59a78e57cb20b130152e65a617830740ac5`.
Real PostgreSQL result SHA-256
`1dff808645d0b7dc0167ede48d102ccadbb53e899f5de53e50ed6d532ec0d5b4`.
Combined test and preview evidence manifest SHA-256
`b9726922ceb0e34438164feb140956b5341a562a85c1da54c2644cc1a04aa67a`.

**Next · SS-09 and SS-12 · Align the Home Models summary with Model page
access.** Source review found that exact Model and Copilot navigation use
the Models page gate while Home's combined section appears to check only
general view access before reading Models. Check the intended policy and
add signed defensive coverage before changing the summary. A role that
cannot read Models should see no model item, count or link on Home and cause
no model read. Legitimate agent drift should remain available, allowed
roles should keep exact native and Copilot navigation, and a newer policy
must apply on the next request without waiting for a restart. Keep this
separate from the held pipeline. The hosted and simultaneous 500-arrival
performance items and dense terminal-vote index check remain open.

## One hundred and eighty-ninth local verification pass

**SS-03 · P0, SS-09 · P2 and SS-12 · P1 · Respect Models access on Home.**
A signed person should see the same Model finding and exact native record
wherever they start. Home must not read the Models register for a role that
cannot open it, or treat unreadable policy as permission. In both cases,
independent agent Drift and its count must remain. Valid policy changes
must take effect on the next signed request without a new session.

The Home summary uses the current workspace's role and the same Models
page rule as exact native and Copilot navigation. It uses the visibility
record already captured for this Home response, retaining whether that
record could be validated. Known absent settings still use defaults.
Unknown or unreadable settings skip model findings, not ordinary Drift.
The existing native route and Copilot authorization and fresh reads are
unchanged. The held PostgreSQL pipeline trial is not in this build.

**Automated.** Expected baseline failures came from an empty Models-call
sentinel, not from accessing protected fixture records. The passing cases
cover allow, deny, malformed values and read failures, the same signed
viewer's next request after a policy change, and local auth-off behavior.
The complete suite passed 5,956 tests with 400 skipped in each
security posture. Ruff and whitespace checks passed.
In a separate real restricted PostgreSQL 16.16 check, the signed allowed
Home requested the bounded Models list once and signed denied Home zero
times. Both performed the same one five-document role and visibility batch.
That is a logical list-call witness, not a physical SQL or page-p95 result.

**Native and Copilot browser paths.** On the installed wheel, signed
Viewer followed a real Home finding to the exact Model section. Copilot
opened that model and the similarly named neighbor using their exact names.
A signed Operator with Models hidden still saw the one independent agent
Drift item. Home HTML omitted Model data and links, and the attention count
was one. Exact native and Copilot Model requests for that role returned 403.
No model sync, browser write or off-origin request occurred.

**Clean install and restart.** The exact offline wheel passed two ready
starts against restricted private PostgreSQL. The same signed roles repeated
both browser paths after a cold app restart. Encrypted Model records,
including the second-workspace fixture, agent Drift, visibility and signed
Audit witnesses stayed unchanged. Initial fixture starts that did not hand
the required signer to the app were preserved and stopped before Chromium.
The corrected proof kept the same product bytes and removed its disposable
workers and cluster after verification.

**Try it.** In the Cloud desktop, open `http://127.0.0.1:18083/`. In
**Agents behaving differently**, open **Sample Ticket Routing Model**, then
check **Changes found**. Copilot's **Model** lookup accepts the same full
name. This separate local sample has six synthetic agents and one stored
finding. It runs without sign-in, so the role verification above is separate.
The existing sample previews on ports 3000, 18076 and 18077 remain unchanged.

The product change is `1ab5634` on local branch
`codex/home-model-page-visibility`, based on `a042259`. It was not merged
or deployed. Browser proof SHA-256
`9ec8b7f79a94abca5e45b9e3b73767204117deb4965de5bb7b7ef80a8fc30e08`.
Signed PostgreSQL batch proof SHA-256
`5ae6a1893260bb12dd5b9f4fb2c2c1230bebea9d8013259ca7bd20455c6ec8a2`.
Evidence manifest SHA-256 `c2eaf5ca4dbbb5f40aba9121ece90aa740e0a9ddaed956c81a9af406b5c7de98`.

**Next · SS-12 · Measure the slow signed browser journey on the current
build.** The last two quiet Connected Outside agents browser references
finished warm documents in 39–48 ms at the median but took another
658–889 ms to first content. Qualify that tail before trying another speed
change. Use two quiet blocks of at least 40 original visits with the same
signed role, synthetic roster, browser device profile and cache state.
Separate document completion, first and largest content paint, and keyboard
activation of a fixed Connected row to the exact visible agent heading.
Keep incomplete originals in the report. If identical blocks do not repeat,
keep the timings diagnostic and do not promote an optimization. Hosted
release gates, the 500-arrival item and the dense terminal-vote index remain
open, separately.

## One hundred and ninetieth local verification pass

**SS-12 · P1 · Locate the slow step in a signed browser journey.** An operator
opening Outside agents should see the roster promptly and be able to open
the exact connected agent by keyboard. Measure document completion, first
content and exact scorecard navigation separately before changing code.

**The repeatable lead was between roster document completion and first
contentful paint.** Two identical blocks ran the exact installed
`1ab5634` wheel. Each used a fresh app and Chromium instance, an identical
copy of one encrypted SQLite fixture and two untimed warmups. A signed
Approver saw the same 24 Connected agents and exact saved timestamps across
six platforms. Chromium used the same 4× renderer CPU emulation, 1440×900
viewport, en-US and UTC, with Glass on and no network throttling. Each of
the 80 originals was valid. Each opened the same native scorecard with a
trusted Enter on the already-focused **View agent** link, without Copilot
or a retry. CSS, shared JavaScript and Manrope were warm in both documents.

| Measured p95, milliseconds | A1 · 40/40 | A2 · 40/40 |
| --- | ---: | ---: |
| Roster document completion | 123.6 | 62.1 |
| Roster navigation to first contentful paint | 1,356.0 | 1,152.0 |
| Roster navigation to latest largest contentful paint at the fixed cut | 1,356.0 | 1,328.0 |
| Roster document completion to first contentful paint, matched per visit | 1,222.8 | 1,112.0 |
| Enter to visible exact scorecard heading | 1,144.4 | 962.3 |
| Scorecard document completion | 101.6 | 75.5 |
| Scorecard navigation to first contentful paint | 928.0 | 788.0 |

The leading phase differed by 110.8 ms at p95, within the predeclared
222.4 ms repeatability limit. Its two medians were 455.8 and 459.6 ms.
The post-response interval is calculated per visit, not by subtracting
separate percentiles. Largest contentful paint is the latest observation
at a fixed one-second-after-load cut. Heading visibility is a browser
geometry observation, not paint, and the fixed roster observation wait is
not part of the keyboard interval. Shared quota counters recorded 62 and
50 throttled periods, totaling 1.33 and 0.77 seconds across the blocks.
This does not attribute the slow stage to scheduling, script, style,
layout or raster work. It nominates a phase to trace, not a speed gain or
a hosted result.

**Verification.** Unit checks passed for the browser driver (nine) and
aggregate validation (26). Before scoring, a fixture check that incorrectly
indexed six platforms across 24 rows was corrected. An archived setup-only
witness then cleared a single-write preflight. Neither added timed samples.
The focused roster, exact scorecard and access suites passed 71 tests with
five skipped in each security posture. The exact product build did not change.
Both clean starts and post-run role controls held, including a signed Viewer
refused on Approvals. The 24 enrollments with their saved timestamps, 26
approvals, Trust, signed Audit and session identities survived the two
start/stop checks. Normal signed GETs touched session activity metadata,
not business records. No browser write or off-origin request occurred.
All disposable apps and browser profiles were removed. Existing previews
on 3000, 18076, 18077 and 18083 stayed ready.

Comparison SHA-256
`1a6acd6167509fc9d7704b1f0015c513b91a2ea92248aab8f03936f73aa9e6ec`.
Evidence manifest SHA-256
`bab1d49961ac1bbb6551f1f4ac83e3f59dc7a4e87edf644dfeeb8d015d8a4f61`.

**Next · SS-12 · Attribute the post-response browser delay.** Keep this
same signed fixture, exact build and Glass. Run separate bounded Chromium
traces of comparable middle and slow visits. Correlate document completion
and FCP in the same renderer and distinguish evidenced script, style,
layout and paint work from task envelopes or unattributed wall time. Keep
trace timings out of the quiet comparison. Choose a change only when a
repeatable avoidable cost is identified. The hosted gates, 500-arrival
item and dense terminal-vote index remain open separately.

## One hundred and ninety-first local verification pass

**SS-12 · P1 · Attribute browser work after the roster response.** Preserve
Glass, all 24 Connected rows and exact signed access. Identify an avoidable
source of the unusual delay before changing the page that operators use.

**The traces did not reproduce the slow tail.** Sixteen of sixteen original
traces joined to a unique matching main-frame navigation and FCP on the
renderer main thread, eight per block. There were no missing measurements
or ambiguous interval allocations. The traced browser gaps spanned
397–623 ms in A1 and 348–591 ms in A2. Every original was in the predeclared
300-to-under-750 ms middle band. Neither block caught a gap of 900 ms or
more. The quiet 80-journey p95 of 1.11–1.22 seconds is still the tail
reference, not evidence of a speed change from adding a trace.

| Observed renderer wall, median ms | A1 | A2 |
| --- | ---: | ---: |
| Browser document completion to first content | 429.5 | 411.0 |
| Generic task remainder | 177.5 | 180.3 |
| Layout | 85.1 | 66.2 |
| Style | 74.4 | 72.2 |
| Parsing | 40.1 | 40.7 |
| Main-thread paint work | 18.8 | 19.6 |
| Specific script work | 6.3 | 6.2 |
| Unassigned | 24.5 | 21.7 |

Work is allocated in disjoint slices for each matched window. The separate
medians do not sum to a representative visit. Generic task remainder was
the largest measured category in 15 of 16 visits. `Layout` and
`UpdateLayoutTree` occurred in every visit but are evidence about the
middle band, not proof of the cause of the tail. No off-main span had a
verified link to the exact frame. The named wall intervals are not
execution-thread CPU. As an independent reference from the untouched
quiet cohorts, first content came after the load event in four of the
nine large visits and zero of the 62 middle visits. The load event does
not prove later asynchronous work is finished.

**Verification.** Seven collector and 17 analysis tests passed. Two fresh
native apps and separate Chromium instances used the same exact installed
`1ab5634` wheel and sealed encrypted SQLite corpus. Chromium used the prior
4× CPU emulation, 1440×900, en-US, UTC and warm local CSS, UI script and
Manrope. Glass stayed on. The trace stayed on the roster before returning
to a blank document rather than going on to exact detail like the quiet
journey. No timed mutation, provider request, retry, exclusion or product
change occurred. Both clean starts and signed role controls passed. The
same 24 enrolled records, saved timestamps, Trust, 26 approvals, signed
Audit state and session identities survived both start/stop checks.
Disposable workers, browser profiles and the listener were removed. All
existing local previews stayed ready.

Comparison SHA-256
`33ee2bef59137cfff70f378ca4db21135ff111f08eb1be6918b5736d0b52a039`.
Evidence manifest SHA-256
`305655fd36b73741b0b020ed72997ef77a712cb0b5f5c070c48134b775d9ca89`.

**Next · SS-12 · Catch the tail on the full signed journey.** Retain the exact
roster-to-Enter-to-scorecard order and repeat only as a separately defined
capture, with fixed bounds and all originals kept. Use sufficiently light
browser instrumentation to correlate any natural ≥900 ms post-response visit.
Separate generic task duration from observed thread CPU where available, and
keep unmeasured time and unlinked frames unattributed. If the quiet tail
still does not recur under trace, investigate measurement coverage and
perturbation before proposing a speed change. Do not remove Glass or
ship a speculative fix. The hosted speed gates, simultaneous 500-arrival
item and dense terminal-vote index remain open.

## One hundred and ninety-second local verification pass

**SS-12 · P1 · Catch the post-response tail on the full signed journey.**
Keep the exact signed roster and native Enter-to-scorecard path unchanged.
Identify browser work during naturally slow visits without treating an
instrumented run as evidence of a faster release.

**Two long visits were captured, both in the second block.** The exact
installed `1ab5634` wheel ran 24 verified journeys in each of two fresh
blocks. The signed Approver had the same 24 connected agents, warm CSS,
shared UI JavaScript and Manrope, with 4× renderer emulation and Glass on.
The trace was active from before the roster through the exact scorecard.
Only the 900 ms or longer roster gaps and the fixed visits 6 and 18 were
read and decoded, after the full native journey. All six selected captures
joined the exact main-frame navigation and first contentful paint (FCP).
The remaining 42 streams were closed unread. No timed original or selected
trace was missing or replaced.

| Same-journey browser measurement | A1 | A2 |
| --- | ---: | ---: |
| Roster response end to FCP, median | 412.4 ms | 430.4 ms |
| Roster response end to FCP, range | 236.4–830.9 ms | 281.7–1,516.7 ms |
| Exact Enter to visible heading, median | 704.7 ms | 733.7 ms |
| Roster gaps at least 900 ms | 0/24 | 2/24 |

| Long A2 visit | Roster gap | Largest exclusive main-renderer category | Shared UI evaluation wall | Contained style and layout wall |
| --- | ---: | --- | ---: | ---: |
| 2 | 1,516.7 ms | Generic task, 397.7 ms | 378.8 ms | 147.2 ms |
| 11 | 1,356.7 ms | Script, 398.9 ms | 698.6 ms | 330.6 ms |

The two exact-frame shared UI `EvaluateScript` intervals include those
style and layout intervals. They are not exclusive JavaScript time and
do not locate a single source function. The separately named
`syncHeaderHeight` callbacks were under 1 ms and had no contained style or
layout intervals. That does not measure an initial synchronous header
read which lacks its own trace label. None of the six selected captures
provided a complete, eligible raw generic-task thread CPU measurement.
The CPU cost is unknown, not zero. A1 had no large visit and the two A2
visits disagreed on their largest category, so no product change qualifies.
Do not compare these traced distributions directly to the quiet browser
p95 or generalize emulation results to hosted performance.

**Verification.** Seven guarded collector tests and 12 analyzer tests passed.
Both native starts and the three signed role checks passed. All 24 saved
agent records and timestamps, 26 approvals, Trust, signed Audit and session
identities survived both start/stop checks. Only normal signed GET auth
metadata touched storage. No off-origin request, browser write, raw trace
persistence or product change occurred. The temporary app and browser
workers closed, and all existing previews stayed ready.

Comparison SHA-256
`bc3de8891bb4936c065da1f6cf61d65fbb3141269dec09b516dc42b90c102798`.
Shared UI interval check SHA-256
`8bcba9cd1dbc6f048e0f4072b5bba1cf6c69ca6a7372262de9200292909684b9`.
Evidence manifest SHA-256
`c74c9282f68c0ebfff41a9ac0355906487656411765ba8acc6d992c63fea1d61`.

**Next · SS-12 · Check the quiet tail at normal renderer speed.** Keep the
full signed journey and Glass, stop tracing and compare explicit 4× and
1× renderer rates in opposed fresh runs on the exact same build and corpus.
Predeclare original counts, the 900 ms tail share, relevant p95s and
same-rate repeatability, as well as full route and role verification.
If it only reproduces at 4×, record dependence on the emulated profile,
not a product speed gain. If it repeats at 1× too, use the shared UI
startup and its nested style/layout as a focused source-level lead, without
presuming the header, one callback or Glass is responsible. The hosted
speed gates, simultaneous 500-arrival item and dense terminal-vote index
remain open.

## One hundred and ninety-third local verification pass

**SS-12 · P1 · Check normal renderer speed on the exact signed journey.**
An operator must be able to open Outside agents and the exact native
scorecard with the same data, role, Glass and keyboard behavior. Determine
whether the slow post-response paint tail needs synthetic CPU slowdown.

**The delay was observed at 1× but did not repeat there.** All 96 originals
verified across four fresh app and Chromium blocks, each from a separate
copy of one sealed encrypted SQLite fixture. The exact installed `1ab5634`
wheel, saved timestamps, 24 Connected rows, signed Approver and warmed
CSS, shared UI script and Manrope were unchanged. After two untimed warmups
per block, the untraced native journey used the same fixed browser paint cut,
trusted Enter and exact scorecard heading. Only the requested renderer
CPU-emulation setting changed. Rate 1 removes CDP slowdown but does not
remove the shared host limits or represent a customer's actual device.

| Browser measurement | A1 · 4× | B1 · 1× | B2 · 1× | A2 · 4× |
| --- | ---: | ---: | ---: | ---: |
| Roster document completion p95, ms | 112.0 | 38.6 | 76.4 | 54.2 |
| Roster navigation to first content p95, ms | 1,332.0 | 840.0 | 656.0 | 776.0 |
| Document completion to first content p95, ms | 1,304.2 | 805.3 | 625.6 | 743.0 |
| Document completion to first content median, ms | 423.3 | 480.0 | 507.0 | 417.8 |
| Document completion to first content range, ms | 273.6–1,689.8 | 182.4–903.0 | 458.4–687.1 | 300.0–786.5 |
| Gaps at least 900 ms | 3/24 | 1/24 | 0/24 | 0/24 |
| Trusted Enter to exact visible heading p95, ms | 999.3 | 467.1 | 308.8 | 953.4 |

There was a single 903 ms normal-rate visit in B1 and none that long in B2.
Neither same-rate p95 met the repeatability check. At 4× the two p95s differed
by 561.2 ms against the 148.6 ms bound, and at 1× they differed by 179.7 ms
against the 125.1 ms bound. Lower 1× p95 in both opposed comparisons is
descriptive, as are the higher 1× medians. Post-response results are
matched within each visit, not differences of separate p95s. The shared
quota recorded 31, 1, 0 and 23 throttled periods in the four arms. These
are not renderer CPU or an explanation of any specific delay. The run
establishes neither a stable rate effect nor a software or hosted speedup.

**Verification.** Eleven collector and eleven analyzer tests passed. The
unchanged build passed clean startup and signed role controls in each block.
All 24 records and their saved timestamps, 26 approvals, Trust, signed
Audit and session identities survived each start/stop check. Only normal
signed GET auth metadata touched storage. There was no browser write,
provider access, replacement, retry, trace or product change. All four
private app/browser sets closed and existing previews stayed ready.

Comparison SHA-256
`f1459512825466e4665c7f6e55790199ddeb5a687e79c324fda21261a6755bb6`.
Evidence manifest SHA-256
`885b9f7714960f09641814509ff8383c48a99cf1ad261c84d8dd8af50d3de664`.

**Next · SS-12 · Qualify the terminal-vote lookup on current PostgreSQL.**
Keep the intermittent browser tail open but do not change shared UI startup
or Glass without repeatable attributable work. Check the older terminal-vote
seek evidence against the current mint-inclusive native Approvals queue
using disposable PostgreSQL and a dense retained Audit history. Keep
ordinary, terminal-held and partial-only workflows, sparse/empty controls,
workspace isolation and exact receipts unchanged. First prove the same
query results and plan shape. Then compare signed complete queue latency
in opposing orders and check startup and durable write costs before any
index proposal. Do not change a live database or count a plan improvement
as a browser result. The hosted speed gates and simultaneous 500-arrival
item remain open.

## One hundred and ninety-fourth local verification pass

**SS-12 · P1 · Qualify the terminal-vote lookup on current PostgreSQL.**
An Approver should reach the same actionable or Audit-held cards with less
waiting on a dense history. Keep workspace and role boundaries and exact
Audit evidence unchanged. Require a bounded index path on the current real
lookup and a faster full signed page in both orders, without a sparse-tail
regression, before considering a migration.

**The current query qualified for page timing.** An unchanged offline
`1ab5634` wheel ran against disposable PostgreSQL 16.16 using only a private
Unix socket. The app role was a non-owner without row-policy bypass. Both
lookup tables had forced row-level security, and the foreign and unbound
controls disclosed no primary records. The 26-card signed Approver queue
included 24 screened requests and two access-key requests. Three cards had
terminal decisions held for Audit, one partial-only request stayed actionable,
and a split case with a signed, delivered final vote and an older undelivered
partial stayed held. A Viewer was denied, a private card counted once without
revealing its identity and a foreign card did not count. Exact mint requester
binding, an empty selection and the no-credential path held. The stored
approval, signoff, outbox and governed records and the signed day segments
were identical after the reads. The retained ballast was synthetic, not
historical signed Audit.

The only B change was a partial index on `approval_audit_outbox(approval_id)`
for rows with `final_status IS NOT NULL`. The exact grouped mint-inclusive
statement and seven binds were identical in all four cells. On 50,007
outbox rows, both forced plan modes changed from scanning the table to a
bounded approval-ID index lookup. Outbox subtree shared buffers dropped
from 886 to 55 in both modes. Two server executions per mode took
6.504–8.505 ms stock and 0.160–0.399 ms indexed. The 1,007-row sparse cases
also chose the index, but its outbox subtree used 55 buffers versus 18 for
stock. These are `EXPLAIN ANALYZE` measurements and not page latency.

**The full page missed the local speed screen.** All 192 signed originals
and 32 unscored warmups passed on eight separate clean native app starts.
The complete Approver bodies were identical across all eight arms after
normalizing only the verified CSP nonce and signed-session current clock.
The unscored Viewer check returned a complete, non-cacheable 403 with no
card disclosure in every arm. Each arm kept one warm HTTP connection with
no retries and preserved the four durable tables and signed day files on
closure. The four effective local CPUs were not quota-throttled during the
scored intervals. SQLite auth metadata and ordinary startup reads were not
removed from the exact app.

| History | Arm | Median, ms | p95, ms | Range, ms |
| --- | --- | ---: | ---: | ---: |
| Sparse | A1 stock | 34.29 | 48.15 | 25.76–56.43 |
| Sparse | B1 indexed | 28.37 | 33.49 | 23.75–34.82 |
| Sparse | B2 indexed | 31.38 | 42.16 | 25.94–44.54 |
| Sparse | A2 stock | 33.52 | 51.54 | 24.99–61.71 |
| Dense | A1 stock | 56.18 | 104.36 | 47.92–292.46 |
| Dense | B1 indexed | 32.20 | 43.67 | 24.09–64.92 |
| Dense | B2 indexed | 36.61 | 54.88 | 25.83–65.42 |
| Dense | A2 stock | 38.36 | 48.04 | 33.51–52.56 |

Sparse stayed within the predeclared tolerance in both orders. The dense
forward pair gained 23.98 ms at the median and 60.69 ms at p95. The dense
reverse pair saved only 1.75 ms at the median and regressed 6.84 ms at p95.
That misses both reverse-order requirements of at least 2 ms off the median
and no worse p95. This rules out promoting the measured candidate on this
pass. It does not show a production regression or a repeatable product gain.

**Verification.** The exact source's approval and Audit tests passed under
both security defaults (42 passed and 18 skipped each). The fixture uses
local signed test sessions and no provider login or real key issuance.
Setup-only refusals were retained for the per-agent pending cap, the fixture
COPY API and a missing HTML request header in the preflight Viewer canary.
The corrected collector was exercised offline against the exact installed
route before any scored HTTP request. The first aggregation rejected the
larger structural artifact under the per-arm size cap. The corrected bounded
aggregator reread the original files without replacing or rerunning an arm.
The test databases and native listeners were removed. The four sample
previews remained ready. No app, migration, browser or hosted release change
was made. Native policy and Audit state were verified here. Copilot's
existing exact-review tests still apply, but its browser path and latency
were not measured in this pass.

The harness also passed 12 offline collector and reader checks and one
socket-denied exact-installed test. Comparison SHA-256
`0ca6149cd0351128105bed23c03ab4cf4f265f0d4cca9d0c72a91b215cd0f66b`.
Structural report SHA-256
`9004093bf0c5a917df8ac231cee530dc2e08d10f15f9334619ccd7a270dbded9`.
Evidence manifest SHA-256
`ba0d9dcbb6eae5664b34f58e70d47ec8e7dc72df8667d259f5d8ed6321574622`.

**Next · SS-12 · Target a larger repeatable cost on the signed page.**
Leave the index out. Separate database, verified card preparation and
rendering on the current signed Approvals page with a matched stock control.
Use the observed page bottleneck to choose a change, then verify native and
applicable Copilot roles, unchanged receipts, and both workload shapes.
If the index is ever reconsidered, also check the effect on durable writes,
upgrade and rollback. The intermittent browser paint tail, 500-arrival
load and hosted Round 4 pass/fail gates remain open.

## One hundred and ninety-fifth local verification pass

**SS-12 · P1 · Attribute work on the current stock signed Approvals page.**
A reviewer should keep the same private queue and Audit evidence while
waiting less. Keep the partial index out. Compare two opposed quiet and
observed orders and require repeatable page attribution before choosing
a substantial change.

**The full native responses matched, but no phase qualified as a
repeatable bottleneck.** The exact installed `1ab5634` wheel ran against
fresh stock PostgreSQL 16.16 clones over a private Unix socket. No query,
authorization, schema, application or Glass change was introduced. Each
clean app start used the same one-worker CLI, 26 visible synthetic cards,
three terminal Audit holds, two access-key requests, and one warm
connection. Four warmups per arm were excluded. All 96 originals returned
complete signed Approver bodies with the same verified digest after
normalizing only the CSP nonce and signed-session current clock. Each arm
had an independent Viewer denial, no hidden or foreign card disclosure,
and unchanged durable approvals, signoffs, outbox, governed records and
signed day-file bytes after closure. Cold structural controls exercised
sparse and dense forced workspace isolation, the actionable partial and
split signed receipt. Only dense HTTP was timed. The 50,007-row outbox
includes 50,000 synthetic ballast rows, not actual retained Audit history.

| Arm | Median complete response, ms | p95, ms | Range, ms |
| --- | ---: | ---: | ---: |
| A1 · stock | 60.60 | 102.57 | 36.08–110.04 |
| B1 · observed | 64.55 | 97.51 | 35.07–99.63 |
| B2 · observed | 56.95 | 77.84 | 37.42–117.46 |
| A2 · stock | 39.08 | 109.16 | 33.22–115.66 |

Quiet median moved by 21.52 ms on the same build. Observed-minus-quiet
median differences were +3.95 and +17.87 ms. Both exceeded their respective
3.03 and 2.00 ms bounds. The reverse pair's absolute p95 difference of
31.32 ms also exceeded its 10.92 ms bound. None of the four scored intervals
showed shared CPU quota throttling. These comparisons do not isolate the
observer's overhead from unrelated host variation.

All 48 scored observed originals joined to their matching native phase
records. In B1's six slowest originals, checking Audit notices led at
21.93 ms median with a 25.6% median share of the same complete responses.
In B2, reading pending cards led at 18.06 ms and 23.1%. Neither cleared the
30% rule or repeated as the largest phase. Preparation before Audit was
12.55 and 9.48 ms, and Jinja was 11.03 and 8.47 ms in the same tails. These
are descriptive exclusive wall intervals, not PostgreSQL server CPU or a
basis for skipping a check. Jinja's same-thread CPU was 10.94 and 8.46 ms.

**Verification.** Eight observer tests, seven comparison checks and the
installed-hook check passed without opening a socket. The selected native
and Copilot Approval tests passed under both security defaults (42 passed
and 18 skipped each). The executable wheel and installed product members
matched before and after, the database and listener were removed, and all
four retained sample previews stayed ready. This is native signed HTTP,
not a new manual browser walkthrough, Copilot latency result, or hosted
qualification. The backlog checkout is a different history from the tested
wheel and does not contain the same terminal-notice queue flow.

Comparison SHA-256
`4d7a96bdcd22da785358f14fa9e8f748734efd497714dc2dcf5e292f0d6cb76a`.
Evidence manifest SHA-256
`442d5c56f83c9629e31167de7f3cc59c35c9ed7d8a42fa40b95f5e40ff7c7eb7`.

**Next · SS-12 · Separate pending-card decoding from database waiting.**
Select and pin the exact target build before testing a candidate. Use a
stable warmed process to separate scoped pending-query client wait from
local decryption and row assembly, where this trace put them together.
Use matched quiet readings and the older card validation and template
measurements as controls. Preserve the same content visibility, binding,
Audit decisions and role flows. Do not revisit the rejected index or use a
transport symptom to remove authorization or validation work. The hosted
Round 4 limits, separate 500-arrival workload and browser paint tail remain
open.

## One hundred and ninety-sixth local verification pass

**SS-12 · P1 · Separate the pending-card transaction from decode.**
Keep the same signed queue and decisions while locating a cost large enough
for a change. Leave the rejected index and secured read paths untouched
unless the current matched evidence warrants a targeted candidate.

**Neither pending phase qualified as a repeatable lead.** The unchanged
installed `1ab5634` app read stock PostgreSQL 16.16 from a private Unix
socket with a restricted non-owner role and forced row-level security. Two
separate warmed one-worker apps served the same signed 26-card queue, one
with 1,007 outbox rows and one with 50,007. All 128 scored Approver responses
and 16 warmups verified, with the same complete body across densities after
normalizing only the verified CSP nonce and signed-session current clock.
Both Viewer controls returned non-cacheable 403s without disclosure. The
same 27 rows were read for every observed request, with the owner-only
card correctly omitted from the 26 visible cards and the foreign card
excluded. Unchanged exact Audit holds, key requests, partial vote controls
and split receipt were rechecked. No key was issued.

The scored client requests alternated quiet and observed within the same
instance and warm connection in AB, BA order, 16 pairs of each order per
density. All 64 observed originals joined exactly to the native records.
The transaction finishes before the authenticated row decode. The phase
figures below are medians of elapsed client wall, including scheduling,
not PostgreSQL server execution. Marker time is nested in the transaction
and must not be added to it.

| Fixture and order | Entire pending read | Transaction | Authenticated decode | Marker observation | Matched full-response share of entire pending read |
| --- | ---: | ---: | ---: | ---: | ---: |
| Sparse AB | 7.18 ms | 4.90 ms | 2.36 ms | 0.28 ms | 16.6% |
| Sparse BA | 6.91 ms | 4.12 ms | 2.39 ms | 0.43 ms | 16.5% |
| Dense AB | 3.95 ms | 2.04 ms | 1.74 ms | 0.28 ms | 10.3% |
| Dense BA | 6.28 ms | 3.06 ms | 1.76 ms | 0.27 ms | 12.4% |

The transaction led by the required margin and share only in sparse AB.
In both dense orders its share was about 51–53% of the transaction plus
decode. Matched observer-minus-quiet median deltas of −3.53, −4.01,
−2.35 and +4.88 ms exceeded the respective calibration bounds. Sparse AB
and both dense orders also missed their absolute p95 bounds. These are
descriptive observations, not a qualified CPU, observer-overhead or speed
claim. No tested clone had an encryption migration marker before or after.
A known-positive marker would use a different stock path and was not
measured. Do not change encryption posture checks for a sub-millisecond
observation or move row authentication into the lease.

**Verification.** The two physical stock fixtures and all closed clones
kept the same approvals, signoffs, outbox, governed records and signed
Audit day files through the run. Sixteen harness tests and the exact
installed-hook check passed. Focused manual and Copilot route tests passed
in both security defaults (62 passed and 17 skipped each). The exact wheel
and installed assets matched before and after. Owned listeners, the data
and the disposable cluster were removed. All four sample previews stayed
ready. No application, schema or preview changed. These checks are not a
browser test, actual hosted qualification or signed Copilot timing.

Comparison SHA-256
`68029bc9383d90920e6c24bbd8eab858ee19c02c609311b4a2d9da9906e5068f`.
Nested descriptive evidence SHA-256
`b5c2d6c95d0cf67a8274f45db31b29bad36dc27f8a8e391b50a91c9c3e99f25a`.
Evidence manifest SHA-256
`bc87a76af39e3e95cf661ee1babd93302fb2aa3fb50065623f5ab2180a0ca7d9`.

**Next · SS-12 · Return to end-to-end load and larger user-visible costs.**
Keep the pending read, marker check and index unchanged. Pin the exact
next release target, then take a matched stock baseline of the full signed
workflow against the Round 4 100-arrival screen. Keep the separately
reported 500-arrival workload and browser paint tail separate. Use a
repeatable end-to-end miss to pick the next change with enough room to
help. Do not deploy or infer hosted qualification from this local trace.

## One hundred and ninety-seventh local verification pass

**SS-12 · P1 · Recheck the local Round 4 100-arrival target.**
A person arriving with other signed users should receive the complete
permitted page without retry. Require at least 95 original valid
responses strictly under two seconds in each of two untouched local runs.
Use the same native roles and durable controls as the earlier reference.

**All 200 complete originals arrived under two seconds.** Two fresh
four-worker apps and two disposable PostgreSQL 16.16 clusters used the
exact `1ab5634` archive. All 779 files and executable modes were attested,
including all 303 packaged runtime members that matched the pinned
wheel byte-for-byte. The signed app ran on CPUs 0 and 1, PostgreSQL on
CPU 2 over its private Unix socket and the driver on CPU 3. The cgroup
shared four CPUs and 16 GiB. The local optional per-worker listeners and
four display slots per worker matched the earlier local method, not the
standard Azure app launcher and separately sized database.

Each native app proved four owned loopback listeners, used 25 disposable
agents and 26 exact pending screened cards, and released 100 distinct
signed Operator originals together. The fixed split was 34 Home, 33
Outside agents and 33 Approvals. Each wave had its own new connector with
capacity 128, no implicit or explicit retries and no timed writes. Role,
signed Audit and offline synthetic setup ran outside the measurement.

| Arm | Valid originals | Strictly under 2 s | Complete valid body p50 / p95 / max, ms | Release to client offer p95, ms |
| --- | ---: | ---: | --- | ---: |
| A1 | 100/100 | 100 | 893.25 / 1,545.57 / 1,638.07 | 25.42 |
| A2 | 100/100 | 100 | 969.85 / 1,536.61 / 1,643.49 | 17.57 |

| Page | A1 p95, ms | A2 p95, ms |
| --- | ---: | ---: |
| Home | 1,525.56 | 1,637.29 |
| Outside agents | 1,620.49 | 1,581.41 |
| Approvals | 1,551.98 | 1,487.26 |

No originals failed, went missing or reached the absolute two-second
line. No shared quota throttling was observed during either wave. The
slowest page by p95 changed between the two arms. Overall p95 remained
below the local target but was higher than the older `38b815a` reference
(1.31 and 1.23 seconds). The two archives and run times were different,
so this is not a measured regression attributable to a code change.
The timings are from one common client release to a validated full body,
not observed server arrival or readiness to paint in a browser.

**Verification.** Twenty driver and store tests and five offline comparison
tests passed. The cold native restart in each arm reopened the same allowed
queue, roster and Audit views and preserved the role denials. Independent
readback preserved all 26 approval records, 25 agent ledgers, 103 session
identities and revocation epochs and 166 signed Audit records across two
segments (one closed day of 64). No votes, outbox decisions or reports
were added during load. All owned apps, clusters, sockets and private inputs
were removed. All four retained previews stayed ready. No product change,
new browser run or hosted Round 4 pass is claimed.

Aggregate SHA-256
`0f2d17cca20fb246378b923021982f5d5cc9925f06f8c47ca04f8abfd7dbca1b`.
Evidence manifest SHA-256
`776e319cf537b97b0cee5d2429b1ae60c5f67460c47cc78e4a2be01e308ea317`.

**Next · SS-12 · Test the current full steady workload.** Keep this exact
local 100-arrival reference and use the stock release listener mode when
establishing the next baseline for 500 people and 100 agents. Keep the
request cadence and actual signed Teams response and durable run evidence.
Distinguish a verified local miss from hosted limits. If the stock screen
misses, use that end-to-end result to select a larger performance change.
Serial, browser paint, the separate 500-arrival diagnostic and hosted
resource qualification remain open.

## One hundred and ninety-eighth local verification pass

**SS-12 · P1 · Verify 500 signed people and 100 agents at steady load.**
The current stock shared-listener build should return at least 95% of
original pages strictly under a second with zero failed pages or signed
Teams requests. Save every acknowledged report and Teams decision and
reopen the same records after a cold app restart.

**The local steady reference passed on the stock shared listener.** All
2,000 of 2,000 pages met the strict one-second target both from client
offer and from their scheduled release. No page or Teams request failed.
All 2,405 logical operations and 2,805 original HTTP attempts completed
by 120 seconds, with no late starts, outstanding work, failed replies or
retries. This covers one current local arm. It is not Azure qualification.

The exact `1ab5634` archive matched all 779 archive files and the 303
packaged runtime files in the verified wheel. The native stock launcher
used one IPv4 loopback listener shared by the supervisor and four workers,
with four display slots per worker. Each worker independently served a
pinned readiness connection before traffic and after a cold restart.
App placement was CPUs 0 and 1, private PostgreSQL 16.16 CPU 2, driver CPU 3,
inside the shared local four-CPU, 16-GiB cgroup. No quota throttling was
observed. Azure's separately sized app and database were not used.

The signed workload gave each of 500 Operators a page every 30 seconds
for two minutes. One hundred agents each submitted four screen-and-report
turns. Five separate signed offline Teams card rejections ran through the
real inbound verifier and decision handler. Only local key discovery and
outbound services were replaced in the disposable fixture. They were all
acknowledged as terminal rejections at HTTP 200, not auth errors. The run
reports were completed-report calls, not live start, heartbeat or stop.

| Page | Valid originals | Client offer to full body p50 / p95 / max, ms | Scheduled release to body p95, ms |
| --- | ---: | --- | ---: |
| Home | 667/667 | 34.58 / 86.22 / 249.54 | 91.59 |
| Outside agents | 667/667 | 33.82 / 84.43 / 276.72 | 84.89 |
| Approvals | 666/666 | 34.31 / 79.22 / 231.74 | 82.71 |
| All pages | 2,000/2,000 | 34.27 / 83.10 / 276.72 | 85.73 |

Screen and report HTTP p95 were 107.83 and 145.87 ms. Full agent turns had
244.13 ms p95. The slowest of the five Teams bodies took 368.49 ms. That
small sample is not a stable tail estimate, and a call under mixed load
does not decide the serial 200 ms gate. The older `38b815a` local steady
p95 was 45.41 ms with a different archive and per-worker listener mode.
This is not a controlled regression or listener-mode comparison. Current
numbers time complete HTTP responses, not browser paint.

**Verification.** The readiness harness first refused a setup-only CPU
pinning check before the listener existed. The strict ownership and
process-generation check was applied after listener bind, and three
socket-free tests verified that boundary. No traffic had been measured
in the first attempt or was replaced. Thirty-two workload/store tests and
six comparison tests also passed. The selected signed Teams, agent report
and emergency-stop tests passed in both security defaults (121 passed and
3 skipped each). Independent readback verified all 400 exact run
reports and ledgers, five delivered exact decision outbox rows and matching
signed Audit records, and 21 untouched pending cards. The cold native app
read the same decisions and pending cards, and independent reconciliation
matched again. Both worker groups and the private PostgreSQL cluster and
fixture were removed. All four sample previews remained ready. No code or
hosted environment changed.

Comparison SHA-256
`5b2fead372d157207e5416e2f4610026837ab573e4821f8753e5534c1894663d`.
Evidence manifest SHA-256
`b318d83365eac9b6d63b832defcc88d334f7dec02792b1de15b7c0c933fa7382`.

**Next · SS-12 · Verify the current serial under-200 ms gate.**
Keep these valid local steady and 100-arrival references. On the exact
stock shared-listener build, run the signed serial read, agent and Teams
operations separately from mixed traffic. Preserve every original, refresh
nothing to hide a miss, and check cold report and decision readback. If a
path misses, compare its client and admitted processing time before
choosing a change. Hosted and browser results and the separate
500-arrival diagnostic remain open.

## One hundred and ninety-ninth local verification pass

**SS-12 · P1 · Recheck the current serial under-200 ms target.**
One human and one active agent should receive the six benchmark responses
strictly under 200 ms with no failure or retry. Verify the signed writes
against durable evidence and reopen the same records after restart.

**Both fresh local arms passed.** Each returned all 144 valid complete
responses strictly under 200 ms. There were no failures, missing calls or
retries in either arm. First-four-round prefixes both scored 24/24 with
maxima of 110.34 and 106.29 ms. Those are nested prefixes, not two extra
fresh runs. The pinned `1ab5634` archive matched all 779 archived file
bytes and executable modes and the 303 packaged runtime files in the
verified wheel. No product or database change was measured.

Each fresh app used the stock shared IPv4 listener and four native workers
on CPUs 0 and 1, PostgreSQL 16.16 on CPU 2 over an owned Unix socket and
the driver on CPU 3. The shared four-CPU, 16-GiB local quota showed no
throttling during either measured period. This is not the separate Azure
app and database placement. One warmed client made sequential calls on
behalf of one signed Operator, one reporting agent and a distinct local
Teams Approver. Only the three page GETs were warmed. The first screen,
report and Teams decisions remained in the score. The fixture had 500
signed Operator identities, 100 enrolled agents and 50 exact pending
cards per arm. Of these cards, 24 were fresh Teams actions and 26 stayed
pending. Timed measurements ended at complete HTTP bodies, then waited
for semantic validation before the original counted.

| Operation | A1 p95 / max, ms | A2 p95 / max, ms | Strictly under 200 ms across both |
| --- | --- | --- | ---: |
| Home | 44.57 / 77.28 | 51.55 / 99.26 | 48/48 |
| Outside agents | 36.23 / 92.42 | 40.27 / 47.46 | 48/48 |
| Approvals | 46.53 / 58.78 | 49.12 / 92.58 | 48/48 |
| Screen | 46.77 / 80.94 | 66.29 / 97.61 | 48/48 |
| Report run | 84.07 / 134.22 | 121.40 / 167.07 | 48/48 |
| Teams decision | 82.81 / 110.34 | 106.29 / 119.59 | 48/48 |
| All originals | 77.28 / 134.22 | 92.58 / 167.07 | 288/288 |

Reporting a completed run had the highest measured p95 and max in both
arms, with 33 ms of headroom to the 200 ms limit in the slower arm. The
historical `38b815a` serial max was 107.16 ms, but that reference used the
opt-in per-worker topology and a different archive. These are measurements
of the six fixed HTTP operations, not a controlled speed change, browser
paint, all API routes, or live-agent or emergency-stop operations.

**Verification.** Thirty-nine serial driver and receipt tests and six
comparison tests passed, including strict edge and durable failure cases.
Each arm independently matched 24 completed reports with their goals,
episodes and ledgers, 24 delivered Teams decision receipts, 24 signed
Audit decisions and 24 signed Channel Activity notes. Cold native startup
reopened the same 24 terminal bound cards and the 26 pending controls.
The restricted store reconciliation matched again. Both worker groups per
arm, test listeners, clusters and private input artifacts were removed.
The four retained previews stayed ready. The current local steady and
serial references now use the stock shared listener. The current local
100-arrival reference used the optional per-worker listeners. None of
these is a new hosted or real-provider acceptance run.

Comparison SHA-256
`fa99694d7f32bb9bdb91903ce59de22f0d45dd712f4a82a0374b28c003f654e6`.
Evidence manifest SHA-256
`3d520c852f6976cc1c0869d3720658539179cf9457386468c983be2e62b1dc20`.

**Next · SS-12 · Reduce the cost of completed-run reporting.** Its larger
serial tail repeated on both clean apps, and the current steady run's
report-body p95 was 145.87 ms. Keep the signed idempotency and durable
report contract. Measure where the current request spends time across
validation, ledger write and report persistence with matched quiet
controls before proposing a change. Keep the stock-listener 100-arrival
check, separate 500-arrival workload, browser paint and actual hosted
qualification open.

## Two-hundredth local verification pass

**SS-12 · P1 · Attribute completed-report cost without changing ingestion.**
Keep exact signed admission, idempotency, report persistence and separate
Audit delivery. Identify a repeated material cost before choosing a change.

**The extra locked ledger read did not justify a patch.** In both observed
arms, the largest named part of completed reporting was work during the
completion lock, not waiting to acquire it. The specific second strict
ledger read took 1.71 and 1.51 ms at the median. It fell below both the
2 ms size floor and the 5% matched share of the report-handler interval.
One of four observer calibration checks also missed. The phases are
therefore useful descriptive evidence, not a product improvement or a
causal estimate of observer overhead.

The exact `1ab5634` archive kept the same stock shared native listener,
four workers, app CPUs 0 and 1, private PostgreSQL 16.16 on CPU 2 and driver
on CPU 3 in the shared local four-CPU, 16-GiB quota. Each fresh app retained
the same 24 rounds of six signed/native HTTP calls. Complete report bodies,
Teams responses and the original signed receipt checks all matched their
fixtures. All 288 serial originals were valid and strictly under 200 ms.
Only the 24 report POSTs per arm carried the fixture ordinal, 12 quiet and
12 observed. Opposite first-pair orders balanced AB and BA in each arm.
No timed writes or request retries were added by the observer. The exact
current timed report has zero cost, one tool call and a fresh key. It is
not a measured replay, report during outage or live start/finish flow.

| Report interval or control | A1, ms | A2, ms |
| --- | ---: | ---: |
| Complete report HTTP p50 / p95 | 64.10 / 74.65 | 72.08 / 83.60 |
| Complete Teams control p95 | 79.41 | 135.47 |
| Whole report handler median | 46.79 | 58.50 |
| Completion lock acquisition median | 1.35 | 1.75 |
| Work while holding and releasing the completion lock, median | 23.22 | 28.83 |
| Exact keyed goal origin median | 5.77 | 7.25 |
| Second strict locked ledger read median | 1.71 | 1.51 |
| Signed report Audit call median | 3.34 | 2.91 |
| Drift observation median | 6.59 | 8.50 |

The four signed matched observed-minus-quiet median differences were
+0.53, −0.59, +7.70 and +1.06 ms. The third exceeded its 5.93 ms bound.
The second strict read's median shares of matched handler time were
3.75% and 2.54%. Outer elapsed, worker CPU and nested times are reported
separately and not additive. Database-client and commit spans are not
PostgreSQL server CPU. Teams are a separate unmodified traffic control.
No measured phase or slow original was replaced.

**Verification.** Sixty-nine socket-free checks plus four subtests and
both clock-edge tests passed. The targeted unchanged report, retry, Audit
and emergency-stop suites passed in both security defaults (146 passed
and one skipped each). The initial offline fold rejected a few
microsecond-scale differences between separately sampled wall and CPU
clocks. A bounded scalar allowance read the original files without
changing a wall time, pair rule or underlying sample. The verified runtime
matched the wheel package before and after. Both arms preserved the full
24-report and 24-Teams durable inventory and 26 pending controls. A separate
signed Audit check matched all 24 report events per arm one-to-one with
the exact accepted goals, with the same receipt digests after cold restart.
Owned databases and processes closed and all four sample previews stayed
ready. No product change, hosted result or browser performance claim.

Comparison SHA-256
`df2a2b7a39d04340c2b0ab44aa4b5b704da9b807dd815d1ad223eb5fa0ba2a2d`.
Evidence manifest SHA-256
`5808db2a346c7b6e3359ad51d2b73cfb7a2e054a06fecb244a390201f42250b1`.

**Next · SS-12 · Test less database work inside report completion.**
Keep the redundant-read change out. Inventory the ordinary World
transactions while the completion lock is held. Test one narrowly scoped
change only if it saves material database work while preserving the
same-key race, partial-episode recovery, exact meter and separate signed
Audit behavior. Use independent native and database readback for the
original and retry. The stock-listener 100-arrival check, separate
500-arrival workload, browser paint and actual hosted qualification remain
open.

## Two hundred and first local verification pass

**SS-12 · P1 · Qualify a narrower report write and the stock 100-arrival
target.** Reduce database waiting only if it makes completed reports
measurably faster without changing their receipts. Verify that at least 95
of 100 original signed page arrivals complete strictly under two seconds in
each unchanged native shared-listener run.

**The report-write candidate stayed out.** The detached candidate `2ec5641`
requested pipelining only for the completed-report PostgreSQL episode UPDATE.
It used the default transaction until the current workspace had a known
positive encryption migration marker. Episode creation, the UPDATE
predicate, encrypted fields, transaction boundaries, spend, and the
separate Audit stage were unchanged. No release, preview or product branch
includes the candidate.

The two matched pooled PostgreSQL 16.16 fixtures used forced row-level
security and strict at-rest encryption, with a private Unix socket and the
same eight-connection pool ceiling used by the native fixture. Each of the
two marker postures verified 116 independently written, sealed and scoped
episode rows. In each posture 48 adjacent uninstrumented pairs used
alternating order, in addition to four warm pairs and six separately
instrumented control pairs. The steady marker was seeded only into the
wholly sealed synthetic store before loading those rows.

| Encryption migration marker | Stock-first latency saving, median ms | Candidate-first saving, median ms | Driver waits with matching READ wake, stock → candidate |
| --- | ---: | ---: | ---: |
| Absent, default fallback | −0.391 | +0.031 | 4 → 4 |
| Present and known | −0.222 | −0.093 | 3 → 3 |

A negative saving means the candidate was slower. Knowing the marker was
not enough to make the UPDATE faster. On that path total driver wait calls
increased from three to five, and matching readiness wakeups increased
from four to twelve. The counted READ waits are driver-generator
observations, not a count of server round trips, network packets or
PostgreSQL CPU. There was no measurable wait removal or ≥1 ms paired
median benefit. The predeclared direct gate failed, so no timed HTTP
candidate comparison or rollout followed.

The focused report, retry, Audit and stop tests, including six new
candidate checks, passed in both security defaults (152 passed and one
skipped each). Ruff passed on the candidate. Eight observer tests passed,
including the installed psycopg C waiter, error propagation and restoration.
The direct comparison SHA-256 is
`888e5284fe806a1c7aa49f98783f130b577c543c28d745e982619936b88a86a8`.
Direct evidence manifest SHA-256
`105a22775aa8489df23c12c83f02fca952ec7bd29c9a17d6a9fd4602cdd040b7`.

In a separate untimed real PostgreSQL run, a synthetic CHECK constraint
rejected the episode UPDATE after the report created one open episode.
The initial harness expected the raw database error at the outer call
and correctly refused to score a translated error. The corrected witness
checked the exact database rejection inside the episode write and the
existing generic refusal outside it. No application error handling was
changed. A fresh process retried the same key, reused the open episode
and metered it once. Equal-key concurrent requests returned one result
and one duplicate, and the same key and agent ID in a different
workspace remained independent and invisible to the other workspace.
Both stock and candidate preserved four reports, four closed episodes
and four independently verified signed Audit entries apiece after
another clean process start. This was not HTTP or browser timing.

Report recovery evidence manifest SHA-256
`6465fd911f0820145c24ed03f4f8174d0393989a700207a8f195b6d537040aae`.

**The current stock shared listener met the local 100-arrival target in
both fresh runs.** Each app used the unmodified `1ab5634` product, the
four-worker shared IPv4 listener with all four workers independently
proved ready, and four display slots per worker. App workers ran on CPUs
0 and 1, private PostgreSQL 16.16 on CPU 2 and the driver on CPU 3, under
the shared four-CPU, 16-GiB local limits. All 779 archive files and modes
were checked, including all 303 packaged runtime members from the verified
wheel. There were 100 distinct signed Operators, 25 enrolled agents and
26 real pending cards. All requests began at one common release, with
34 Home, 33 Outside agents and 33 Approvals. The timed segment was pages
only. It did not submit writes, steer requests to workers, follow redirects
or retry original requests.

| Arm | Valid complete originals | Strictly under 2 s | Complete body p50 / p95 / max, ms | Client offer p95, ms |
| --- | ---: | ---: | ---: | ---: |
| A1 | 100/100 | 100 | 920.24 / 1,542.37 / 1,628.50 | 24.16 |
| A2 | 100/100 | 100 | 858.39 / 1,682.95 / 1,807.17 | 22.56 |

| Page | A1 p95, ms | A2 p95, ms |
| --- | ---: | ---: |
| Home | 1,603.99 | 1,733.00 |
| Outside agents | 1,542.37 | 1,727.06 |
| Approvals | 1,516.38 | 1,679.14 |

Home had the highest page p95 in both runs. No originals failed or were
missing and no shared CPU quota throttling was observed. Timing is from
common client release to a verified complete HTTP response. It does not
include browser paint or identify server arrival times. The earlier
per-worker listener trials were at a different time and are not a
matched topology comparison.

**Verification.** Twenty-five socket-free burst tests and two subtests
passed. Signed native role checks and cold app startup reopened the
permitted pages and retained denials. In each run independent readback
preserved 26 pending approvals, 25 agent ledgers, 103 session identities
and 103 revocation epochs and 166 signed Audit entries across two
segments. The measured page loads added no agent reports, votes or
outbox rows. The private workers, databases, temporary credentials and
listeners were removed. All four existing sample previews stayed ready
without a restart. No hosted qualification or new browser walkthrough
is claimed. The earlier stock serial and steady results and the current
100-arrival result cover the three local reference targets separately,
not a single hosted qualification run.

Stock burst comparison SHA-256
`fbfee5bea977c476b5db310a6df60a2fb705f4520b2c74714ee413b516c968db`.
Stock burst evidence manifest SHA-256
`1e1d5281ac6fbd4b292c2030dddac84d4d0b4e110888d85bbf3f87eb8f4f5e6e`.

**Next · SS-12 · Address the heavier burst and browser tail.** Run the
separate 500-simultaneous-arrival workload on the current stock release,
preserving every fully signed original and the independent role and
durable witness. If the tail repeats, separate worker imbalance from
saturated display slots before changing page assembly. Keep the observer
out of the untouched stock runs.
Do not conflate this 500-arrival diagnostic with the Round 4 500-person
steady workload. The normal browser paint tail and the actual hosted
release verification remain open.

## Two hundred and second local verification pass

**SS-12 · P1 · Reproduce the 500-arrival tail on the stock listener.**
Account for every signed page original and verify the same permitted and
denied records after cold startup. Locate the same-request delay without
replacing the untouched reference with instrumented timings.

**The heavier burst completed without failures, but the tail persisted.**
Both fresh stock arms used exact `1ab5634`, the pinned wheel's same 303
runtime files and the same four-worker shared IPv4 listener. App CPUs
were 0 and 1, the private PostgreSQL 16.16 socket server used CPU 2 and
the driver used CPU 3, under a shared four-CPU, 16-GiB quota. Every wave
had 500 distinct signed Operators, 100 enrolled agents and 26 real pending
cards. All originals were released together, with 167 Home, 167 Outside
agents and 166 Approvals. The fresh 512-connection client did not retry
or redirect. There were no timed agent or Teams calls or business
mutations. No app source, listener behavior or capacity changed.

| Stock arm | Valid originals | Strictly under 2 s | Complete body p50 / p95 / max, ms | Offer p95, ms |
| --- | ---: | ---: | ---: | ---: |
| A1 | 500/500 | 96 | 4,181.45 / 7,115.49 / 7,702.05 | 89.53 |
| A2 | 500/500 | 100 | 4,188.60 / 8,065.00 / 8,837.88 | 85.46 |

| Page | A1 complete-body p95, ms | A2 complete-body p95, ms |
| --- | ---: | ---: |
| Home | 7,168.87 | 8,064.56 |
| Outside agents | 7,053.06 | 8,066.45 |
| Approvals | 7,093.73 | 8,065.00 |

The two-second count is descriptive under this 500-simultaneous shape.
The earlier 100-simultaneous and 500-user steady targets were measured
separately. These times measure release to full validated HTTP body,
not browser paint, actual wire arrival or hosted performance.

**Independent readback.** Forty offline stock harness tests and two
subtests passed. After both bursts and cold app restarts, each arm still
showed the exact 26 pending approvals, 100 agent ledgers, 503 session
identities and revocation epochs, and 391 verified signed Audit entries
across two segments. The original signed native route controls and role
refusals still held. Each independent store comparison retained no
new votes, outbox events, goals, episodes or reports. Session activity
timestamps are outside the durable equality check. All private workers,
inputs, socket and cluster closed. The stock comparison SHA-256 is
`db8ae613dda19395ff4b81503335a5bc50d4be9cc51d9a277d958510d57ff048`,
and the stock evidence manifest SHA-256 is
`d8f58fae1f2fca5677ec5e0250cfa45441d0d4fd51fddec3019ead88c3afd636`.

**One traced arm suggested uneven queuing, but missed calibration.** All
500 observed responses joined one-to-one to a serving worker and original
display-slot wait, with no response failures. Each worker reached four
occupied display slots. The most-loaded worker handled 220 ASGI originals
and all 25 slowest complete responses ranked from common release. During
82.25% of those requests' summed slot waits, a peer had fewer than four
observed holds and no observed queue. This is overlap on the same original
requests, not elapsed wall time summed across peers. It does not prove
unused CPU, kernel connection routing or capacity to serve a transferred
request. In the separate offer-relative ranking, the median slowest-25
waiting share was 93.40% of offer-to-body time. Outer ASGI emission was
10.55 ms p95 in the same arm. These timings are not CPU, wire delivery or
browser paint.

| Observed worker | ASGI originals | Slowest 25 by common release | Slot wait p95, ms | Slot hold p95, ms |
| --- | ---: | ---: | ---: | ---: |
| w1 | 220 | 25 | 9,183.44 | 353.55 |
| w2 | 165 | 0 | 6,237.32 | 381.73 |
| w3 | 24 | 0 | 1,687.86 | 497.70 |
| w4 | 91 | 0 | 4,836.75 | 388.27 |

The observed overall p95 was 9,930.68 ms, above the predeclared
8,824.03 ms ceiling. Each route also fell outside its calibration
envelope. Client offer p95 was 606.68 ms in the observed arm versus
89.53 and 85.46 ms in the untouched arms. These are actual transport-call
entry clocks, so the mismatch was not confined to measured server slot
work. The experiment does not isolate the cause of the mismatch. No
original was retimed and the measured observer was not replaced.
The skew is a plausible lead, not proof of the cause of the untouched
p95 or a basis for changing the listener.

Eight socket-free observer checks and eight independent calibration and
tail-join checks passed. The observed arm repeated the native cold
role checks and independent exact durable record and signed Audit
readback. All owned resources closed and all four retained sample
previews stayed ready. No product settings were changed or deployed.

Observer comparison SHA-256
`1e98c4e3c2b411810c3469eea92ca289d7d4dcada905f70a6e1bcf5f3c3ae26a`.
Observer evidence manifest SHA-256
`24045babe8cd49ab6595cc01037343e72e0e708265fab99100d99d39719907dd`.

**Next · SS-12 · Match the driver release before attributing worker
skew.** Keep the stock 500-arrival reference. Start with a lighter
worker and slot observation and a matching unobserved control carrying
the same diagnostic ordinal. Check original offer schedules as well as
complete bodies before using worker time. Do not promote or tune the
listener on the uncalibrated trace. If a matched observation supports
skew, compare the existing opt-in listener with the stock listener in
both orders with unchanged signed evidence, then qualify realistic
ingress connection reuse separately. The 5.19-second browser concern,
browser paint and hosted verification remain separate open items.

## Two hundred and third local verification pass

**SS-12 · P1 · Calibrate a lighter worker trace against the same marked
stock arrivals.** Keep every original and its role and store evidence.
Compare client offer and full-body timing before using a worker trace
to prioritize a listener change.

All arms used the same untouched `1ab5634` product and verified wheel,
the stock shared listener with four workers and four native display slots
per worker, app CPUs 0–1, PostgreSQL 16.16 CPU 2 on its private Unix socket
and driver CPU 3 in the shared four-CPU, 16-GiB local envelope. The sequence
was fresh A1 quiet, B1 light, B2 light, A2 quiet. Every timed burst used the
same fixed 500 signed Operators, 100 synthetic enrolled agents, 26 bound
waiting cards, 167/167/166 route mix and fresh capacity-512 connector. It
sent the same ordinal in either mode, with no timed business writes,
agent calls, redirects or retries. Quiet loaded no worker observer.
The light mode passed HTTP send through unchanged and recorded only
ASGI entry and actual slot enter, acquire and release for the joined
original. Per-worker buffers were written after shutdown. The signed
client independently verified complete response status and content in
all four arms. No product files, app listener setting or preview changed.

**The heavier imbalance did not repeat. The trace remains descriptive.**
Every arm completed and verified all 500 original pages. Both light
traces joined every original to its real serving worker and slot. The
largest worker received 146 and 145 requests, against 220 in the earlier
full trace. Queuing remained substantial, but the overlap with a less
occupied peer did not repeat at the earlier size. No listener setting
was changed or promoted.

| Arm | Valid complete pages | Strictly under 2 s | Complete body p50 / p95 / max, ms | Client offer p95, ms |
| --- | ---: | ---: | ---: | ---: |
| A1 quiet | 500/500 | 114 | 3,938.70 / 7,161.93 / 7,571.87 | 89.30 |
| B1 light | 500/500 | 91 | 4,765.49 / 8,298.23 / 8,897.61 | 94.19 |
| B2 light | 500/500 | 99 | 4,500.57 / 7,810.28 / 8,303.45 | 95.68 |
| A2 quiet | 500/500 | 76 | 5,088.24 / 9,143.17 / 9,853.15 | 144.45 |

| Light arm | Worker originals, sorted | Leader among slowest 25 | Slowest-25 median slot-wait share | Leader overlap with a peer under cap and without a queue |
| --- | --- | ---: | ---: | ---: |
| B1 | 110 / 111 / 133 / 146 | 25 | 96.40% | 14.79% |
| B2 | 109 / 118 / 128 / 145 | 18 | 94.44% | 6.24% |

Slowest originals are ranked by release to complete body. Peer overlap
is measured on the same queued originals as a share of their summed
queue time, not spare CPU or a counterfactual. No more than four actual
holds per worker were seen. Overall slot-wait p95 was 7,892 and 7,355 ms,
while slot-hold p95 was 513 and 491 ms in the two light arms. These
phase observations do not prove where the *untouched* p95 comes from.

**Predeclared comparison.** Pairwise offer p50 and p95 met the 50 ms
placement bound overall and on every page. The quiet A1 matched the
earlier untouched reference. Quiet A2 missed the earlier offer p95 and
body p95 envelopes overall and on all three pages, without any trace
installed. Body p95 missed on Home, Approvals and overall in the first
opposed pair and on Outside agents in the second. The observed effect
changed direction across orders. Neither light run met the predeclared
175-original leader floor. There was no qualified phase attribution or
basis to promote a listener change. These local page-only full-body
times do not requalify hosted performance, browser paint, the separate
100-arrival target or the 500-user steady workload.

**Verification.** Thirty-eight guarded harness tests, two independent
light-observer tests and five arithmetic/eligibility tests passed.
Each signed cold restart and independent readback preserved 26 pending
approvals, 100 agent ledgers, 503 browser identities and revocation epochs
and 391 verified Audit entries across two segments, with no new
decisions, outbox events, reports or goals. Every original was retained.
No shared quota throttling was observed during any measured burst. All disposable
clusters, workers, ordinal files and sockets were removed, and all four
existing sample previews remained ready. No hosted use or new browser
walkthrough is claimed.

Independent calibration SHA-256
`15d899a1a0753d221cf628949ded622d7d3633b92dfa2cfb4d1fbdc0cec9f04e`.
Run evidence manifest SHA-256
`0d9635fafa9e0e832c807167a9b2bfec1639ebbd88ce5127e15d7de164ac3481`.

**SS-06 and SS-12 · P1 · Take a pending Teams approval straight to its
review.** The stock card opens the whole waiting queue and anchors to the
target afterward. Detached trial `e1ecd30` instead sends the pending
card to the existing exact review URL, with no change to approve/reject
actions, terminal links or cards without a dashboard URL. The intended
outcome is fast navigation to one permitted item, not a queue mutation or
a fix for the 500-arrival or browser-paint tail. The full queue remains
available separately.

Five focused renderer checks passed, and the wider Teams, Approvals and
dual-control group passed in both security defaults (107 passed and nine
skipped each). These are source and test-client results, not a released
change or signed native browser walk-through. Before promotion, follow
the original locally signed waiting and partial Teams card links as an
authorized user, verify Viewer refusal, verify an already closed item
does not display other data or allow a decision, and confirm native exact
review and signed receipts after cold restart. Preserve terminal behavior
and exact pending link semantics, including intake failures and retries.
Then compare the complete navigation time on the same signed fixture
and test a clean package and the full suite. No live Teams call is part
of that local test.

Candidate patch SHA-256
`e7ebf65675b0f8dda957ae651ae1d13ce0d0e2b6251cd941977aaa9774fab94f`.
Candidate evidence manifest SHA-256
`f1abcd27adde85f49d59a34984135f554784a8452b6ba05a1950283bd2bea65f`.

**Next · Verify the exact Teams journey before promotion.** Use the
disposable native signed role and Bot Connector fixtures, not retimed
500-arrival controls, the retained sample app or actual Teams delivery.
For the heavier burst, any future listener-only evaluation must stand
on its own matched end-to-end evidence. Keep the browser paint tail,
real hosted sizing and ingress reuse open.

## Two hundred and fourth local verification pass

**SS-06 and SS-12 · P1 · Verify the exact pending Teams review.** A
waiting or partial Teams card must take an eligible approver straight to
the intended pending review. A Viewer cannot open it, a finished item
does not reveal a different record, and navigation writes no decision.

**The change is verified on local branch `codex/teams-exact-review-link`.**
The branch adds only `e1ecd30` to the tested `1ab5634` product line.
Pending and partial cards link directly to the existing exact review.
Terminal cards and their old queue links, approval commands, authority
and delivery are unchanged. The existing integrated worktree and sample
apps were not changed. No remote branch, merge, Azure deployment or live
Microsoft Teams delivery occurred.

Two independent offline builds produced the same wheel. Its module and
asset bytes matched all 303 installed product members. The only
distribution differences from stock were the Teams link module and its
generated record entry. Both full security postures passed with 5,947
tests passed and 414 skipped each. Fourteen Node checks that were skipped
by the full guarded runs passed separately in each posture. The remaining
skips included physical PostgreSQL, optional native wheels and platform
tests. Ruff and whitespace checks passed. The targeted real PostgreSQL
verification below covers the Teams journey, not the full PostgreSQL
suite.

**Actual local role and restart proof.** The installed wheel started
cleanly in each fresh guarded PostgreSQL 16.16 fixture. Genuine local
synthetic Bot Connector verification produced four signed card replies
and refused the unsigned attempt. Native signed HTTP opened both
returned waiting and partial links, returned 404 from the exact review
URLs of both finished approvals and denied both pending links to Viewer.
Separate controlled Chromium sessions clicked the actual returned waiting
action as Operator-with-approve and Viewer, before and after cold app
restart. The approver saw the one selected card rather than its neighbor
or the full queue. Viewer received 403 and no card. The browser made no
writes, redirects, unexpected requests or query referrer disclosures.
This simulated the click on the returned action, not Microsoft Teams
as a browser application. The three delivered outbox entries and the
three signed decisions matched independently after restart in each
fixture. The 24 extra dense controls retained every pending binding and
no outbox receipt. Both native worker groups, private browsers and owned
databases closed. All four existing sample previews stayed ready.

**Smaller page, with a measured win at 26 waiting cards.** Each
independent sparse or dense fixture used one kept-alive signed native
client, 12 original adjacent pairs and six in each first-position order
after its cold restart. The old queue URL and new exact URL returned the
expected full HTML. The dense comparison checked the same original
binding in every timed response. Bytes below are HTML decoded body
sizes, not wire bytes. A negative saving means exact was slower.

| Pending cards | First URL | Queue body median, ms | Exact body median, ms | Median paired saving, ms |
| --- | --- | ---: | ---: | ---: |
| 2 | Queue | 24.58 | 31.14 | −7.51 |
| 2 | Exact | 23.45 | 29.22 | −4.58 |
| 26 | Queue | 31.13 | 22.47 | +8.66 |
| 26 | Exact | 27.64 | 19.12 | +9.29 |

Exact served 23,354 bytes in both scenarios, versus 25,848 for the sparse
queue and 79,479 for the dense queue. The 26-card case cleared the
predeclared 2 ms median paired saving in both orders. The two-card
case did not, and remains part of the result. Shifting to an exact
record improves navigation and reduces unnecessary queue content, not
every response time. This scoped body result is not a browser-paint,
hosted, steady-load or 500-arrival claim.

Wheel SHA-256
`dd153414043b45d060a3c0da2c135fbbabb4f8e64fbd03312e1915407dba53f9`.
Full-suite evidence manifest SHA-256
`0f1396d4da610cc3b7386babcfb17d219fdcc9625dcb1a958fd2ebef440920eb`.
Sparse native and browser evidence manifest SHA-256
`f7e272fdee1410b956fd45c12f214cae9d7d56d88dc62325fb1f790273921b15`.
Dense native and browser evidence manifest SHA-256
`55f36c4f99805c59ccaa40565314772bb9ed8088404d4888134613e384a96995`.

**Next · SS-09 and SS-12 · Measure the exact signed Copilot agent
lookup.** Count any repeated workspace revocation read between the
Isolation and Pause controls for an eligible administrator. If material,
test only successful same-lookup reuse while keeping fresh review/apply
and fail-closed behavior independent. Verify exact links, scoped denial,
unreadable records and recovery, and measure signed native body and
visible browser result separately. Keep the earlier 5.19-second browser
tail, hosted sizing, proxy reuse and live Teams installation in scope as
separate unresolved verification.

## Two hundred and fifth local verification pass

**SS-09 and SS-12 · P1 · Verify the repeated read on an exact Copilot
agent lookup.** Measure the real workspace revocation document reads
used to offer Isolation and Pause or Resume, without sharing authority
with a later reviewed action.

**The duplicate was real, but the speedup is unqualified.** The stock
`e1ecd30` installed wheel read the same scoped PostgreSQL document twice
on all eight active-Admin and eight ordinarily paused-Admin lookups at
each fixture size. The timers below surround the extra native registry
read; they are neither PostgreSQL server CPU nor a measured whole-body
savings. Warm whole-body medians were collected separately, without the
observer, from 12 original GETs per state per stock fixture.

| Synthetic revocation records | Admin target | Second read median, ms | Stock complete body median, ms |
| --- | --- | ---: | ---: |
| 2 | Active | 0.66 | 58.03 |
| 2 | Ordinarily paused | 0.90 | 55.44 |
| 102 | Active | 1.36 | 67.16 |
| 102 | Ordinarily paused | 1.61 | 61.77 |

The small registry missed the 1 ms preflight screen. The separate
102-record fixture passed it, but even there the read was a small
portion of the full response. The 100 extra entries were unrelated
synthetic revocations, not additional enrolled agents or a measured
tenant distribution. The two fixtures were fresh runs rather than a
causal measurement of registry size.

Detached `5dffd3f8` shared only the successful exact requested agent
read within one PostgreSQL GET, including a successful absence. If the
first read throws, the other optional action still performs its own
read. Role, page, Trust and emergency-stop checks stay independent.
Strict review and apply still do their own fresh checks. The tradeoff
is that the two previews describe the same successful observation,
rather than potentially seeing a change between two separate reads.

The exact installed candidate physically moved healthy Admin from two
reads to one for all 16 tagged active/paused originals in the larger
fixture. The Operator still read once and did not receive the Isolation
action. Viewer, hidden Auditor and missing-target requests did no
optional control read. The protected case still offered the appropriate
Isolation release and no ordinary Pause/Resume control. Both stock
fixtures and the separate candidate each joined all 30 tagged originals
and verified a four-worker app, preserved their own exact signed role
responses after a fresh native app start, retained scope refusals and
left governed records and signed Audit bytes unchanged. This is not
literal byte parity across independently seeded installations. No
change was promoted and no uninstrumented candidate latency, new
browser walkthrough, or cloud inference is claimed.

The installed candidate package was built offline. Only the two
intended runtime modules and their generated record entries differed
from stock. Tests are not packaged. The focused scratch observer and
signed proof tests passed.

The wider guarded Copilot and control group passed in both security
defaults, with 54 passed and 21 skipped each. It covers the failed first
read, a fresh next GET, and the independent stricter review path. The
candidate stays held pending a worthwhile matched body result. All
disposable workers, database resources and private inputs closed.
All four retained sample previews stayed ready.

Two-record stock evidence manifest SHA-256
`a5729521b7c76f7c920bc19d576edde5a32d2f8f9d8d0ad3eccb6315132da880`.
102-record stock evidence manifest SHA-256
`478c16c85bf97cd9540f328ce65c3634f2b6821744ddf0c6e6f9e5400b2db603`.
102-record candidate evidence manifest SHA-256
`b8af2d1e048924111bf88c4e9a537d37eee162b7544b5456c688d4a34babdb91`.
Focused tests manifest SHA-256
`cd906a11064d92c47f3b6e660daaf291918aa7b6abedd6bd2529449353f12e63`.

**Next · SS-12 · Compare listener modes directly at the heavier burst.**
Keep the stock and traced 500-arrival results intact. A fresh four-arm
test is staged against the verified `e1ecd30` installed wheel. Two
offline ABI checks verified the corrected listener mode reaches both
native launch paths. Run default
shared versus the existing opt-in per-worker listener in both orders
with the same original signed load and separate cold/storage witnesses.
Use the predeclared placement and tail screens. This is paired
end-to-end evidence, not a causal claim about the earlier uncalibrated
worker trace, a change to the default or a fix for browser paint.
Any hosted ingress/keepalive qualification and the 5.19-second browser
concern remain open.

Listener comparison launch manifest SHA-256
`728f0a5426f4dceb4ada42de6d790d23fb508ab4cc7fa2935746ebc38b317185`.

## Two hundred and sixth local verification pass

**SS-12 · P1 · Compare the native listeners at 500 arrivals.** Test the
default shared listener and existing opt-in per-worker listener directly.
Keep the same signed workload, verify the original records across cold
startup, and require a repeatable body-time gain without slower sibling
pages or materially different client offers.

The fixed order was shared A1, opt-in B1, opt-in B2, shared A2. Each arm
used the exact verified installed `e1ecd30` wheel, a fresh private
PostgreSQL 16.16 database, four app workers with four display slots
each, app CPUs 0–1, PostgreSQL CPU 2 and driver CPU 3 under the common
four-CPU, 16-GiB local cap. The product came from the wheel and the
driver tooling from the matching archive. The only experiment setting
changed was the existing native launcher mode. The distinct native
listener topology and real accepted readiness for all four workers were
checked before timing, then those readiness connections closed.

Each arm retained its original 500 signed Operator requests, one common
release, 167 Home, 167 Outside agents, 166 Approvals, 100 synthetic
enrolled agents and 26 bound waiting cards. The fresh 512-slot connector
did not retry or proxy. No request marker, tracing, browser, provider
or business write was in the timed wave. Complete body ranks include
all original denominators and the fixed 20-second boundary. Offers are
client transport entry, not TCP or ASGI arrival. The comparison does
not isolate kernel routing from the rest of the native mode.

**Keep the shared listener as the default.** All 2,000 original signed
responses verified inside the bound. The opt-in listener was slower on
all three routes in both paired orders. The first order had materially
different client offers, so the full comparison is not qualified.

| Signed complete body p95 | A1 shared | B1 per-worker | B2 per-worker | A2 shared |
| --- | ---: | ---: | ---: | ---: |
| Home | 11.13 s | 13.88 s | 16.16 s | 12.12 s |
| Outside agents | 10.78 s | 14.24 s | 16.53 s | 12.18 s |
| Approvals | 11.29 s | 14.19 s | 16.35 s | 12.14 s |
| All originals, pooled | 11.04 s | 14.13 s | 16.28 s | 12.14 s |

Worst-route p95 was 26.2% slower with the opt-in mode in A1/B1 and
35.7% slower in B2/A2, each relative to its paired shared arm. The
largest per-route client offer p50/p95 shifts were 72.0/119.6 ms in A1/B1
and 8.0/9.8 ms in B2/A2. The reverse-order pair was inside the 50 ms
placement bound. The first order was not, and neither met the required 5%
worst-route improvement or the 5% per-route regression limit. The
comparator retained the full descriptive result as `not-qualified`, with
no eligibility result. This does not identify why one mode was slower or
cancel the older comparison on a different build and workload. No defaults,
product files or preview configurations changed.

**Verification.** Thirty-seven pure driver, store, role and comparator
tests, plus two process-stubbed mode ABI tests, passed in separate
interpreters. The two harnesses use different bootstrap modules named
`uds_fixture` and cannot share a test interpreter. All four arms passed the
same role and data controls on a fresh native startup and after a cold
restart. Original records held in every arm, including 100 agent ledgers,
26 waiting approvals with exact cards, 503 signed session identities and
revocation epochs, and 391 signed Audit records across two segments. No
votes, outbox records, episodes or goals were added. The experiment's
children, temporary app listeners and owned PostgreSQL socket were removed.
All four existing preview readiness probes returned 200 afterward. No
browser, Copilot interaction, mixed writes or remote provider was measured.

Comparison SHA-256
`7c5c9feb951dfcf461acdc6c6888eedec097b7c4b0842a7f5d3049fc6f253a56`.
Verified 26-file evidence manifest SHA-256
`307e90a42a676631af05a5660dab791b45e19e4fe845afe69ec675984d043419`.

**Next · SS-12 · Reduce work on the exact signed Operating Record.** On
PostgreSQL, the full roster load and selected agent's execution-history
load appear to decode the same enrollment sidecar separately within one
GET. First count physical reads on signed Viewer, Operator and Admin with
sparse and execution-heavy fixtures. If material, compare request-local
reuse under identical strict validation. Preserve exact record and newest
history, per-item approval status, failure and denial behavior and
independent next-request freshness. Check body and browser navigation,
manual and applicable Copilot paths, and original state after cold startup.
Do not extend the optimization to writes or call it a burst improvement.

Keep the reported 5.19-second tail separate. Repository evidence describes
it as a hosted mixed HTTP full-body result, not browser paint. Its direct
repeat needs the original workload and separate app and database resource
limits. The earlier local signed roster paint tail is a separate open
browser measurement. A separate normal-speed signed Chromium comparison
can measure the same Outside agents navigation in quiet and under a fixed
local load, keeping document delivery, paint and usable controls separate.
Keep both open alongside the Round 4 release gates.
[Historical workload description](mvw-performance.md#compression-on-signed-pages).

## Two hundred and seventh local verification pass

**SS-12 · P1 · Remove redundant work on the exact Operating Record.** A
signed user should open the intended Outside agent and see current retained
history and approval labels without decoding the whole enrollment record
again. Keep record and role boundaries, strict failures, sibling and next
request freshness, and both manual and Copilot navigation intact.

**The redundant PostgreSQL read was measurable.** On the verified stock
`e1ecd30` wheel, each role's exact HTML and JSON detail loaded the full
sidecar first with Trust and again during history. Each read had a strict
JSON decode. The exact Copilot lookup returned only the link and did not
hydrate history. Study the native and JSON detail separately. Native Drift
and Platform Switch together made two additional single sidecar reads with
strict decodes on all observed target HTML requests. They are outside the
roster and history pair and were not changed.

| Median second SELECT execute plus strict decode | Viewer HTML | Operator HTML | Admin HTML | Viewer JSON | Operator JSON | Admin JSON |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Sparse, 2 enrollments and no history | 0.49 ms | 0.36 ms | 0.63 ms | 1.43 ms | 0.83 ms | 0.39 ms |
| Dense, 32 enrollments and 1,240 retained requests | 5.12 ms | 5.38 ms | 8.23 ms | 4.80 ms | 7.14 ms | 5.24 ms |

Each cell has eight original signed observations. The dense sidecar was
392,291 bytes. The exact target had 40 retained entries, 20 visible in JSON
and one real waiting approval linked by ID. The same-description neighbor
had no history. No provider executed the synthetic histories. The measured
phase adds two per-request intervals. It excludes connection checkout,
fetch, and other page work, and is not a complete-body speedup or CPU time.
The quiet untraced stock dense medians were 106.67–116.56 ms for HTML
and 55.78–58.71 ms for JSON. The dense native result met the predeclared
1 ms materiality floor for all three roles.

**Verification.** All 112 marked originals joined the real workers and
complete role-dependent signed responses, including 16 controls. The
untimed witnesses confirmed exact records, 404 and denied paths, latest
history order, signed Audit and unchanged committed state on both cold
restarts. All fixture processes and private sockets were removed. The four
existing preview probes still returned HTTP 200. The focused stock tests
passed 44 with nine skipped and three deselected in each security posture.
Five scratch observer unit tests and Ruff passed. No browser was exercised
in this stock diagnostic.

Verified stock result SHA-256
`accc2f21089a710960ba2110a3aeb8ee170decb2c366aafe216f5068fa915db2`.
Stock evidence manifest SHA-256
`4536cb347865b951d4401866ba06d99f8393cc696bce16cd1bb4eba36fd8645a`.

**Candidate built for the next check.** Local topic `codex/exact-agent-detail-snapshot`
at `2165d41` reuses only the selected enrollment from the first strict
PostgreSQL snapshot inside the same detail call. SQLite keeps its
separate read path. Approval, spend and live-run reads, write paths and the
auxiliary native checks are unchanged. A concurrent change can affect the
next GET, not switch this GET to another observation midway through its
roster and history. The focused candidate suite passed 54 with nine skipped
and three deselected in each security posture, including ten new signed
regressions for strict-read failure and retry, exact absence and neighbor
separation, newest history, the next-request view and independent approval
status. Ruff and a clean offline wheel build and install passed. All 303
product files match the archive and installed wheel, with only
`maverick/external_agents.py` differing from stock at runtime.

Candidate release manifest SHA-256
`c72abfd3efec9a9df65875575849289338cf6cff90883dd8b03d9cee1b40e8a2`.
Keep the paired body and actual signed browser and cold checks separate
from the stock phase saving. No promotion or hosted gate claim.

## Two hundred and eighth local verification pass

**SS-12 · P1 · Qualify the exact agent snapshot candidate.** Test the
same signed native and JSON record with fewer storage reads. Require a
repeatable dense body-median improvement in both orders without a
meaningful sparse or tail regression. Retain exact role, execution-history,
neighbor and restart evidence whether the speed screen passes or not.

**Keep `2165d41` on its local topic branch.** All 1,152 original complete
bodies verified across sparse and dense fixtures and opposing orders.
For each density, A1 stock, B1 candidate, B2 candidate and A2 stock used
the same owned database and signed original fixture and four fresh native
workers. Each role and surface contributed 24 timed originals after equal
warmup, over one stable HTTP/1.1 connection per arm. HTML differed only in
verified CSP nonce and the display session clock. The JSON hashes matched
exactly. Storage and Audit witnesses matched across all eight arms.
This was quiet loopback body timing, not paint, burst, hosted or release timing.

| Dense candidate minus stock, milliseconds | A1/B1 median | A1/B1 p95 | B2/A2 median | B2/A2 p95 |
| --- | ---: | ---: | ---: | ---: |
| Viewer HTML | +3.01 | +2.11 | −6.45 | −21.88 |
| Operator HTML | +1.39 | −28.05 | −4.66 | −17.36 |
| Admin HTML | +1.16 | −6.20 | −5.07 | +27.40 |
| Viewer JSON | −0.46 | −2.51 | −5.12 | −1.05 |
| Operator JSON | +0.22 | +5.11 | −6.04 | −5.26 |
| Admin JSON | +2.75 | +73.21 | −2.31 | −34.99 |

The dense reverse order was faster at the median for every role and
surface. The first order did not reach the 2 ms improvement in any cell.
The dense Admin JSON p95 moved from 48.14 to 121.35 ms in the first order.
The dense Admin HTML p95 moved from 105.94 to 133.34 ms and the sparse
Viewer HTML p95 from 77.87 to 127.26 ms in the reverse order. The pair
did not clear the tail guard. Measured total app-worker CPU was lower in
both dense pairs (5.63→5.51 s and 5.78→5.24 s). Sparse CPU moved in different
directions. The shared cgroup recorded zero throttled periods during the
scored intervals. That does not attribute body-tail variation to any
specific stage. Do not use the reduced work as a claim of repeatable
user-visible gain. The unchanged default is still the comparison baseline.

Paired result SHA-256
`6de1bd122ed7420978a47c52847838af9e4d89defb02c736883aff08d2dae651`.
Verified paired evidence manifest SHA-256
`c4f38ab78bde55ea14d4bf3eee656f9c85610cad4b950bf9203a7716f515acdf`.

**The functional and cold acceptance passed.** In a separate observed
start, the candidate used one actual joint sidecar SELECT and strict decode
per successful exact HTML or JSON detail, down from two in stock. The
execution-history phase performed no sidecar read. The two extra native
reads and the distinct Copilot lookup were unchanged. All 14 marked
originals matched the role, route, status and complete body checks, including
six successful exact details, two missing details, two Copilot reads and
four unauthenticated or denied controls. Nine authorized response bodies
retained parity across candidate restart. Execution order, the linked
pending approval label and the exact neighbor's empty history were verified
on JSON. No live corrupt-data injection ran. The separate signed automated
cases covered private 503, failure recovery and the next-request state.

Actual Chromium covered manual keyboard navigation and the right-side
Copilot Agent finder for signed Viewer, Operator and Admin, before and
after restart. Each role opened the exact scorecard and distinguished the
same-description neighbor. Only Admin could manage access keys. Each boot
used a fresh guarded browser profile with no off-origin calls, writes,
redirects, unexpected requests or browser errors. Both cleanup witnesses
passed. Thirty-two enrollments, 1,240 retained requests, the linked waiting
approval and two signed Audit segments survived unchanged. The four
existing preview readiness probes all returned 200 after the test.

Acceptance result SHA-256
`08e76a91ddb8df8ef3f08350c24d0256626682831a9398a959b69a7d4fde62c4`.
Verified acceptance evidence manifest SHA-256
`ad4740fbdd6f4fb48d553658b337dc6cd2829063c2e4039294dd6779ba0c7086`.

**Next · SS-12 · Target larger native costs before another release trial.**
Do not rerun this unchanged candidate to replace the observed tails. Size
the independent Drift and Platform Switch reads that remain on the exact
page. On the dense stock fixture their combined median execute-plus-decode
span was 9.66–11.82 ms. Narrow their data lookup or combine only where exact
record scope, current permission and separate failure behavior remain
intact. A stronger body-time improvement is the goal, with the same role,
neighbor, Copilot, signed history and cold checks. Keep the normal-speed
signed roster browser diagnostic and the historical hosted mixed 5.19 s
HTTP result separate. Neither was qualified by this change.

## Two hundred and ninth local verification pass

**SS-12 · P1 · Remove redundant reads from native scorecard panels.**
Opening the exact agent must still show its current Drift and platform
state with the same permissions, known absence and independent failure
messages. Reduce the full enrollment-document work in those panels
without changing Operating Record, API, Copilot lookup or write paths.

**The exact native page now needs fewer full enrollment reads on the
local candidate.** Topic `codex/exact-agent-auxiliary-panels` at `c67caff`
starts from stock `e1ecd30`, independently of held core candidate `2165d41`.
Only a successful strict, fresh auxiliary load is shared by Drift and
Platform Switch in one native PostgreSQL page. The entire source is still
strictly decoded before selecting only the exact agent. A failed first
load is not remembered, so Switch can retry. Independent Drift and Watch
records, visible error and action gates, and next-request freshness remain.
The main detail and the separate read and write endpoints do not use this
reader. A change committed after the successful panel snapshot is picked
up on the next request, not by mixing it into a second panel of this one.

| Observed strict sidecar SELECTs and decodes per exact native GET | Sparse unlinked stock → candidate | Dense linked stock → candidate |
| --- | ---: | ---: |
| Required roster and execution history | 2 → 2 | 2 → 2 |
| Drift and Platform Switch | 2 → 1 | 3 → 1 |
| Total named enrollment reads | 4 → 3 | 5 → 3 |

The extra dense Switch read was the saved-state lookup for a linked,
configured Entra offer. The two named lookups in that phase cost
11.15–12.60 ms median execute-plus-strict-decode across role cohorts.
For both auxiliary phases combined, the dense per-role median moved from
17.75–19.42 ms to 6.99–7.99 ms in the observed apps. These spans exclude
pool checkout, fetch, render and other request work. Do not treat them as
complete-body savings. The sparse record was 1,378 bytes and the dense
record was 392,339 bytes with 32 enrollments and 1,240 retained entries.
The target was linked with a saved disabled state and the same-description
neighbor was unlinked. No provider calls or control actions were attempted.

**Verification.** The linked Viewer test reproduced three strict auxiliary
reads on the exact stock code and one on the candidate. Eight signed
regressions covered separate failures and retry, current enrollment on the
next GET, role gates and preserved direct routes and SQLite behavior. The
focused suites passed 93 tests in each posture, with Ruff and a clean offline
wheel build and install. All 303 runtime files match the exact candidate
archive and installed wheel. Four intended runtime files differ from stock.

All 116 marked originals joined, with 11 authorized complete response hashes
matching per density for stock and candidate, including the exact JSON and
platform readbacks. Actual Chromium opened the exact native scorecard and
right-side Copilot result as Viewer, Operator and Admin before and after
restart. It distinguished the unlinked same-description neighbor. The saved
Entra state showed **Switch back on** to all three roles, but only Admin's
control was enabled. No browser writes, off-origin requests or errors
occurred. The same 32 enrollments, 1,240 retained history rows, linked
waiting approval, saved platform state and two signed Audit segments
survived. Read failure and recovery were covered in focused signed tests,
not by altering the persisted browser fixture during observations.

Candidate release manifest SHA-256
`d10e3800008312687c41bc9ff3cfe02fb25a8b3e8c2c076626f6343c72c5902e`.
Physical/browser result SHA-256
`78d094f554ef37494ca05368b283e01d8aaedf64aa818b4999caec02562098e2`.
Physical/browser evidence manifest SHA-256
`102575e98dad6d155825954c4baaa4cb56cbda3d762309ce98ae875722077cd2`.

**First timing attempt retained without replacement.** Six arms returned
432 valid original bodies. In dense A1/B1, the candidate median improved
10.33–16.25 ms across the roles and p95 improved 8.77–24.54 ms. Before
issuing any B2 originals, an untimed native readiness connection closed.
The reverse dense pair was not measured and the comparison did not qualify.
All owned processes, database inputs and sockets were removed. The exact
cause of the disconnect was not established. Preserve this experiment
separately from any complete confirmation.

First timing result SHA-256
`e7c85a120254014bda801f9c41ea214e7a3da7ddf0c2e9eef6210e7ced702652`.
First timing evidence manifest SHA-256
`247c57034574e2b2149b196af1a93b7c45ada217921f46779b8e903af8df4f4e`.

**A fresh confirmation reproduced the median gain but missed one tail
limit.** After reclaiming only completed, synthetic test scratch, a new
owned trial reseeded each density and ran both orders. The new launcher
could retry only a lost untimed health socket on the same exact worker
set. Three socket-free tests covered that bound and changed-worker refusal.
No readiness retry was needed. None of the partial attempt's results were
reused. All 576 original complete signed HTML bodies verified, with exact
role, JSON, Copilot and platform offers checked outside the clock. Each
cell had 24 originals per arm. The same records and Audit state were
verified at every arm boundary.

| Dense HTML candidate minus stock, milliseconds | A1/B1 median | A1/B1 p95 | B2/A2 median | B2/A2 p95 |
| --- | ---: | ---: | ---: | ---: |
| Viewer | −11.77 | −15.25 | −12.43 | +35.10 |
| Operator | −9.43 | −17.54 | −10.94 | −19.09 |
| Admin | −10.68 | −48.57 | −13.18 | −23.24 |

All dense median gains and every sparse median and tail cell met the
screen. The dense Viewer reverse-order p95 rose from 75.75 to 110.85 ms,
more than the allowed 7.58 ms in that cell, even as its median fell from
65.07 to 52.64 ms. It had two complete responses above 110 ms with the next
slowest at 60.55 ms. Both were the last request of their round, and
shared cgroup telemetry did not register CPU throttling in that interval.
Neither observation explains the cause. No request was discarded. The
local candidate does not pass the whole-page tail screen, so leave it on
its topic branch with the default and previews unchanged. All four retained
readiness probes returned HTTP 200 and disposable listeners were closed.

Confirmation result SHA-256
`c18a74e9c10bddc69c21e91613698e3fc5d4644c3e81a46175f1a082f4fc5afa`.
Verified confirmation evidence manifest SHA-256
`1a872a9eb92a4c835791e3a125cab7fde860332efd01e074e2839b52c439acc4`.

**Next · SS-12 · Attribute the linked Viewer tail without discarding
outliers.** Keep both timing attempts as recorded. On the same signed
linked page, time the Viewer request phases in a separate bounded
observation and compare Operator/Admin and warmed sparse controls. Find
whether the long interval comes before the panel work, during database or
rendering, or after the app is ready to send the body. Keep trace results
out of the quiet release screen. Preserve the prior scenario and treat the
historical hosted mixed 5.19 s result and browser paint separately. Neither
was requalified here.

## Two hundred and tenth local verification pass

**SS-12 · P1 · Locate the linked Viewer tail.** An authorized Viewer should
open the exact linked scorecard promptly. Keep the earlier tail observations
intact and separate within-app work from complete signed body timing before
choosing a fix. Preserve the core, visible role controls and signed records.

**The long Viewer timing recurred, but not in one shared phase.** The run
used the exact held auxiliary candidate `c67caff`, one warmed HTTP/1.1
connection per block and three original signed roles on socket-only
PostgreSQL. It kept a 72-request unhooked dense anchor, 108 quiet and 108
marked requests on one warm dense app, and 36 quiet and 36 marked requests
on a warm sparse app. Role positions and pair order were balanced in the
additional rounds. The earlier alternating round order was also retained.
All 360 authentic complete bodies and safe same-host worker observations
were saved. All original role, exact record, JSON, Copilot, missing and
hidden controls passed. The durable enrollment, linked platform, history,
approval and signed Audit records held unchanged. No product or preview
configuration changed.

The first trace attempt stopped before seeding the fixture or issuing HTTP
originals because Linux does not expose the time namespace and offsets here.
The second confirmed matching boot and the monotonic implementation. The conservative event-order envelope exceeded
the 2 ms client/server guard in both blocks (dense 2.560 ms and sparse
2.651 ms). The primary absolute composition remains `not-qualified`.
The same raw evidence supports a separate **within-app** partition with
server-clock differences only. Keep the initial request and terminal send
outside that server span as one combined remainder, not separate ingress,
network or delivery timings. No recorded bodies were retimed or dropped.

In the dense app, the paired median observation overhead met the guard in
all role and pair-order groups. In sparse, Admin quiet-first added 2.858 ms
against a 2.007 ms bound, so sparse phase coverage is descriptive. There
were two dense Viewer and two Admin observed bodies above both 90 ms and
1.5× their matched quiet median. There were no dense Operator or sparse
nominees. The unhooked Viewer maximum was 83.45 ms from 24 originals.

| Dense marked event | Complete body | ASGI entry to final-body handoff | Where the long span was visible |
| --- | ---: | ---: | --- |
| Viewer round 22, position 3 | 126.28 ms | 121.15 ms | 71.50 ms from Operating Record coroutine return to Drift submission, vs 4.04 ms among 14 ordinary same-role/position traces |
| Viewer round 4, position 3 | 96.27 ms | 91.65 ms | Operating Record worker 36.03 ms vs 16.56 ms, plus longer pre-work and Drift |
| Admin round 21, position 3 | 140.01 ms | 131.90 ms | Operating Record worker 95.70 ms vs 18.40 ms |
| Admin round 27, position 3 | 101.21 ms | 63.39 ms | 37.83 ms of combined client time outside that ASGI span, without identifying which side |

The longest Viewer request did **not** wait unusually inside the Drift
worker or the thread-pool queue. Its Operating Record took 16.52 ms and
Drift 8.02 ms. The non-awaiting handler interval includes feature and
display-permission checks before submitting Drift. That identifies where
to look, not whether authority work, I/O or scheduling caused the delay.
The next largest Viewer Operating Record-to-Drift gap was only 7.06 ms.
The second Viewer tail had a 5.34 ms gap, so this observation does not
establish a repeatable bottleneck or attach timestamps to the old samples.
All three disposable apps, their database inputs and sockets closed, and
all four retained preview readiness probes returned HTTP 200.

Initial preflight refusal evidence manifest SHA-256
`5cbb09da20be9533556c2f1f9377c41e1386735b7a39ec461e4784d1c3b21717`.
Captured causal attempt result SHA-256
`f65583805820df252ccc2090e64d597443b6f6020e7fcd625af65ae60372b39e`.
Captured input evidence manifest SHA-256
`89896e19b915a5cf69f7d028c48eac33116428c2b4396d7742cca2ed1946ddb0`.

Server-relative offline result SHA-256
`83339e2ca3a4e4863369ae6c23171532295510d8eb8774b6609b3803132e6e31`.
Verified offline evidence manifest SHA-256
`4309a9cfe7a60964d001007cdf869202c64dbddb61b6697f48ed24eabbf9ec7b`.

**Next · SS-12 · Split the native handler's unmeasured gap.** On the exact
linked scorecard, measure the existing synchronous feature and display-role
checks using same-thread wall and CPU clocks. Separate the calls from any
surrounding loop delay, and keep the already authorized work and its result
fresh. In a distinct trace split unusually long Operating Record workers
into storage and projection phases without collecting raw queries or
records. Compare matched unhooked controls. Change code only once a
repeatable avoidable cost is visible. Leave the candidate on its topic
branch. The historical 5.19 s hosted mixed HTTP result and browser paint
were not measured here.

## Two hundred and eleventh local verification pass

**SS-12 · P1 · Time the synchronous scorecard display checks.** Keep the
linked Viewer body, role authority and durable record identical. Determine
how much of the gap before Drift belongs to the feature and permission
checks, and whether moving those same checks off the event loop leaves
other requests on that worker less exposed to their wait.

**The display checks use the event-loop thread for about 5 ms per dense
scorecard, but the earlier 71.50 ms inline gap did not recur.** The pinned
`c67caff` extended trace kept all 360 original signed responses, including
72 separate dense unhooked, 108 quiet and 108 marked dense, and 36 quiet
and 36 marked sparse. Enrollments, linked Entra snapshot, history, approval
and Audit data survived. Role, JSON, Copilot and denial controls held. Dense
observer overhead met its calibration guard. Four of six sparse role and
pair-order cells missed, so treat sparse overhead-sensitive comparisons as
descriptive. The absolute clock width guard still missed (2.782 ms dense
and 2.701 ms sparse). Do not estimate separate ingress and delivery times.

The first inline fold also refused 76 dense and 19 sparse rows on its CPU
remainder conservation test. The rejected subtractive remainder exceeded
the wall remainder by a median of 1.013 and 0.361 microseconds respectively.
The exact original refusal and captured traces remain sealed. A secondary
analysis validated the wall partitions and each individual and enclosing
CPU window separately on all 108 dense and 36 sparse marked rows, without
subtracting a CPU remainder. It kept the signed client elapsed time and
combined outside interval separate from the server phase timings.

| Dense role | Both permission checks, per-request median wall | Both checks, median event-loop thread CPU | Enclosing gap, median wall |
| --- | ---: | ---: | ---: |
| Viewer | 4.87 ms | 3.63 ms | 4.93 ms |
| Operator | 5.14 ms | 3.78 ms | 5.23 ms |
| Admin | 5.16 ms | 3.79 ms | 5.31 ms |

The fixture's feature-enabled check was about 0.009 ms wall at the median.
The longest new dense gap was 20.48 ms, not the earlier 71.50 ms. On a
135.22 ms Viewer body, the responder check took 12.38 ms wall and 2.42 ms
thread CPU, but Models also took 43.09 ms. A 149.53 ms Viewer body had a
normal 4.34 ms gap and a different 71.57 ms Drift worker-exit to coroutine
return interval. The longest dense Admin body, 433.36 ms, included a
219.64 ms Drift worker interval and long worker-return intervals. Eleven
dense originals met the long-body screen and no sparse originals met it.
These spans do not establish a single cause. In particular, wall time
minus thread CPU cannot distinguish database wait, a lock or descheduling.

Captured trace result SHA-256
`3db57de8755b64dd93ec439d44eebcf0f04e18ea9a0596870a25d9d2770dae75`.
Captured trace manifest SHA-256
`0b5861647766846c70d30d9987218e6bbb3566726c65443c942065499be6bd96`.
Independent inline result SHA-256
`c76cb439cfac39c65f8696c939bc04524efc5a302d9c13aae91c268566959f69`.
Independent inline evidence manifest SHA-256
`d8116b7d5c02037fc9f79fd81eebb02424c7b8a43c51b7823dde3506f429bf03`.

**A narrow local change moves only those fresh checks.** Topic
`codex/scorecard-display-flags-offloop` at `dee99f3` uses the existing
scorecard worker. It evaluates the same enabled flag, optional Admin
check and independent responder check after the same required detail.
The signed request, pinned tenant and separate fresh role lookups travel
with that worker. The check order, failures, dispatch count, API, Copilot
lookup and write authority are unchanged. This can free the event loop
for another request. It does not remove the scorecard's own role work.

Eight focused signed cases reproduced the old loop thread and verified
the existing worker on the candidate, including feature off, role demotion
and unreadable role records after the core read. The focused 101-case
suites passed in both security postures, with Ruff and a clean offline
wheel build and install. All 303 shipped files matched the exact archive,
with only `maverick_dashboard/app.py` changing at runtime from `c67caff`.

Candidate release manifest SHA-256
`7e03b9e459efd808dc40807989926a242313e0bd1bc3b722eadd2677dd40cece`.

**Keep this candidate on its local topic branch.** In a separate exact
wheel comparison, all 768 original responses verified across A1/B1/B2/A2
with unchanged signed bodies, roles, records and Audit. Each fresh arm
ran 64 signed Viewer scorecards and 64 matching challenged/quiet `/livez`
pairs. The challenge used two independently verified kept connections
on each of four workers, at fixed client offsets of 15, 25, 35 and 45 ms.
These are complete-body client times and do not identify when a live
permission call was active relative to a probe.

| Measured p95 | A1 held base | B1 off-loop | B2 off-loop | A2 held base |
| --- | ---: | ---: | ---: | ---: |
| Same-worker probe excess | 5.87 ms | 3.25 ms | 4.29 ms | 3.30 ms |
| Complete signed scorecard | 98.40 ms | 75.53 ms | 115.75 ms | 84.60 ms |

Both metrics improved in the first order and grew in the reverse order.
The reverse-order scorecard increased by 31.14 ms versus its 8.46 ms
regression limit, and probe excess increased by 0.99 ms where the screen
required at least 1 ms improvement. The B2 probe placement p95 error was
1.69 ms with one 43.35 ms maximum. The scorecard was still open on the
client for 255 of 256 challenged probe starts. Those checks are context,
not grounds to remove originals or infer exact causal overlap. The
local improvement screen failed. No default or preview configuration
changed and this does not qualify Round 4, browser paint or hosted timing.

Paired result SHA-256
`144b246929c4a31a28d42f8faef7bad82e845fca6efb6a011e3e50d09621a87b`.
Paired evidence manifest SHA-256
`7afe6a9246c26253599620b64ab60f25e8c0b436a7be1824a96f25568f6fc68e`.

**Signed Chromium and cold acceptance passed.** Actual Viewer, Operator
and Admin sessions opened the exact native scorecard by keyboard and the
right-side Copilot lookup, distinguished the same-description neighbor, and
retained the Admin-only platform switch control without using it. The nine
signed successful route witnesses and exact saved offer matched before and
after restart. All 32 enrollments, 1,240 retained history entries, the
linked waiting approval and two signed Audit segments remained unchanged.
No browser writes, off-origin requests or page errors occurred. The owned
processes and private sockets were removed. All four retained preview
readiness checks returned HTTP 200.

Browser and cold result SHA-256
`456f71d4821710a79a0cf8468a486fd4e5554c6409ef2ac9426f0db3c5d48200`.
Verified browser and cold evidence manifest SHA-256
`e49e89e7973287dd37a48ed9b512d5dd9819afcc2961f8fc06a30efc76f3d982`.

**Next · SS-12 · Measure the larger scorecard worker tails.** Keep the
permission move local and do not rerun its unchanged timing arms to
replace an unfavorable result. The largest marked Admin body had a
219.64 ms active Drift span and long coroutine returns, and other slow
role bodies pointed to different stages. Separate strict enrollment and
saved Drift reads, pool wait, evaluation, and loop return with same-clock
counters on a new bounded observation. Use the Operating Record's separate
storage and projection lanes if its slow worker recurs. Preserve current
roles, errors, newest history and unlinked controls. Keep the original
5.19 s hosted mixed HTTP and the user-visible browser paint check separate.

## Two hundred and twelfth local verification pass

**SS-12 · P1 · Separate Drift reads from evaluation in the exact signed
scorecard.** Keep the same linked record, fresh role checks and durable
state. Measure the full enrollment and saved Drift reads separately from
evaluation and chart projection. Keep the exit-to-coroutine interval
outside the worker time. This is local complete-body HTTP evidence, not
a browser paint or hosted load test.

The pinned `c67caff` wheel kept all 360 original signed bodies on kept
HTTP/1.1 connections. There were 72 separate dense unhooked originals,
108 quiet and 108 marked dense originals, and 36 quiet and 36 marked
sparse originals. Authorized bodies, linked and unlinked controls, JSON,
Copilot exact lookup and denials matched. The dense fixture retained 32
enrollments, 1,240 history entries and one linked pending approval. Both
fixtures kept their two signed Audit segments and had no saved Drift
document body before or after. These timings do not cover an approved
baseline or populated Drift history.

**The first fold refused all 144 marked joins because the probe used
different CPU and wall endpoints for fetch return.** Its CPU start was
sampled before the execute-end wall stamp. The refusal and original
capture are unchanged. A separate offline fold required the fetch wall
span to start exactly at execute end and finish at named select return.
It omitted both fetch-return CPU columns on every row and retained all
other CPU brackets and wall checks without widening a limit. An
independent read-only check verified those boundaries and the disjoint
wall partitions. All 108 dense and 36 sparse joins passed the second
fold. Dense observer calibration passed in all six role and pair-order
cells. Three of six sparse cells missed, so sparse times are descriptive.
The clock envelopes contained zero but missed the 2 ms width limit
(2.656 ms dense, 2.713 ms sparse). No separate ingress or delivery time
was assigned.

| Dense role | Drift worker median wall / thread CPU | Enrollment stage median wall | Strict enrollment decode median wall | Operating Record worker median wall |
| --- | ---: | ---: | ---: | ---: |
| Viewer | 5.82 / 4.35 ms | 4.18 ms | 1.89 ms | 19.07 ms |
| Operator | 6.26 / 4.46 ms | 4.53 ms | 1.99 ms | 19.11 ms |
| Admin | 5.78 / 4.27 ms | 4.30 ms | 2.07 ms | 18.86 ms |

The median saved Drift load was 0.66–0.74 ms across dense roles.
Evaluation was about 0.06 ms, and 30-day series projection about 0.09 ms.
The median time from transaction entry to cursor availability was about
0.08 ms for either named read. These nested measurements are not added
to their enclosing stages. A physical cursor execute includes its
client-observed wait, not just time running inside PostgreSQL.

**The prior 219.64 ms active Drift span did not recur.** The longest new
dense Drift worker took 11.58 ms inside a 66.07 ms Viewer response. Of that
span, 9.83 ms was enrollment work, including 6.71 ms in the named execute
and 2.25 ms in strict decode. The longest marked dense body was 84.39 ms.
Its Admin Operating Record worker took 31.25 ms, pre-work 21.59 ms and
Drift 11.11 ms. A sparse Operator body took 115.45 ms, including 60.07 ms
in the Operating Record and 6.44 ms in Drift. No dense marked body met
the long-body screen. Dense unhooked and quiet original maxima were
110.90 ms and 142.34 ms, respectively, without worker attribution. The
new timings do not establish what caused the earlier tail.

The working app, defaults and held candidates are unchanged. The owned
listener and database socket were removed and all four retained preview
readiness checks stayed HTTP 200.

Frozen diagnostic method SHA-256
`1436276e964f0c2af02da76bf7a440f39caa5ec2ac30a3ca6b7a19bf34819182`.
Original capture result SHA-256
`a73c6d12a54c2318d50bd3f8c55a128704956ce2fcbc17a626b5fc59ad93e08e`.
Original evidence manifest SHA-256
`8a64ae8b5e7cf5d06a08931c315888134a17ff4451f70ef9e1d95f4c209c40d2`.
Offline wall and CPU result SHA-256
`b05cf2d983ebc420b59661ed490bc8a4bceb3415d6033a75ef6f165f5e208a61`.
Offline evidence manifest SHA-256
`e320aa60d21059fcdbabda374fefa4aea99fd5f541d4577c2881d570daec64ac`.

**Next · SS-12 · Isolate the Operating Record work on slow scorecards.**
Use the separate storage and projection lanes, preserving current
roles, errors, newest history and exact unlinked controls. Do not trim
Drift chart data or change checkout from this evidence. If returning to
Drift, add a separate fixture with saved observations and an approved
baseline before proposing a two-document read. The hosted mixed HTTP
and user-visible browser paint gates remain separate and open.

## Two hundred and thirteenth local verification pass

**SS-12 · P1 · Separate Operating Record work and remove unrendered
approval lookups.** Signed Viewer, Operator and Admin should open the
exact scorecard without fetching approval detail it does not display.
Retain the strict saved-history checks, visible tasks and live runs,
and keep the JSON and Copilot paths unchanged. Require a repeatable
body-time gain before promoting the local candidate.

**Scope of the stock trace.** The exact held `c67caff` wheel retained all
360 originals and all 144 marked joins across the same dense and sparse
fixtures as the Drift diagnostic. Each dense trace had exactly one
pending-history approval lookup. Sparse had none. Both fixtures had no
saved episodes or live runs, so their World timings cover the empty read
case only. All signed controls and durable state checks passed. One
dense and three sparse role and pair-order cells missed the observer
guard. Treat the within-worker intervals as descriptive. The causal
envelope widths of 2.834 and 2.705 ms missed the 2 ms screen. Report no
separate ingress or delivery estimate.

| Dense role | Operating Record median wall | Roster median wall | History median wall | Approval lookup median wall, inside history |
| --- | ---: | ---: | ---: | ---: |
| Viewer | 19.67 ms | 7.09 ms | 6.36 ms | 1.50 ms |
| Operator | 19.44 ms | 7.20 ms | 6.41 ms | 1.45 ms |
| Admin | 19.78 ms | 7.09 ms | 6.09 ms | 1.50 ms |

The median stock interval after live validation was 0.09–0.10 ms on
dense roles, including label formatting and return bookkeeping. No
line-level formatting duration is inferred from it. Six marked dense
bodies met the long-body screen and no sparse body did. The 225.94 ms
Viewer body included a 188.96 ms Operating Record worker. Its roster
call took 175.91 ms wall and 174.15 ms same-thread CPU. Drift was 5.71 ms
on that body and the approval read was inside 6.47 ms of total history
work. Other dense nominees had different largest calls, including
history and recent episodes. This does not identify which part of roster
loading used the CPU or establish a single cause for the observed tails.

Stock diagnosis result SHA-256
`cdd9098e6f82d19023cad7039d2818ac96f16d5fcd32e191ec478ed44b5f1502`.
Stock diagnosis evidence manifest SHA-256
`fc6bf917141ba28c0fdc89e6d1016e2090180a15d2245fe891c6dab8f7dc7fbd`.

**Local candidate at `c97cf00`.** The native scorecard template uses
spend, recent tasks and live runs, but no retained execution approval
labels. The candidate skips just the scalar approval enrichment and
label assembly on HTML. It still loads both strict enrollment snapshots,
validates stored entries and timestamps, and preserves the same errors.
In the signed regression fixture, the stock HTML performed 20 lookups
and the candidate performed none. The JSON API still returns the newest
20, checks live approval decisions, reports missing and failed lookups as
unknown, and reflects a real signed denial on the next read. Exact
Copilot navigation still does not hydrate history. Four unreadable
history variants return the same private 503 on both paths and recover
after repair. The focused runs had 75 passes and 33 skips in each security
posture. Seven socket-free measurement tests and changed-file Ruff
passed. A clean offline wheel install matched all 303 runtime files and
the three intended changes from `c67caff`.

Candidate release manifest SHA-256
`f5ed5a1ad7df3e7fe262a08030c6cf52c1afbf41337bc17a70633555379a6b32`.

**The candidate did not qualify for promotion.** Eight clean starts
retained all 576 signed originals across A1/B1/B2/A2 in both densities.
Exact body, role, JSON, Copilot, linked record and durable checks held.
With one real linked approval, the dense candidate medians were
15.30–18.24 ms faster in the first order. In reverse order Operator gained
only 0.36 ms, below the unchanged 2 ms minimum. The sparse Viewer median
increased 2.94 ms and its p95 increased 9.27 ms in the first order. The
sparse Admin p95 increased 11.51 ms in reverse order. Those exceed the
respective regression guards. The sparse fixture has no pending lookup,
so do not ascribe its variation to removal of those reads. No repeatable
performance claim, hosted qualification, or app promotion follows.

Quiet paired result SHA-256
`739d0c822bf47c05c405c3c1adeca43f0bc69cbbdb781fd5335a7d1efdcc17cc`.
Quiet paired evidence manifest SHA-256
`e34c5aedee48038b35b85de48dc08850e1d396b0817869f28e4cb8cdd9788af8`.

**Signed Chromium and restart passed.** Viewer, Operator and Admin
reached the exact record by manual keyboard navigation and Copilot.
The same-description unlinked neighbor stayed distinct. The Admin-only
switch remained unchanged and was not used. All nine signed route
witnesses matched across cold startup with 32 enrollments, 1,240
retained execution entries, the waiting approval and two signed Audit
segments intact. All owned app and PostgreSQL resources were removed.
The four retained previews returned HTTP 200. The candidate is kept on
`codex/scorecard-native-history-read` only. No defaults changed.

Browser and restart result SHA-256
`8a42b632eb0c9dec11891a2b58d461e3fdf24e6b556f244d012db3c6cfe3e8c2`.
Browser and restart evidence manifest SHA-256
`6a03a39c552a26576ea822bcdab4a1e51183abba01fcac7acccbed60d45c1249`.

**Next · SS-12 · Locate CPU inside the strict roster.** Separate the
combined PostgreSQL document read, strict Trust and enrollment decode,
and roster projection with matched worker clocks. Check whether the
high-CPU roster case recurs and whether ordinary work scales with
unrelated enrollments or histories. Correlate garbage collection only
if observed, and preserve strict failure on unreadable neighbor data.
Use a populated task/live fixture only for any proposal targeting the
World reads. Do not rerun the unchanged hidden-lookup candidate to
replace its failed screen. The hosted mixed HTTP and browser paint
gates remain open.

## Two hundred and fourteenth local verification pass

**SS-12 · P1 · Split strict roster work and test what scales.** Keep
full enrollment and Trust validation, roles, the exact record and
Copilot lookup. Distinguish the cost of loading ordinary roster data
from the cause of an occasional slow request. No product edit or default
change was made in this pass.

**Socket-free scale study.** Run the exact `c67caff` roster with a fixed
target and same-description neighbor. Vary total enrollments from 3 to
32 to 128 and terminal histories for each unrelated ballast agent from
0 to 40. Supply the same synthetic saved Trust and enrollment pair from
memory. Keep Trust bytes fixed at the same enrollment count. Run the
actual strict decoders, Trust merge and row projection on pinned CPU 3.
There were 36 measured samples per populated cell and stage. All 216
public calls returned the same target and neighbor and read the named
pair once. The five untimed controls retained strict refusal for
corrupt neighbor data and the expected pending count. No service,
database, network or browser time is represented here.

| Total enrollments × unrelated history depth | Median entire roster thread CPU | Strict enrollment decode CPU | Trust merge CPU | Predecoded row projection CPU |
| --- | ---: | ---: | ---: | ---: |
| 3 × 0 | 0.20 ms | 0.05 ms | 0.04 ms | 0.02 ms |
| 3 × 40 | 0.31 ms | 0.10 ms | 0.04 ms | 0.03 ms |
| 32 × 0 | 0.72 ms | 0.12 ms | 0.34 ms | 0.15 ms |
| 32 × 40 | 2.56 ms | 1.65 ms | 0.34 ms | 0.35 ms |
| 128 × 0 | 2.54 ms | 0.36 ms | 1.46 ms | 0.64 ms |
| 128 × 40 | 11.92 ms | 7.28 ms | 1.52 ms | 1.47 ms |

Independent stage medians are not additive. The 32 × 40 synthetic
body used compact JSON and was smaller than the signed dense fixture.
Strict enrollment decoding accounted for the largest observed CPU
increase with history. Trust merge scaled with agent count, not history
depth at the same count. This does not establish a browser or HTTP
speedup, or explain the earlier 174.15 ms CPU outlier.

Scale study result SHA-256
`ce8cc4ad92fadea7dc0200773e35f9c94be57cbc3498fee2adb0ad8cf12b4aaa`.
Scale study evidence manifest SHA-256
`62f9f109cc379a0668b2c9fc4bb06c197aa49cb30894ae6f3c2052d13757dee3`.

**Exact signed scorecard trace.** The frozen `c67caff` build kept all
360 original HTTP bodies, roles, exact linked and unlinked controls,
JSON, Copilot and durable proofs. All 108 dense and 36 sparse marked
rows joined the seven new roster phases. One dense and two sparse
role and pair-order cells missed the observer guard. Treat the worker
spans as descriptive. The same-boot clock envelopes were 2.786 and
2.697 ms, above the 2 ms width limit. No separate ingress or delivery
time was assigned. Six socket-free observer and fold tests and Ruff
passed. All private processes and sockets closed and all four retained
preview readiness checks returned 200.

| Dense role | Full roster median wall / thread CPU | Combined read median wall | Strict enrollment decode median CPU | Row projection median CPU |
| --- | ---: | ---: | ---: | ---: |
| Viewer | 7.35 / 5.66 ms | 2.42 ms | 2.40 ms | 0.57 ms |
| Operator | 7.46 / 5.56 ms | 2.16 ms | 2.48 ms | 0.57 ms |
| Admin | 6.96 / 5.49 ms | 2.11 ms | 2.39 ms | 0.54 ms |

The earlier 175.91 ms roster interval was not reproduced. The new
largest roster took 73.70 ms wall and 68.90 ms thread CPU in a
198.08 ms Viewer body. An offline split of the original wall clocks
put 62.97 ms between roster entry and the first PostgreSQL roster
helper, versus a dense median of 0.26 ms. The combined document read
itself took 4.00 ms, strict enrollment decode 4.34 ms and row
projection 0.88 ms. The observed same-thread cyclic collection for that
roster took 0.84 ms wall, less than its traced roster time. The same
body also spent 36.06 ms before the service's core detail call and
33.18 ms in execution history, so the new gap is not its only lead.
The separate largest Operator roster took 21.24 ms, with 8.38 ms in
strict enrollment decode. Four dense bodies met the long-body screen
and no sparse body did. Do not treat the old peak or the new pre-read
wall interval as a direct measurement of any single settings call,
database operation, CPU remainder or scheduling cause.

Signed roster trace result SHA-256
`e188558bc4c42ccf73e353607810631995d783d0f9574699289eb280b9218937`.
Signed roster trace evidence manifest SHA-256
`52997d2c417d2e87bf67595cdaa6077edd37ae131d6c6a841f6326434bba5d26`.
Offline roster wall subpartition result SHA-256
`209b927741f815f500aeaf4365d64aaa6c0b72114beac0e82aab5ca791d48fb7`.
Offline wall subpartition evidence manifest SHA-256
`56922f39349692bae6cee0e9948e53b8441a55a5029a1733e93562443fbca500`.

**Next · SS-12 · Separate prep time from ordinary enrollment parsing.**
For slow scorecards target the actual band before the first database
helper, including the fresh external-agent settings read and backend
selection. Do not assume they are the cause without direct clocks.
For predictable CPU under larger retained histories, test avoiding
repeated parsing only when independently fresh documents are proven
identical within the same request. Preserve private boundaries, strict
validation, next-request freshness and the existing retry or denial on
changed and unreadable documents. Do not promote held candidates or
change storage format or GC from this diagnostic. The hosted mixed HTTP
and browser paint gates remain open.

## Two hundred and fifteenth local verification pass

**SS-12 · P1 · Skip one strict parse when two fresh enrollment reads
agree.** Exact native and JSON scorecards should retain the current
roster and history rules, including two independent storage reads.
Reduce repeated parsing only when the paths match and the freshly read
text is exactly equal. Do not change permissions, write paths or the
Copilot lookup. Keep the existing release and preview until the complete
HTTP performance screen passes.

**Candidate at `c596362` on `codex/scorecard-fresh-decode`.** The
baseline is the current workflow revision `5b023a7`, not held `c67caff`.
The one-call memo remembers the raw PostgreSQL roster text and only the
target's decoded entry. The history read still opens its own current
record and consumes that memo on the second read. Changed, missing or
unreadable text never falls back to the first read. The new parser path
still validates the entire changed document, including malformed
neighbor entries. Stock first-record absence returns 404, second-record
absence returns empty history, and read failures preserve the private
503. Ordinary SQLite, authority, next-request reads, auxiliary panels
and approvals are unchanged. An independent source review found no
material safety or semantic blocker.

The 11 signed regressions detected the stock duplicate parse and passed
on the final candidate, including equal text in separate string objects,
different serialization of the same values, current changed history,
missing text, private errors and retry, and unchanged SQLite. Changed-file
Ruff and focused default and secure runs passed with 103 tests and 36
skips each. Both clean offline wheels matched the Git archives and 302
installed runtime files. Only `maverick/external_agents.py` differs.

Baseline release manifest SHA-256
`d8189733d5162c8caedb6f7d101809e3dfb8fade71fc23d581d9eba7ed831d52`.
Candidate release manifest SHA-256
`b10906c7120eedb62e2785d9a9c95002d061dae8644e85c59d5314f49ad5e79b`.

**The isolated CPU saving is repeatable.** The socket-free exact core
A1/B1/B2/A2 comparison verified 576 original results and two
independent fixture storage returns per call. Equal candidate text took
one strict parse instead of two. At 32 agents and 40 retained terminal
entries per unrelated ballast agent, median thread CPU fell from 3.86 to
2.48 ms and from 3.86 to 2.34 ms. At 128 agents it fell from 15.98 to
9.49 ms and from 15.51 to 9.45 ms. The low-history cells saved 0.16–0.33
ms. These are core call timings with stub storage, not HTTP or database
times. Both larger-history cells cleared the predeclared 1 ms screen in
both orders.

Isolated CPU result SHA-256
`15d702cd09d85e0590500e707a3c56c9724027ef7eff65c2a663a138ebbc5973`.
Isolated CPU evidence manifest SHA-256
`c0ff4fc8a3d8f843d0684c4d8d1e38ce13bbe1f62d799b15f1a6a601d4615cc8`.

**Signed Chromium and cold restart passed.** Viewer, Operator and
Admin reached the exact record manually and with Copilot. The unlinked
same-description neighbor and Admin-only control stayed distinct.
Nine signed HTML, JSON and Copilot witnesses matched the baseline,
candidate and cold restart. The 32 enrollments, 1,240 retained execution
entries, waiting approval and two signed Audit segments remained intact.

Browser and restart result SHA-256
`ff719c0fcf29495a3d8c00165d08c9a7deea3eb76972e87955f22423d112f389`.
Browser and restart evidence manifest SHA-256
`781426620ed38c10dbfd436eeaac0fef1fd2171eacd72e968a5254d3b77243df`.

**Do not promote the candidate.** The unhooked exact PostgreSQL wheel
comparison retained all 576 signed page bodies across eight clean native
starts, 24 originals per role and arm, with exact body, JSON, Copilot,
role, linked record and durable parity. The 32-agent fixture had 1,240
retained entries and the 128-agent fixture had 5,080. There was one
resident waiting approval in each. No external provider or business
write was timed. At 128 agents all role medians improved in both orders,
but Viewer p95 rose from 184.07 to 204.12 ms in the first order, more
than its 18.41 ms allowance. At 32 agents every role median and p95
regressed outside its guard in both orders. For example, Operator median
went from 60.36 to 90.52 ms in the first order and from 62.49 to 73.57
ms in reverse order. Across those 32-agent cells the median increase
was 8.25–30.16 ms. The comparison did not identify the reason for the gap
between the isolated CPU and the full native behavior. Keep both
observations and the unsuccessful result. No existing preview or
default was changed. All owned processes and sockets closed and all
four retained preview readiness checks returned 200.

Quiet signed HTTP result SHA-256
`16a0691efca5fcdc7fad725724907acb7cef62fd17b21158854df9d089f13d66`.
Quiet signed HTTP evidence manifest SHA-256
`7ae547818c8d78b35aef9269718d1459cdf67f73d9d6f950562b400a513e79fe`.

**Next · SS-12 · Trace the pre-read settings and backend boundary.**
Keep this optimization held and do not repeat the unchanged full HTTP
comparison to replace its failed result. Measure the actual fresh
external-agent settings read and backend selection inside the large
pre-read window found in pass 214. If a future candidate targets heavy
histories, account for its within-app time and keep the ordinary-size
guard. Do not call the isolated CPU improvement a fix for the historical
hosted HTTP p95 or browser paint. Those checks remain open.

## Two hundred and sixteenth local verification pass

**SS-12 · P1 · Separate settings and backend selection from the roster
read.** Use the same held `c67caff` product to investigate the prior
62.97 ms pre-read interval without changing its signed fixture or
permissions. Also verify settings behavior on the independent current
`5b023a7` runtime. Do not replace the historical observation or qualify
a release from these diagnostics.

**The long prep interval did not recur.** The exact signed PostgreSQL
diagnostic retained all 360 originals, including the 72 dense unhooked
bodies and both marked/quiet sets. All 108 dense and 36 sparse marked
joins passed, without a sample spill. All role, exact record, JSON,
Copilot, linked offer and durable Audit controls held. One dense and
two sparse role and pair-order cells missed observer calibration, so
treat timing attribution as descriptive. Same-boot offset widths of
2.420 and 2.274 ms exceeded the 2 ms limit. No separate ingress or
delivery interval was derived. Seven socket-free probe and analyzer
tests and changed measurement-file Ruff passed.

| Dense signed role | Median roster entry to PostgreSQL helper | Median external-agent settings call | Median config witness inside settings | Median backend check |
| --- | ---: | ---: | ---: | ---: |
| Viewer | 0.289 ms | 0.247 ms | 0.197 ms | 0.008 ms |
| Operator | 0.290 ms | 0.256 ms | 0.198 ms | 0.008 ms |
| Admin | 0.325 ms | 0.277 ms | 0.222 ms | 0.009 ms |

All 144 measured settings calls used the existing retained-read witness
and copied the result without a full configuration read in that call.
The longest entire dense pre-read interval was 1.26 ms on a 51.60 ms
Operator body, including 1.16 ms in the witness. It was not on a
long-body nominee. The longest marked dense body was 114.59 ms, with
73.58 ms in the Operating Record worker, 0.92 ms before the PG roster
helper and 5.80 ms in the earlier page-permission check. The other two
dense nominees had longer work in different phases, between worker
calls and in Drift. No sparse response met the long-body screen. Do not
ascribe the older 62.97 ms interval to settings, lock wait or PostgreSQL
based on these different originals.

Signed phase result SHA-256
`bcde61cab4a60963c89d11996cc42017b4c61b14295c7d45fb1016acd3267996`.
Signed phase evidence manifest SHA-256
`dd66ae9158f2eadc75b8647175cd5fc4454538683aad4744aa74c2b83ee860a6`.

**Independent configuration controls.** On exact `c67caff` and
`5b023a7`, keep the real config reader, owned temporary TOML, the
retained-read witness and the production backend check, with sockets
disabled. All 576 measured warm pairs and the untimed failure/recovery
checks passed. Explicit PostgreSQL in the environment bypassed config
loading for the backend test, but not the external-agent settings
read. Its two-call median wall was about 0.10 ms in both builds. With
the environment unset or containing `sqlite` while the saved backend
was PostgreSQL, the existing fallback ran and took about 0.19–0.20 ms
for the pair. Malformed settings still tightened the relevant flag,
and unreadable sources or keys could not pass the strict Trust check.
The repaired source was accepted on a fresh request. This is not HTTP,
browser, real Key Vault, or database timing.

Independent controls result SHA-256
`baf557f1605fd2b02b416a8d9893d817d2cc7ec2acf1db70fc33db9a1aa73dc1`.
Independent controls evidence manifest SHA-256
`c410d402116f9aa76d11a7cdbb87205df8db0ccd73f49d35341ba6d14ded4f13`.

**Keep the config and backend path unchanged.** Removing the current
settings witness would weaken the freshness evidence, and the measured
ordinary work is too small to explain the historical spike. No app,
defaults or preview behavior changed. The private fixture listener and
database socket were removed. All four retained previews returned HTTP
200 after the run.

**Next · SS-12 · Return to an exact current-release workload.** Before
more held-wheel serial microdiagnostics, check the current build on a
bounded local signed multi-page/arrival cohort, with complete bodies,
failures, and role/record parity. Compare the main manual and applicable
Copilot paths and prioritize a lead that recurs under representative
load. Keep any capped local result separate from the authorized hosted
runner with separate app and database quotas. Do not close the historic
mixed HTTP p95, browser paint or Round 4 verification from this pass.

## Two hundred and seventeenth local verification pass

**SS-12 · P1 · Verify the current runtime at 100 and 500 signed arrivals.**
Measure complete Home, Outside agents and Approvals bodies, keep each
original and verify roles, exact record links and retained state. Keep
the 100-arrival reference distinct from the descriptive 500-arrival
pressure and from the hosted steady and mixed-user gates.

The installed `5b023a7` wheel and archive matched all 302 current
product files. Workflow revision `cc6b586` differs only in the backlog.
Both tooling files matched Git. No held optimization was installed.
The local stock shared listener used four native workers and four
display slots per worker. App CPUs 0–1, PostgreSQL 16.16 on CPU 2,
and the driver on CPU 3 shared one four-CPU/16 GiB quota. This is not
the separate app/database budget required for hosted qualification.

Each arm seeded 503 signed identities, 100 agents and 26 bound waiting
approvals. The two short arms used the first 100 Operators with that
same corpus, not the older 25-agent 100-arrival fixture. Route splits
were 34/33/33 and 167/167/166. All timed traffic was GET-only on the
stock listener, with one common release and no original retries or
replacement. Counts and nearest-rank p95 use the full denominator
inside the fixed 20-second window. The first harness start refused
before launching anything because the immutable tools directory shared
the fixture-home prefix. Its refusal is sealed. Only that custody
classification changed, and a socket-free check still rejected
temporary fixture directories or an outstanding database handoff.

| Local arm | Verified full signed bodies | Strictly under 2 s | Overall full-body p95 | Home p95 | Outside agents p95 | Approvals p95 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 100 A | 100/100 | 77 | 2.404 s | 2.438 s | 2.392 s | 2.412 s |
| 100 B | 100/100 | 99 | 1.935 s | 1.949 s | 1.935 s | 1.950 s |
| 500 A | 500/500 | 103 | 7.338 s | 7.344 s | 7.388 s | 7.286 s |
| 500 B | 500/500 | 107 | 6.835 s | 6.907 s | 6.709 s | 6.794 s |

**The current runtime did not meet the local 100-arrival reference
in both arms.** One arm missed the required 95 under two seconds.
All 1,200 original bodies verified and none were missing or censored.
At 500 arrivals there was no one repeatably slowest page. On the actual
500 original at the full-body p95 rank, the client offered the request
117.77 and 91.35 ms from release, respectively. Offer is entry to the
transport call, not wire arrival or ASGI entry. The first 100 assigned
ordinals within the 500 arms had full-body p95 of 2.057 and 1.904 s,
but still faced all 500 requests and are not separate short-arm
replications. This describes how delay grew during the larger wave,
not whether acceptance, scheduling, database or page work caused it.

**Authority and cold checks.** Before all four waves signed native
and Copilot controls matched the two exact agent records and one
bound approval, with the expected Viewer/Auditor refusals. The
restricted post-wave store checks protected all 100 enrollment ledgers
and the managed Trust document, 503 session identities and epochs,
26 pending approvals, 391 signed Audit rows and two segments. No
votes, episodes, goals or outbox rows were added. Both 500 arms
also passed cold worker, exact role/Copilot and durable readback.
Both 100-arm cold applications exited before readiness. Their
timings and immediate post-wave durable checks remain valid evidence,
but the complete comparison is not qualified. The workspace hit its
disk limit during the early fixture work. Two older verified scratch
archives were temporarily moved and restored byte-for-byte. The
restart failure has no captured cause and is not attributed to disk
from proximity. No failed cold arm or timed original was replaced.

The separate signed Viewer, Operator and Admin Chromium walkthrough
passed before and after a cold restart on a smaller 32-enrollment
fixture, including manual and Copilot exact navigation, denied access
and nine unchanged signed response witnesses. This was functional
browser verification, not paint timing or a substitute for the two
failed 100-arm cold checks. The five independent offline fold tests
passed. All owned app workers, socket and fixture inputs closed and
all four retained previews returned 200. No product or default changed.

Browser and restart evidence manifest SHA-256
`3a4bcab5343d02db09f2acdc55128a9affc512e2487c8d5e9f5a404e2e0c4b8b`.
Original launch refusal evidence manifest SHA-256
`a176555567b4fd8305988fa4b0a2556a90373e64d84a7457e3399b7017c53564`.
Current arrival evidence manifest SHA-256
`5b833779ec41672b97e20522a98edf0897b3cd2cc9086a393585a9f327f59f1b`.
Independent original-accounting result SHA-256
`5690c9f54ecd8d3934a7d97d408b47e6ab318f87e88a7877712393c9b9dd3140`.

**Next · SS-12 · Locate the pressure transition and the cold startup
failure.** Before adding another product optimization, retain verified
disk headroom and capture a bounded, redacted exit classification on a
fresh same-corpus cold-only stock check. Then measure a predeclared
intermediate arrival count with matching route and role mixes. Keep
the 100 and 500 originals as observed and look for the earliest
repeatable boundary worth timing under pressure. Do not infer a
hosted improvement or close the historic mixed HTTP or browser paint
checks from these loopback results.

## Two hundred and eighteenth local verification pass

**SS-12 · P1 · Verify full-corpus cold startup and locate intermediate
arrival pressure.** Keep the same stock runtime, permissions and durable
fixture as pass 217. Do not replace either of its failed cold proofs or
its original 100- and 500-arrival timings.

The installed `5b023a7` wheel verified against all 302 current product
files. Workflow revision `68e8b4f` differs only in the backlog. The
shared native listener, four workers and display slots, CPU placement,
restricted PostgreSQL 16.16, encrypted store and signed fixture remained
the same. All starts retained 503 signed identities, 100 agents and 26
pending approvals. This local run uses a shared quota and does not
qualify hosted workload performance.

**Cold startup passed in two full-corpus no-load checks.** Each seed
started the stock app once and restarted it on the same saved records
and original signed sessions. All four app starts pinned four verified
workers. The two cold starts reached full readiness in 6.98 and
7.98 seconds. Both passed exact native and Copilot comparisons and
unchanged enrollment, managed Trust, session identities and epochs,
approval and signed Audit checks. The smallest observed free space
at a worker startup fence was 37 MiB. Bounded stderr classification
observed normal worker and lifespan evidence and no allowlisted
failure event or supervisor exit. It did not retain raw logs. The
earlier exits did not recur in these checks. No cause was identified,
and this is not a replacement for the earlier failed 100-arm restarts.

The capacity guard required at least 85 MiB before each owned cluster.
One old generated test leaf was archived reversibly to provide about
104 MiB. No earlier product, release archive, or evidence file was
removed. The archived leaf was restored to its exact original path,
with contents, symlink targets and saved inode metadata verified.

Cold-only evidence manifest SHA-256
`079902972ea9412b2e41c5ed05a64d207a8edceaf8017c74fd5eac68f1a424dc`.
Capacity reservation and restore evidence manifest SHA-256
`f17ab6bd3ed81ceef1345c4aef887d6af08bbea78a82762a42f5296c0c15a65a`.

**250-arrival timings sit between the historical local endpoints.**
Two fresh stock arms launched 250 original GETs each, split 84 Home,
83 Outside agents and 83 Approvals. All 500 signed bodies verified, with
none missing or censored within the fixed 20-second window. Both arms
passed exact manual and Copilot native link, denial and approval
controls before and after cold restart. All restricted durable state
and signed Audit matched. No protected action was replayed. The
under-two-second counts for 250 are descriptive, not a speed gate.

| 250 arm | Verified signed bodies | Strictly under 2 s | Body p50 | Body p95 | Home p95 | Outside agents p95 | Approvals p95 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| A | 250/250 | 133 | 1.924 s | 3.669 s | 3.712 s | 3.621 s | 3.599 s |
| B | 250/250 | 108 | 2.238 s | 4.076 s | 4.076 s | 4.030 s | 4.009 s |

The actual original at each overall p95 entered the client transport
call after 42.16 and 43.56 ms, respectively. The remaining elapsed
time includes listener, app, network and client work. It is not
isolated server execution. Combined app worker CPU at the boundaries
was 6.71 and 7.38 seconds, with no shared cgroup throttle in either
arm. That is an arm-wide observation, not per-request CPU.

The prior 100-arrival p95 range was 1.935–2.404 s and the 500 range
was 6.835–7.338 s. The new overall and per-route 250 p95 values fell
between their respective observed endpoints. This does not establish
a sharp threshold or a causal pressure curve. The 100-arm cold proof
failed, the prior run had insufficient disk headroom during the
early fixture work, and the runs were not one matched interleaved
experiment. The observed pressure is not confined to one page template.
All owned resources closed, all four retained previews returned 200,
and no app or default changed. Nine socket-free classifier and
comparison tests passed.

250-arrival evidence manifest SHA-256
`b78b940f1aafba4fad2e7f943c6d8209a0c8a7afaf99fa6e9179f7e2f602f035`.
Independent pressure result SHA-256
`ae421a0000f26304eb44605747db8515696e349bb8cc9f6eb20aa9d4d9152f4d`.

**Next · SS-12 · Identify shared work under repeatable pressure.** Use
the exact current runtime and adequate headroom with a calibrated
quiet control. Separate accepted connection and app handoffs from
worker CPU and dependency wait for the mixed routes, then prioritize
a change large enough to affect the original full-body ranks. Retain
bounded startup evidence for future pressure runs. The 100-arrival
reference, historic mixed HTTP p95, browser paint, and hosted steady
speed gates remain open. Do not add a release gate for 250 arrivals.

## Two hundred and nineteenth local verification pass

**SS-12 · P1 · Measure shared page work under 250-arrival pressure.**
Keep the exact current stock product, signed three-route workload and
durable controls. Compare quiet and observed arms in both orders before
using any phase as a baseline attribution. Keep the 250-arrival counts
descriptive and the Round 4 and hosted gates unchanged.

The installed `5b023a7` wheel matched all 302 product files at
`38276ee`. All four cohorts used the same 250 signed Operator originals
per arm, 84 Home, 83 Outside agents and 83 Approvals, with the same
503-session, 100-enrollment, 26-approval fixture shape. Each original
carried the same ordinal marker in quiet and observed arms, with no
observer installed on Q1 or Q2. Only M1 and M2 loaded the scoped
observer. No raw request content, credentials, body bytes, or PID was
retained. Exactly 1,000 signed originals completed and verified, with no
missing original or retry. Native role/Copilot, signed Audit and durable
records matched before and after four cold restarts. The reversible
capacity reservation restored the old generated test leaf to its
original path with exact content, links and metadata verified. All
owned resources closed and all four preview readiness checks returned
200. No product, listener default or preview behavior changed.

| Arm | Overall signed body p95 | Home p95 | Outside agents p95 | Approvals p95 | Offer p95 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Q1 marked quiet | 3.387 s | 3.317 s | 3.329 s | 3.418 s | 58.29 ms |
| M1 minimal observation | 3.825 s | 3.825 s | 3.824 s | 3.817 s | 40.14 ms |
| M2 minimal observation | 3.804 s | 3.659 s | 3.700 s | 3.871 s | 62.57 ms |
| Q2 marked quiet | 3.411 s | 3.420 s | 3.374 s | 3.401 s | 49.17 ms |

**The observer did not qualify.** Q1 Home was 5.52 ms below the
lower untouched-stock band. Q1-to-M1 Home p95 differed by 507.30 ms,
over its predeclared 500 ms limit. All other calibration cells
passed, including the reverse pair. These narrow misses remain
misses. Do not identify the difference as measured observer overhead
or treat the marked phases as causal quiet-baseline attribution.
All 500 marked rows joined locally. The same-boot causal clock
envelopes were 31.92–63.69 ms wide, beyond the separate 2 ms rule.
Do not assign ingress, delivery, a TCP accept delay or a listener
cause from the mixed clocks.

**Descriptive lead in both observed waves.** For the 13 longest
original bodies in each arm, the median display-slot wait was 3.818 s
and 3.755 s. The median same-original wait fraction was 95.53% and
94.96%. Median tail slot holds were 78.01 and 84.78 ms. The median
actual synchronous handler used 15.08 and 15.55 ms of thread CPU on
those same tail sets. No other recorded individual stage had a similar
median wall interval. The busiest marked worker handled 110 and 101
of the 250 originals. That is not proof of spare peer capacity on
the same two app CPU cores. The observed wait is where slow requests
sat, not a proof that the slot limit itself caused the bottleneck.
Within admitted work the handler is the largest measured synchronous
CPU span. Do not identify wall minus thread CPU as database or scheduler
wait. Fourteen socket-free observer, runner and fold checks passed.

Current phase comparison evidence manifest SHA-256
`d7d45c863096db5f4a14efc277fbbf7b2f39f2d8ea3021dd2c7f611340bfdd44`.
Independent calibration result SHA-256
`35cb12f0fdff78f7435273b7da6cf1c838ebe068491bd724d25a0baaad8fd17f`.
Capacity reservation and restore evidence manifest SHA-256
`651101d1e50270024e6d03df7279e1b9ebc365c563db2ac6f6d058efc2029ffd`.

**Next · SS-12 · Shorten admitted page work.** Preserve four display
slots and do not rerun the unchanged observer, prior shared-slot
or listener variants to replace an unfavorable result. Use the
descriptive handler lead to separate current page-specific projection
from shared shell context and template work in a bounded check. Target
a repeatable saving without reusing any expired or changed authority.
Carry that candidate through signed functional, cold and same-runtime
full-body checks. Keep the open 100-arrival, browser paint and hosted
mixed/steady gates separate.

## Two hundred and twentieth local verification pass

**SS-12 · P1 · Shorten signed page preparation and avoid unused
management downloads.** Use the same current signed routes and
permissions. Separate route preparation from shared shell and page
rendering without using the earlier pressure observer as a baseline.

The installed `5b023a7` product matched all 302 packaged files at
`009b487`. Each fresh stock arm sent the same 72 originals one at a
time on one warmed native HTTP/1.1 socket. Each arm used 24 distinct
signed requests per route, the same 503-person, 100-agent, 26-approval
fixture, and explicit identity encoding. All 288 full bodies verified.
The native roles, exact Copilot paths, signed Audit and durable state
matched after each cold restart. Both marked sets joined all 72
originals. Quiet and cold processes did not load the observer.

| Stock serial arm | Full-body p50 | Full-body p95 | Home p95 | Outside agents p95 | Approvals p95 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Q1 quiet | 19.68 ms | 26.85 ms | 28.45 ms | 25.48 ms | 21.97 ms |
| M1 observed | 20.47 ms | 25.43 ms | 27.94 ms | 25.43 ms | 24.97 ms |
| M2 observed | 20.72 ms | 26.90 ms | 29.67 ms | 23.34 ms | 26.07 ms |
| Q2 quiet | 21.99 ms | 71.88 ms | 33.98 ms | 29.81 ms | 98.03 ms |

The slowest valid original was 168.58 ms. The observer **did not
qualify** for stock timing attribution. All p50 cells and all forward
p95 cells passed. Reverse Approvals and pooled p95 moved by 71.96 ms
and 44.97 ms respectively, beyond the fixed 15 ms cap. A timed arm
cannot be replaced. These serial pages exclude agent calls, delivery
to a browser, compression and concurrent load.

| Median thread CPU in observed arms | Home M1/M2 | Outside agents M1/M2 | Approvals M1/M2 |
| --- | ---: | ---: | ---: |
| Before template response | 10.35/10.57 ms | 6.02/6.26 ms | 9.56/10.12 ms |
| Jinja render, including inherited markup | 1.05/1.03 ms | 5.52/5.33 ms | 3.01/2.86 ms |

The observed theme, nonce and navigation processors together used
0.51–0.56 ms median thread CPU per route and arm. Preparation is a
larger lead for Home and Approvals. Outside agents spends similar
time in preparation and rendering. These are directly measured
within-arm CPU spans. They do not explain the unobserved quiet tail
or isolate database, scheduler or wait time. Four probe checks,
three fixed-socket driver checks and five independent fold checks
passed without launching services. The serial fold SHA-256 is
`50712cce8bf14124df11ceb084cc34dbbface22c5ce55df129fa36db05b8c68a`.

**Outside agents startup candidate.** The two old asset cuts from
`69ce9c5` and `997a514` were not on the current product lineage.
Candidate `219e848` reapplies only their compatible changes to the
current roster. The same roster-management permission controls the
key helper and enrollment controller. A small nonce-bearing delegate
keeps automatic filtering available to every signed reader, and the
native GET form still works without JavaScript. The exact connection
guide no longer assumes that the manager-only key helper is present.
There is no styling or permission change.

The new regression group reproduced 10 expected failures on stock.
After the fix the focused group passed 87 tests with eight skips in
each SQLite posture, including five Node cases per posture. The
tests cover authorized and denied controls, empty admin rosters,
filtering after a table replacement, and a missing key binder.
Ruff, Node syntax and Git whitespace checks passed. The offline
wheel matched the archive for all 302 product files. Only the three
pinned roster runtime files changed.

| Fresh signed Chromium roster | Stock key / enrollment downloads | Candidate | Cold candidate |
| --- | ---: | ---: | ---: |
| Viewer | 1 / 1 | 0 / 0 | 0 / 0 |
| Operator | 1 / 1 | 0 / 0 | 0 / 0 |
| Administrator | 1 / 1 | 1 / 1 | 1 / 1 |

Each signed role opened the exact Connect guide, switched Platform
with one GET, reset to the full roster, and reached the same governed
record by keyboard and Copilot despite its same-name neighbor.
The native filter also found the one expected record without
JavaScript. The one protected linked approval, 32 agents, 1,240
retained executions and two signed Audit segments were unchanged
after the candidate's cold restart. Nine independent signed exact
read witnesses agreed across all three boots. Chromium made no
writes or off-origin requests and recorded no page errors. The
administrator retained both controls. The two omitted stock files
contain 55,704 uncompressed bytes. The run counts downloads, not
compressed transfer, first paint or pressure latency.

The admitted-work evidence manifest SHA-256 is
`92348f5af9798d1457632f30d07a624acaf31305d04508b6b1b201e4cbab8002`.
The asset candidate wheel SHA-256 is
`726e4bb5d280bfc02fdd2e83e4b37eb048724ed8da4e1bb4aa5e66c054ee49ff`.
The installed Chrome comparison evidence manifest SHA-256 is
`fe3c43099a505f1dc27daebe31e297be685e2a3ed245414295ff166759da00dd`.
The private fixture workers and PostgreSQL socket were removed,
and the previous generated test tree was restored to the same path
with exact bytes, links and metadata. Capacity evidence SHA-256 is
`af651fe5a7388aa93a6e5a7f102c285b46407a8b13501bb4853cf74ea367549b`.

**Full repository verification.** All four default shards passed,
with 5,554 passes and 372 unique skips. Both original full runs
reached the predeclared temporary-storage floor, closed without an
application failure result, and released their private temporary
files. The secure shards were still running when the current work
was prepared for GitHub. The native Chromium comparison above
used restricted private PostgreSQL. The full suites did not
configure a PostgreSQL test service.

**Local sample.** In the Cloud desktop, open
`http://127.0.0.1:18085/external-agents`. Filter the two **Sample Help
Desk** records by Platform and compare their connection guides. In
Copilot, choose **Agent** and enter `sample-helpdesk-custom` or
`sample-helpdesk-copilot` to open that exact record. The preview uses
a fixed signed synthetic Viewer and no real provider or account.
The sample cannot issue keys or change records. Its two enrolled
records and saved Trust bytes were identical across a clean stop
and second start. All earlier sample previews were left running.
Sample verification manifest SHA-256
`c82822f48fb8e1eb112c6d3d208522b21f5ab76f8a948f0e6e7ced42966e9fe4`.

**Next · SS-12 · Remove Home Models work when the role cannot read it.**
On the current lineage general Home view still reaches the Models
list before checking whether the role can open that destination.
Port the narrow permission-aligned change verified separately in
`1ab5634` using the same request's validated policy observation.
Verify zero Models list calls when denied, one fresh read when
allowed, unchanged agent Drift, and exact allowed/denied signed
manual and Copilot behavior across a clean restart. A read removed
for denied roles is not a speed claim about the authorized Operator
traffic. Leave protected approval decoding unchanged unless a
current exact trace shows a material fresh-read saving. Keep
the 100-arrival, browser paint and hosted mixed/steady gates open.

## Previous work carried forward

Rounds 3 jobs 1–7, Round 4 implementation jobs and Round 5 jobs 1–3 shipped.
Their remaining verification appears above. Review the original
[Round 3 handoff](../handoff/codex-round-3.md),
[Round 4 handoff](../handoff/codex-round-4.md), and
[Round 5 handoff](../handoff/codex-round-5.md) for the original scope.
