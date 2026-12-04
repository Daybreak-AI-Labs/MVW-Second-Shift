(function () {
  "use strict";

  function element(part) { return document.getElementById("workspace-copilot-" + part); }
  var launch = element("launch");
  if (!launch) return;
  var panel = element("panel");
  var close = element("close");
  var find = element("find");
  var recordId = element("id");
  var kind = element("kind");
  var findButton = find.querySelector("button");
  var status = element("status");
  var record = element("record");
  var open = element("open");
  var controls = element("controls");
  var reason = element("reason");
  var pause = element("pause");
  var resume = element("resume");
  var selected = null;
  var busy = false;
  var invalidated = false;
  var reviewOpen = false;
  var confirmation = document.getElementById("mv-confirm");

  function message(text, error) {
    status.textContent = text;
    status.hidden = !text;
    status.classList.toggle("danger-text", !!error);
  }

  function setBusy(value) {
    busy = value;
    recordId.disabled = value || invalidated;
    findButton.disabled = value || invalidated;
    if (kind) kind.disabled = value || invalidated;
    pause.disabled = value || invalidated;
    resume.disabled = value || invalidated;
    reason.disabled = value || invalidated;
  }

  function toggle(show) {
    panel.hidden = !show;
    launch.setAttribute("aria-expanded", String(show));
    if (show) (invalidated ? close : recordId).focus();
    else launch.focus();
  }

  launch.addEventListener("click", function () { toggle(panel.hidden); });
  close.addEventListener("click", function () { toggle(false); });
  panel.addEventListener("keydown", function (event) {
    if (event.key === "Escape") toggle(false);
  });

  function showRecord(item, approval) {
    selected = approval ? null : item;
    record.hidden = !item;
    reason.value = "";
    if (!item) {
      element("name").textContent = "";
      element("identity").textContent = "";
      element("description").textContent = "";
      element("agent-state").textContent = "";
      open.removeAttribute("href");
      controls.hidden = true;
      return;
    }
    element("name").textContent = item.label;
    var identity = approval ? "Request #" + item.id : item.id;
    var detail = approval
      ? (item.risk ? item.risk.charAt(0).toUpperCase() + item.risk.slice(1) + " risk" : "")
      : item.platform;
    element("identity").textContent = identity + (detail ? " · " + detail : "");
    var description = approval ? item.target : item.description;
    element("description").textContent = description || "";
    element("description").hidden = !description;
    open.href = item.href;
    open.textContent = approval ? "Open approval" : "Open agent";
    var control = approval ? null : item.control;
    var state = element("agent-state");
    state.hidden = !control;
    state.textContent = control ? (control.paused ? "Paused" : "Not paused") : "";
    pause.hidden = approval || !allows(item, true);
    element("reason-label").hidden = pause.hidden;
    resume.hidden = approval || !allows(item, false);
    controls.hidden = pause.hidden && resume.hidden;
  }

  function invalidate() {
    invalidated = true;
    if (reviewOpen && confirmation && confirmation.open) {
      confirmation.dispatchEvent(new Event("cancel", {cancelable: true}));
    }
    recordId.value = "";
    showRecord(null);
    setBusy(false);
    message("Your access or workspace changed. Reopen the page to use Copilot.", true);
  }

  document.addEventListener("second-shift:copilot-context-changed", invalidate);

  async function lookup(id) {
    var data = await window.mvFetchJSON("/api/v1/workspace-copilot/agent?" + new URLSearchParams({agent_id: id}), {
      cache: "no-store", timeout: 8000, onAccess: invalidate,
      messages: {404: "No outside agent has that ID. Check the ID and try again."}
    }, "find this agent");
    var expectedUrl = "/external-agents/" + encodeURIComponent(id);
    if (!data || data.id !== id || data.href !== expectedUrl ||
        typeof data.label !== "string" || typeof data.revision !== "string" ||
        (data.control && data.control.principal !== "agent:" + id)) {
      throw new Error("Second Shift could not identify that exact agent. Try again.");
    }
    return data;
  }

  async function lookupApproval(id) {
    var data = await window.mvFetchJSON("/api/v1/workspace-copilot/approval?" + new URLSearchParams({approval_id: id}), {
      cache: "no-store", timeout: 8000, onAccess: invalidate,
      messages: {404: "No available approval has that ID. Check the ID and try again."}
    }, "find this approval");
    if (!data || String(data.id) !== id || data.href !== "/approvals#approval-" + id ||
        typeof data.label !== "string") {
      throw new Error("Second Shift could not identify that exact approval. Try again.");
    }
    return data;
  }

  function lookingForApproval() {
    return (kind ? kind.value : find.dataset.defaultKind) === "approval";
  }

  recordId.addEventListener("input", function () {
    showRecord(null);
    message("");
  });

  if (kind) kind.addEventListener("change", function () {
    var approval = lookingForApproval();
    element("id-label").textContent = approval ? "Approval ID" : "Agent ID";
    findButton.textContent = approval ? "Find approval" : "Find agent";
    element("agent-help").hidden = approval;
    element("approval-help").hidden = !approval;
    recordId.maxLength = approval ? 10 : 64;
    recordId.inputMode = approval ? "numeric" : "text";
    recordId.value = "";
    showRecord(null);
    message("");
    recordId.focus();
  });

  find.addEventListener("submit", async function (event) {
    event.preventDefault();
    if (busy || invalidated) return;
    var id = recordId.value.trim();
    var approval = lookingForApproval();
    showRecord(null);
    var valid = approval
      ? /^[1-9][0-9]{0,9}$/.test(id) && Number(id) <= 2147483647
      : /^[a-z0-9][a-z0-9._-]{0,63}$/.test(id);
    if (!valid) {
      message(approval ? "Enter the request number shown in Approvals." : "Enter the exact ID shown in Outside agents.", true);
      return;
    }
    setBusy(true);
    message(approval ? "Finding approval…" : "Finding agent…");
    try {
      var result = approval ? await lookupApproval(id) : await lookup(id);
      if (invalidated) return;
      showRecord(result, approval);
      message(approval ? "Approval found." : "Agent found.");
    } catch (error) {
      if (!invalidated) message(error.message || "The record could not be read. Try again.", true);
    } finally {
      setBusy(false);
    }
  });

  function allows(agent, pausing) {
    var control = agent && agent.control;
    return control && /^[0-9a-f]{64}$/.test(control.review_revision) &&
      (pausing ? control.can_pause === true && control.paused === false
               : control.can_resume === true && control.paused === true);
  }

  async function act(pausing) {
    if (busy || invalidated || !allows(selected, pausing)) return;
    var reviewed = selected;
    var why = reason.value.trim();
    if (pausing && !why) {
      message("Enter a reason before pausing this agent.", true);
      reason.focus();
      return;
    }
    var label = pausing ? "Pause agent" : "Resume agent";
    var description = pausing
      ? " Second Shift will refuse its next action. The reason saved in its history will be “" + why + "”."
      : " This will remove its pause in Second Shift. Any other restrictions still apply.";
    var actionButton = pausing ? pause : resume;
    setBusy(true);
    try {
      reviewOpen = !confirmation || !confirmation.open;
      var confirmed = await window.mvConfirm(
        (pausing ? "Pause " : "Resume ") + reviewed.label + " (" + reviewed.id + ")?" + description,
        {okText: label}
      );
      reviewOpen = false;
      if (!confirmed || invalidated) return;
      var fresh = await lookup(reviewed.id);
      if (invalidated) return;
      if (!allows(fresh, pausing) || fresh.revision !== reviewed.revision ||
          fresh.control.review_revision !== reviewed.control.review_revision) {
        showRecord(fresh);
        message("The agent or its controls changed. Review the current record before trying again.", true);
        return;
      }
      var body = {principal: fresh.control.principal, review_revision: reviewed.control.review_revision};
      if (pausing) body.reason = why;
      var verb = pausing ? "suspend" : "resume";
      var options = {method: "POST", body: body, timeout: 10000, onAccess: invalidate};
      var answer = pausing
        ? await window.mvFetchJSON("/api/v1/agent-control-plane/principals/suspend", options, "pause this agent")
        : await window.mvFetchJSON("/api/v1/agent-control-plane/principals/resume", options, "resume this agent");
      if (invalidated) return;
      if (!answer || answer.ok !== true || answer.audit_written !== true ||
          answer.principal !== body.principal || answer.verb !== verb) {
        throw new Error("Unverified response");
      }
      var updated = await lookup(reviewed.id);
      if (invalidated) return;
      showRecord(updated);
      var stateKnown = updated.revision === reviewed.revision && updated.control && updated.control.paused === pausing;
      message(stateKnown ? (pausing ? "Agent paused." : "Agent resumed.")
                         : "Change recorded. Open the agent to check its current state.");
      if (!panel.hidden) open.focus();
    } catch (error) {
      if (invalidated) return;
      showRecord(null);
      message(error.status === 409
        ? "The agent or its controls changed. Find the agent again and review the current record."
        : "Second Shift could not confirm the change. Find the agent again and check its current state before retrying.", true);
    } finally {
      reviewOpen = false;
      setBusy(false);
      if (!invalidated && !panel.hidden && document.activeElement === document.body && !actionButton.hidden) {
        actionButton.focus();
      }
    }
  }

  pause.addEventListener("click", function () { act(true); });
  resume.addEventListener("click", function () { act(false); });
})();
