(function () {
  "use strict";

  function element(part) { return document.getElementById("workspace-copilot-" + part); }
  var launch = element("launch");
  if (!launch) return;
  var panel = element("panel");
  var close = element("close");
  var find = element("find");
  var agentId = element("id");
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
    agentId.disabled = value || invalidated;
    find.querySelector("button").disabled = value || invalidated;
    pause.disabled = value || invalidated;
    resume.disabled = value || invalidated;
    reason.disabled = value || invalidated;
  }

  function toggle(show) {
    panel.hidden = !show;
    launch.setAttribute("aria-expanded", String(show));
    if (show) (invalidated ? close : agentId).focus();
    else launch.focus();
  }

  launch.addEventListener("click", function () { toggle(panel.hidden); });
  close.addEventListener("click", function () { toggle(false); });
  panel.addEventListener("keydown", function (event) {
    if (event.key === "Escape") toggle(false);
  });

  function showRecord(agent) {
    selected = agent;
    record.hidden = !agent;
    reason.value = "";
    if (!agent) {
      element("name").textContent = "";
      element("identity").textContent = "";
      element("description").textContent = "";
      element("agent-state").textContent = "";
      open.removeAttribute("href");
      controls.hidden = true;
      return;
    }
    element("name").textContent = agent.label;
    element("identity").textContent = agent.id + (agent.platform ? " · " + agent.platform : "");
    element("description").textContent = agent.description || "";
    element("description").hidden = !agent.description;
    open.href = agent.href;
    var control = agent.control;
    var state = element("agent-state");
    state.hidden = !control;
    state.textContent = control ? (control.paused ? "Paused" : "Not paused") : "";
    pause.hidden = !control || !control.can_pause;
    element("reason-label").hidden = pause.hidden;
    resume.hidden = !control || !control.can_resume;
    controls.hidden = pause.hidden && resume.hidden;
  }

  function invalidate() {
    invalidated = true;
    if (reviewOpen && confirmation && confirmation.open) {
      confirmation.dispatchEvent(new Event("cancel", {cancelable: true}));
    }
    agentId.value = "";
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

  agentId.addEventListener("input", function () {
    showRecord(null);
    message("");
  });

  find.addEventListener("submit", async function (event) {
    event.preventDefault();
    if (busy || invalidated) return;
    var id = agentId.value.trim();
    showRecord(null);
    if (!/^[a-z0-9][a-z0-9._-]{0,63}$/.test(id)) {
      message("Enter the exact ID shown in Outside agents.", true);
      return;
    }
    setBusy(true);
    message("Finding agent…");
    try {
      var result = await lookup(id);
      if (invalidated) return;
      showRecord(result);
      message("Agent found.");
    } catch (error) {
      if (!invalidated) message(error.message || "The agent could not be read. Try again.", true);
    } finally {
      setBusy(false);
    }
  });

  function allows(agent, pausing) {
    var control = agent && agent.control;
    return control && (pausing ? control.can_pause === true && control.paused === false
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
      if (!allows(fresh, pausing) || fresh.revision !== reviewed.revision || fresh.label !== reviewed.label ||
          fresh.platform !== reviewed.platform || fresh.description !== reviewed.description) {
        showRecord(fresh);
        message("The agent or its controls changed. Review the current record before trying again.", true);
        return;
      }
      var body = {principal: fresh.control.principal};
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
    } catch (_) {
      if (invalidated) return;
      showRecord(null);
      message("Second Shift could not confirm the change. Find the agent again and check its current state before retrying.", true);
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
