(function () {
  "use strict";

  function element(part) { return document.getElementById("workspace-copilot-" + part); }
  var launch = element("launch");
  if (!launch) return;
  var demand = Boolean(launch.dataset.workspaceCopilotSrc);
  var register = document.currentScript && document.currentScript.registerWorkspaceCopilot;
  // Do not install into a demand-loaded page after its attempt was cancelled.
  if (demand && typeof register !== "function") return;
  var panel = element("panel");
  var close = element("close");
  var find = element("find");
  var recordId = element("id");
  var setting = element("setting");
  var kind = element("kind");
  var findButton = find.querySelector("button");
  var status = element("status");
  var record = element("record");
  var open = element("open");
  var warningDays = element("warning-days");
  var connect = element("connect");
  var limit = element("limit");
  var isolation = element("isolation");
  var controls = element("controls");
  var reason = element("reason");
  var pause = element("pause");
  var resume = element("resume");
  var approve = element("approve");
  var reject = element("reject");
  var checkDecision = element("check-decision");
  var selected = null;
  var ownedRecord = null;
  var ownedLookup = null;
  var ownedRevision = 0;
  var warningDaysTarget = null;
  var approvalRecord = null;
  var pendingDecision = null;
  var busy = false;
  var invalidated = false;
  var applyingLimits = false;
  var applyingIsolation = false;
  var applyingWarningDays = false;
  var reviewDialog = null;
  var confirmation = document.getElementById("mv-confirm");
  var approvalForm = document.getElementById("mv-form");

  function message(text, error) {
    status.textContent = text;
    status.hidden = !text;
    status.classList.toggle("danger-text", !!error);
  }

  function setBusy(value) {
    busy = value;
    recordId.disabled = value || invalidated || recordField() !== recordId;
    if (setting) setting.disabled = value || invalidated || recordField() !== setting;
    findButton.disabled = value || invalidated;
    if (kind) kind.disabled = value || invalidated;
    if (warningDays) warningDays.disabled = value || invalidated;
    limit.disabled = value || invalidated;
    if (isolation) isolation.disabled = value || invalidated;
    pause.disabled = value || invalidated;
    resume.disabled = value || invalidated;
    reason.disabled = value || invalidated;
    approve.disabled = value || invalidated;
    reject.disabled = value || invalidated;
    checkDecision.disabled = value || invalidated;
  }

  function toggle(show) {
    panel.hidden = !show;
    launch.setAttribute("aria-expanded", String(show));
    if (show) (invalidated ? close : recordField()).focus();
    else launch.focus();
  }

  function togglePanel() { toggle(panel.hidden); }
  if (!demand) launch.addEventListener("click", togglePanel);
  close.addEventListener("click", function () { toggle(false); });
  panel.addEventListener("keydown", function (event) {
    if (event.key === "Escape") toggle(false);
  });

  function showRecord(item, recordKind) {
    var approval = recordKind === "approval";
    var owned = recordKind === "owned-agent";
    var discovery = recordKind === "discovery";
    var audit = recordKind === "audit";
    var settings = recordKind === "settings";
    var model = recordKind === "model";
    selected = owned || approval || discovery || audit || settings || model ? null : item;
    ownedRecord = owned ? item : null;
    warningDaysTarget = warningDays && settings && item && item.id === "keys" ? item : null;
    if (warningDays) warningDays.hidden = !warningDaysTarget;
    approvalRecord = approval ? item : null;
    pendingDecision = null;
    approve.hidden = !approvalRecord || !approvalRecord.approval;
    reject.hidden = !approvalRecord || !approvalRecord.rejection;
    checkDecision.hidden = true;
    connect.hidden = !selected;
    limit.hidden = !canReviewLimits(selected);
    var isolationAvailable = isolation && canReviewIsolation(selected);
    var endingIsolation = isolationAvailable && selected.isolation.verb === "release";
    if (isolation) isolation.hidden = !isolationAvailable;
    if (isolationAvailable) {
      isolation.textContent = endingIsolation ? "End isolation" : "Isolate";
      isolation.classList.toggle("btn--danger", !endingIsolation);
    }
    if (selected) connect.href = selected.connect_href;
    else connect.removeAttribute("href");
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
    var identity = audit ? item.agent : approval ? "Request #" + item.id : item.id;
    var auditTime = item.label === "Run expired" ? "Expired " : item.label === "Agent isolated" ? "Recorded " : "";
    var detail = approval
      ? (item.risk ? item.risk.charAt(0).toUpperCase() + item.risk.slice(1) + " risk" : "")
      : (owned ? "" : audit ? auditTime + item.when : item.platform);
    element("identity").textContent = identity + (detail ? " · " + detail : "");
    element("identity").hidden = settings;
    var description = owned || discovery || audit || settings || model ? "" : approval ? item.target : item.description;
    element("description").textContent = description || "";
    element("description").hidden = !description;
    // Approval lookup has already checked this exact ID and the legacy API link.
    open.href = approval ? "/approvals?review=" + item.id + "#approval-" + item.id : item.href;
    open.textContent = owned ? "Open in My agents" : model ? "Open model" : settings ? "Open Settings" : audit ? "Open audit entry"
      : discovery ? "Open enrollment review" : approval ? "Open approval" : "Open agent";
    var control = selected && selected.control;
    var state = element("agent-state");
    state.hidden = !endingIsolation && !control;
    state.textContent = endingIsolation ? "Isolated" : control ? (control.paused ? "Paused" : "Not paused") : "";
    pause.hidden = !allows(selected, true);
    element("reason-label").hidden = pause.hidden;
    resume.hidden = !allows(selected, false);
    controls.hidden = pause.hidden && resume.hidden;
  }

  function invalidate() {
    invalidated = true;
    ownedLookup = null;
    if (reviewDialog && reviewDialog.open) {
      reviewDialog.dispatchEvent(new Event("cancel", {cancelable: true}));
    }
    recordId.value = "";
    if (setting) setting.value = "";
    showRecord(null);
    setBusy(false);
    var changed = "Your access or workspace changed. ";
    if (applyingIsolation) changed += "Reopen the page and check Agent controls and Audit trail before reviewing again.";
    else if (applyingLimits) changed += "Reopen the page and check the current limits and the Audit trail before reviewing again.";
    else if (applyingWarningDays) changed += "Reopen Settings and check Access keys and the Audit trail before reviewing again.";
    else changed += "Reopen the page to use Copilot.";
    message(changed, true);
  }

  document.addEventListener("second-shift:copilot-context-changed", invalidate);

  async function lookup(id) {
    var data = await window.mvFetchJSON("/api/v1/workspace-copilot/agent?" + new URLSearchParams({agent_id: id}), {
      cache: "no-store", timeout: 8000, onAccess: invalidate,
      messages: {404: "No outside agent has that ID. Check the ID and try again."}
    }, "find this agent");
    var encodedId = encodeURIComponent(id);
    if (!data || data.id !== id || data.href !== "/external-agents/" + encodedId ||
        data.connect_href !== "/external-agents?connect=" + encodedId ||
        typeof data.label !== "string" || typeof data.revision !== "string" ||
        (data.control && data.control.principal !== "agent:" + id)) {
      throw new Error("Second Shift could not identify that exact agent. Try again.");
    }
    return data;
  }

  function validAgentId(id) { return /^[a-z0-9][a-z0-9._-]{0,63}$/.test(id); }

  async function lookupOwnedAgent(id, stillCurrent) {
    var data = await window.mvFetchJSON("/api/v1/workspace-copilot/owned-agent?" + new URLSearchParams({agent_id: id}), {
      cache: "no-store", timeout: 8000, onAccess: function () { if (stillCurrent()) invalidate(); },
      messages: {404: "No agent you own has that exact ID. Check My agents and try again."}
    }, "find this agent in My agents");
    if (!data || typeof data !== "object" || Object.keys(data).sort().join(",") !== "href,id,label" ||
        data.id !== id || data.href !== "/my-agents#agent-" + id || typeof data.label !== "string" ||
        !data.label.trim() || Array.from(data.label).length > 80 || /[\p{Cc}\p{Cs}\p{Bidi_Control}\u2028\u2029]/u.test(data.label)) {
      throw new Error("Second Shift could not identify that exact agent. Try again.");
    }
    return data;
  }

  async function lookupApproval(id) {
    var data = await window.mvFetchJSON("/api/v1/workspace-copilot/approval?" + new URLSearchParams({approval_id: id}), {
      cache: "no-store", timeout: 8000, onAccess: invalidate,
      messages: {404: "No available approval has that ID. Check the ID and try again."}
    }, "find this approval");
    if (!data || data.id !== Number(id) || data.href !== "/approvals#approval-" + id ||
        typeof data.label !== "string" ||
        (data.rejection && !hasReview(data, data.rejection)) ||
        (data.approval && (!hasReview(data, data.approval) ||
          typeof data.approval.acknowledgement_required !== "boolean" ||
          typeof data.approval.typed_confirmation_required !== "boolean" ||
          !validTally(data.approval.approved_count, data.approval.approvals_required)))) {
      throw new Error("Second Shift could not identify that exact approval. Try again.");
    }
    return data;
  }

  async function lookupDiscovery(reference) {
    var data = await window.mvFetchJSON("/api/v1/workspace-copilot/discovery?" + new URLSearchParams({external_ref: reference}), {
      cache: "no-store", timeout: 8000, onAccess: invalidate,
      messages: {404: "No available platform record has that exact reference. Check Outside agents and try again."}
    }, "find this discovery");
    if (data && data.id === reference && typeof data.label === "string" && data.label &&
        typeof data.platform === "string" && data.platform && typeof data.href === "string" &&
        data.href.startsWith("/external-agents?add=") && data.href.endsWith("#xa-add")) {
      var href = new URL(data.href, window.location.origin);
      var params = Array.from(href.searchParams);
      if (href.origin === window.location.origin && href.pathname === "/external-agents" && href.hash === "#xa-add" &&
          params.length === 1 && params[0][0] === "add" && params[0][1] === reference && !href.search.includes("&")) {
        return data;
      }
    }
    throw new Error("Second Shift could not identify that exact platform record. Try again.");
  }

  function parseAuditEntryLink(link) {
    var origin = window.location.origin;
    var path = link.startsWith(origin + "/") ? link.slice(origin.length) : link;
    // Check the pasted path as written. Parsing it as a URL could normalize a
    // different path before the exact-entry check.
    var match = /^(\/audit\/entry\/([0-9]{4}-[0-9]{2}-[0-9]{2})\/([0-9a-f]{64}))(?:\?verify=1)?$/.exec(path);
    if (!match) return null;
    var day = match[2];
    var midnight = Date.parse(day + "T00:00:00Z");
    if (day.startsWith("0000-") || !Number.isFinite(midnight) || new Date(midnight).toISOString().slice(0, 10) !== day) {
      return null;
    }
    return {href: match[1], day: day, row_hash: match[3]};
  }

  async function lookupAuditEntry(locator) {
    var params = new URLSearchParams({day: locator.day, row_hash: locator.row_hash});
    var data = await window.mvFetchJSON("/api/v1/workspace-copilot/audit-entry?" + params, {
      cache: "no-store", timeout: 8000, onAccess: invalidate,
      messages: {404: "No available audit entry matches that link. Check Audit trail and try again."}
    }, "find this audit entry");
    if (!data || data.href !== locator.href || !["Limit change", "Run expired", "Agent isolated"].includes(data.label) ||
        typeof data.agent !== "string" || data.agent !== data.agent.trim() || !/^[a-z0-9][a-z0-9._-]{0,63}$/.test(data.agent) ||
        typeof data.when !== "string" || data.when !== data.when.trim() ||
        !/^[0-9]{1,4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2} UTC$/.test(data.when)) {
      throw new Error("Second Shift could not identify that exact audit entry. Try again.");
    }
    return data;
  }

  function parseSettingTarget(id) {
    var option = setting && setting.selectedOptions[0];
    if (!option || option.value !== id || !/^[a-z][a-z0-9_]{0,63}$/.test(id)) return null;
    var href = option.dataset.settingsHref;
    if (href !== "/settings#section-" + id && href !== "/settings#platform-title-" + id) return null;
    return {id: id, label: option.textContent.trim(), href: href};
  }

  async function lookupSettings(target) {
    var data = await window.mvFetchJSON("/api/v1/workspace-copilot/settings?" + new URLSearchParams({target: target.id}), {
      cache: "no-store", timeout: 8000, onAccess: invalidate
    }, "find this destination in Settings");
    if (!data || data.id !== target.id || data.label !== target.label || data.href !== target.href) {
      throw new Error("Second Shift could not find that exact Settings destination. Try again.");
    }
    return data;
  }

  function parseModelName(name) {
    var normalized = name.trim().replace(/\s+/gu, " ");
    return /^[\p{L}\p{N}_][\p{L}\p{N}_ .:/@+\-]{0,119}$/u.test(normalized) ? normalized : null;
  }

  async function lookupModel(name) {
    var data = await window.mvFetchJSON("/api/v1/workspace-copilot/model?" + new URLSearchParams({name: name}), {
      cache: "no-store", timeout: 8000, onAccess: invalidate,
      messages: {404: "No model has that exact name. Check Models and try again."}
    }, "find this model");
    if (!data || typeof data.id !== "string" || !/^MDL-[0-9a-f]{20}$/.test(data.id) ||
        data.label !== name || data.href !== "/models/" + data.id) {
      throw new Error("Second Shift could not identify that exact model. Try again.");
    }
    return data;
  }

  function hasReview(item, review) {
    return typeof item.target === "string" && !!item.target &&
      typeof review.summary === "string" && !!review.summary &&
      typeof review.review_revision === "string" && /^[0-9a-f]{64}$/.test(review.review_revision);
  }

  function validTally(count, required) {
    return Number.isSafeInteger(count) && count >= 0 &&
      Number.isSafeInteger(required) && required > 0;
  }

  function tallyText(count, required) {
    return count + " of " + required + " required approvals received.";
  }

  function confirmsApproval(value) {
    return typeof value === "string" && value.length <= 64 && value.trim().toLowerCase() === "approve";
  }

  var lookups = {
    agent: {label: "Agent ID", button: "Find agent", length: 64, lookup: lookup,
      valid: validAgentId, invalid: "Enter the exact ID shown in Outside agents.", finding: "Finding agent…", found: "Agent found."},
    "owned-agent": {label: "Agent ID", button: "Find my agent", length: 64, lookup: lookupOwnedAgent,
      valid: validAgentId, invalid: "Enter the exact ID shown in My agents.", finding: "Finding your agent…", found: "Agent found."},
    approval: {label: "Approval ID", button: "Find approval", length: 10, lookup: lookupApproval,
      valid: function (id) { return /^[1-9][0-9]{0,9}$/.test(id) && Number(id) <= 2147483647; },
      invalid: "Enter the request number shown in Approvals.", finding: "Finding approval…", found: "Approval found."},
    discovery: {label: "Platform record", button: "Find discovery", length: 541, lookup: lookupDiscovery,
      valid: function (ref) { return /^[a-z][a-z0-9_]{0,39}:[^\p{White_Space}\x00-\x1f\x7f]{1,250}$/u.test(ref); },
      invalid: "Enter the exact platform record shown in Outside agents.", finding: "Finding discovery…", found: "Platform record found."},
    audit: {label: "Audit entry link", button: "Find audit entry", length: 512, lookup: lookupAuditEntry, parse: parseAuditEntryLink,
      invalid: "Paste the exact entry link from Audit trail.", finding: "Finding audit entry…", found: "Audit entry found."},
    settings: {label: "Settings destination", button: "Find in Settings", length: 64, lookup: lookupSettings, parse: parseSettingTarget,
      invalid: "Choose a Settings section or platform.", finding: "Finding in Settings…", found: "Settings destination found."},
    model: {label: "Model name", button: "Find model", length: 240, lookup: lookupModel, parse: parseModelName,
      invalid: "Enter the exact name shown in Models.", finding: "Finding model…", found: "Model found."},
  };

  function recordKind() { return kind ? kind.value : find.dataset.defaultKind; }
  function recordField() { return recordKind() === "settings" && setting ? setting : recordId; }

  function clearResult() {
    ownedRevision++;
    showRecord(null);
    message("");
  }

  recordId.addEventListener("input", clearResult);
  if (setting) setting.addEventListener("change", clearResult);

  if (typeof window.addEventListener === "function") {
    window.addEventListener("pageshow", function (event) {
      if (!event.persisted || invalidated) return;
      if (ownedRecord || recordKind() === "owned-agent") clearResult();
      if (ownedLookup) {
        // The restored page may have an older owner context. Let people look
        // again explicitly, and ignore the old request if it replies later.
        ownedLookup = null;
        setBusy(false);
      }
    });
  }

  if (kind) kind.addEventListener("change", function () {
    var choice = recordKind();
    var form = lookups[choice];
    var useSetting = recordField() !== recordId;
    element("id-label").textContent = form.label;
    element("id-label").hidden = recordId.hidden = useSetting;
    element("id-help").hidden = useSetting;
    if (setting) element("setting-label").hidden = setting.hidden = !useSetting;
    setBusy(busy);
    findButton.textContent = form.button;
    element("help-caption").textContent = choice === "audit" ? "Paste the entry link from"
      : choice === "discovery" ? "Use the platform record shown in"
      : choice === "model" ? "Use the exact name shown in" : "Use the ID shown in";
    var agentHelp = element("agent-help"), approvalHelp = element("approval-help"), auditHelp = element("audit-help");
    var modelHelp = element("model-help"), ownedHelp = element("owned-agent-help");
    if (agentHelp) agentHelp.hidden = choice !== "agent" && choice !== "discovery";
    if (approvalHelp) approvalHelp.hidden = choice !== "approval";
    if (auditHelp) auditHelp.hidden = choice !== "audit";
    if (modelHelp) modelHelp.hidden = choice !== "model";
    if (ownedHelp) ownedHelp.hidden = choice !== "owned-agent";
    recordId.maxLength = form.length;
    recordId.inputMode = choice === "approval" ? "numeric" : "text";
    recordId.value = "";
    if (setting) setting.value = "";
    clearResult();
    recordField().focus();
  });

  open.addEventListener("click", function (event) {
    if (recordKind() === "owned-agent" && window.location.pathname === "/my-agents") {
      if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey ||
          (open.target && open.target.toLowerCase() !== "_self") || !open.hasAttribute("href")) return;
      event.preventDefault();
      if (invalidated || !ownedRecord || recordId.value.trim() !== ownedRecord.id ||
          open.getAttribute("href") !== ownedRecord.href) return;
      // A fragment-only navigation would use the old owner cards. Keep the
      // exact destination and let the native GET check ownership again.
      var hash = "#agent-" + ownedRecord.id;
      try {
        if (window.location.hash !== hash || window.location.search) {
          window.history.replaceState(window.history.state, "", ownedRecord.href);
        }
      } catch (_) {
        message("My agents could not be opened. Open the page and try again.", true);
        return;
      }
      toggle(false);
      window.location.reload();
      return;
    }
    if (recordKind() !== "settings" || window.location.pathname !== "/settings" || invalidated ||
        event.metaKey || event.ctrlKey || event.shiftKey || event.altKey || !open.hasAttribute("href")) return;
    toggle(false);
    if (window.location.hash === open.hash) {
      // An unchanged fragment will not emit hashchange. Let the Settings
      // handler focus its exact heading without the browser overriding it.
      event.preventDefault();
      window.dispatchEvent(new Event("hashchange"));
    }
  });

  find.addEventListener("submit", async function (event) {
    event.preventDefault();
    if (busy || invalidated) return;
    var choice = recordKind();
    var form = lookups[choice];
    var id = recordField().value;
    if (choice !== "discovery" && choice !== "settings") id = id.trim();
    showRecord(null);
    var target = id;
    if (form.parse) target = form.parse(id);
    else if (!form.valid(id)) target = null;
    if (target === null) {
      message(form.invalid, true);
      return;
    }
    var attempt = choice === "owned-agent" ? {} : null;
    var revision = ownedRevision;
    if (attempt) ownedLookup = attempt;
    function stillCurrent() {
      return !invalidated && (!attempt || (ownedLookup === attempt && ownedRevision === revision &&
        recordKind() === choice && recordId.value.trim() === target));
    }
    setBusy(true);
    message(form.finding);
    try {
      var result = await form.lookup(target, stillCurrent);
      if (!stillCurrent() || (choice === "settings" && (recordKind() !== choice || setting.value !== target.id)) ||
          (choice === "model" && (recordKind() !== choice || parseModelName(recordId.value) !== target))) return;
      showRecord(result, choice);
      message(form.found);
    } catch (error) {
      if (stillCurrent()) message(error.message || "The record could not be read. Try again.", true);
    } finally {
      if (!attempt || ownedLookup === attempt) {
        if (attempt) {
          if (ownedRevision === revision && !stillCurrent()) clearResult();
          ownedLookup = null;
        }
        setBusy(false);
      }
    }
  });

  if (warningDays) warningDays.addEventListener("click", async function () {
    if (busy || invalidated || !warningDaysTarget) return;
    var target = warningDaysTarget;
    function stillCurrent() {
      return !invalidated && warningDaysTarget === target && recordKind() === "settings" &&
        setting.value === target.id && (applyingWarningDays || !panel.hidden);
    }
    busy = true;
    try {
      var warning = await import(warningDays.dataset.warningDaysSrc);
      if (!stillCurrent()) return;
      if (!approvalForm || typeof approvalForm.showModal !== "function" || approvalForm.open ||
          typeof window.mvForm !== "function") {
        throw new Error("The warning-days review could not be opened.");
      }
      reviewDialog = approvalForm;
      var fields = await window.mvForm("Review warning days", [
        {key: "warning_days", label: "Days before a key expires", type: "number", required: true,
          help: "Enter 0 to 365 days. Use 0 to send no warning."}
      ], {okText: "Review change"});
      reviewDialog = null;
      if (!fields || !stillCurrent()) return;
      setBusy(true);
      var value = typeof fields.warning_days === "string" && /^[0-9]{1,3}$/.test(fields.warning_days)
        ? Number(fields.warning_days) : NaN;
      var result = await warning.reviewWarningDays(value, {
        active: stillCurrent,
        status: function (line) { message(line); },
        accessChanged: invalidate,
        dialog: function (dialog) { reviewDialog = dialog; },
        onApply: function () { applyingWarningDays = true; }
      });
      if (!invalidated && result) message(result.message, result.error);
    } catch (_) {
      if (stillCurrent()) message("Second Shift could not open the warning-days review. Try again.", true);
    } finally {
      applyingWarningDays = false;
      reviewDialog = null;
      setBusy(false);
      if (!invalidated && !panel.hidden && document.activeElement === document.body) {
        (warningDays.hidden ? recordField() : warningDays).focus();
      }
    }
  });

  function allows(agent, pausing) {
    var control = agent && agent.control;
    return control && /^[0-9a-f]{64}$/.test(control.review_revision) &&
      (pausing ? control.can_pause === true && control.paused === false
               : control.can_resume === true && control.paused === true);
  }

  function canReviewLimits(agent) {
    var capability = agent && agent.limit;
    return !!(capability && capability.principal === "agent:" + agent.id &&
      typeof capability.enrollment_revision === "string" && capability.enrollment_revision.length === 64 &&
      /^[0-9a-f]{64}$/.test(capability.enrollment_revision));
  }

  var limitRisks = ["low", "medium", "high"];

  function isLimitTool(name) {
    return typeof name === "string" && name === name.trim() && /^[A-Za-z0-9_.-]{1,64}$/.test(name);
  }

  function limitRequest(fields, capability) {
    var tools = (fields.deny_tools || "").split(/\r?\n/).map(function (name) { return name.trim(); }).filter(Boolean);
    if (tools.length > 64 || !tools.every(isLimitTool)) {
      message("Enter up to 64 valid tool names, one per line.", true);
      return null;
    }
    var body = {principal: capability.principal, enrollment_revision: capability.enrollment_revision,
      deny_tools: Array.from(new Set(tools))};
    if (fields.max_risk) {
      if (!limitRisks.includes(fields.max_risk)) {
        message("Choose Low, Medium, or High for the risk limit.", true);
        return null;
      }
      body.max_risk = fields.max_risk;
    }
    if (fields.max_dollars) {
      body.max_dollars = Number(fields.max_dollars);
      if (!Number.isFinite(body.max_dollars) || body.max_dollars <= 0 || body.max_dollars > 1000000) {
        message("Enter a spending limit greater than $0 and up to $1,000,000.", true);
        return null;
      }
    }
    if (fields.max_wall_seconds) {
      body.max_wall_seconds = Number(fields.max_wall_seconds);
      if (!Number.isFinite(body.max_wall_seconds) || body.max_wall_seconds <= 0 || body.max_wall_seconds > 31536000) {
        message("Enter a time limit greater than 0 and up to 31,536,000 seconds.", true);
        return null;
      }
    }
    if (!body.deny_tools.length && !body.max_risk && !body.max_dollars && !body.max_wall_seconds) {
      message("Choose at least one limit to review.", true);
      return null;
    }
    return body;
  }

  function validCeiling(ceiling) {
    return ceiling && Array.isArray(ceiling.deny_tools) && ceiling.deny_tools.every(isLimitTool) &&
      (ceiling.max_risk === null || limitRisks.includes(ceiling.max_risk)) &&
      (ceiling.max_dollars === null || (Number.isFinite(ceiling.max_dollars) && ceiling.max_dollars > 0)) &&
      (ceiling.max_wall_seconds === null || (Number.isFinite(ceiling.max_wall_seconds) && ceiling.max_wall_seconds > 0));
  }

  function sameCeiling(left, right) {
    return left.max_risk === right.max_risk && left.max_dollars === right.max_dollars &&
      left.max_wall_seconds === right.max_wall_seconds && left.deny_tools.length === right.deny_tools.length &&
      left.deny_tools.every(function (tool, index) { return tool === right.deny_tools[index]; });
  }

  function limitDisplay(key, value) {
    if (value === null) return "No limit";
    if (key === "deny_tools") return value.length ? value.join(", ") : "None";
    if (key === "max_dollars") return "$" + value;
    if (key === "max_wall_seconds") return value + (value === 1 ? " second" : " seconds");
    return value.charAt(0).toUpperCase() + value.slice(1);
  }

  async function confirmLimits(agentId, review) {
    if (confirmation.open) return false;
    var details = document.createElement("dl");
    details.id = "workspace-copilot-limit-review";
    [["deny_tools", "Blocked tools"], ["max_risk", "Maximum risk"], ["max_dollars", "Spending limit"],
      ["max_wall_seconds", "Time limit"]].forEach(function (field) {
      var before = limitDisplay(field[0], review.before[field[0]]);
      var after = limitDisplay(field[0], review.after[field[0]]);
      if (before === after) return;
      var label = document.createElement("dt");
      label.textContent = field[1];
      var values = document.createElement("dd");
      values.style.margin = "0 0 var(--space-2)";
      values.style.overflowWrap = "anywhere";
      values.textContent = "Before " + before + " · After " + after;
      details.append(label, values);
    });
    var heading = document.getElementById("mv-confirm-msg");
    var describedBy = confirmation.getAttribute("aria-describedby");
    reviewDialog = confirmation;
    heading.insertAdjacentElement("afterend", details);
    confirmation.setAttribute("aria-describedby", details.id);
    try {
      return await window.mvConfirm("Apply limits to " + agentId + "?", {okText: "Apply limits"});
    } finally {
      details.remove();
      heading.textContent = "";
      if (describedBy === null) confirmation.removeAttribute("aria-describedby");
      else confirmation.setAttribute("aria-describedby", describedBy);
      reviewDialog = null;
    }
  }

  async function reviewLimits() {
    if (busy || invalidated || !canReviewLimits(selected)) return;
    var reviewed = selected;
    busy = true;
    try {
      if (!approvalForm || typeof approvalForm.showModal !== "function" || typeof window.mvForm !== "function" ||
          !confirmation || typeof confirmation.showModal !== "function" || typeof window.mvConfirm !== "function") {
        message("The limits review could not be opened. Try again.", true);
        return;
      }
      if (approvalForm.open || confirmation.open) return;
      reviewDialog = approvalForm;
      var fields = await window.mvForm("Review limits for " + reviewed.id, [
        {key: "deny_tools", label: "Tools to block", type: "textarea", maxlength: 4160, autocomplete: "off",
          help: "Enter one exact tool name per line."},
        {key: "max_risk", label: "Maximum risk", type: "select", options: [
          {value: "", label: "Keep current limit"}, {value: "low", label: "Low"},
          {value: "medium", label: "Medium"}, {value: "high", label: "High"}]},
        {key: "max_dollars", label: "Spending limit (US dollars)", type: "number", placeholder: "Keep current limit"},
        {key: "max_wall_seconds", label: "Time limit (seconds)", type: "number", placeholder: "Keep current limit"}
      ], {okText: "Review limits"});
      reviewDialog = null;
      if (!fields || invalidated) return;
      var body = limitRequest(fields, reviewed.limit);
      if (!body) return;
      setBusy(true);
      message("Checking the current and proposed limits…");
      var review = await window.mvFetchJSON("/api/v1/workspace-copilot/agent-limit/review", {
        method: "POST", body: body, timeout: 8000, onAccess: invalidate, onContextChange: invalidate,
        messages: {422: "Choose at least one limit that tightens the current rules."}
      }, "review these limits");
      if (invalidated) return;
      if (!review || review.principal !== body.principal || review.enrollment_revision !== body.enrollment_revision ||
          typeof review.review_revision !== "string" || review.review_revision.length !== 64 ||
          !/^[0-9a-f]{64}$/.test(review.review_revision) ||
          !validCeiling(review.before) || !validCeiling(review.after) || sameCeiling(review.before, review.after)) {
        throw new Error("Unverified limits review");
      }
      var confirmed = await confirmLimits(reviewed.id, review);
      if (invalidated) return;
      if (confirmed !== true) {
        message("No limits were changed.");
        return;
      }
      applyingLimits = true;
      message("Applying limits…");
      var answer = await window.mvFetchJSON("/api/v1/workspace-copilot/agent-limit/apply", {
        method: "POST", body: Object.assign({}, body, {review_revision: review.review_revision}), timeout: 10000,
        onAccess: invalidate, onContextChange: invalidate
      }, "apply these limits");
      if (invalidated) return;
      if (!answer || answer.principal !== body.principal || answer.audit_written !== true ||
          !validCeiling(answer.limits) || !sameCeiling(answer.limits, review.after)) {
        throw new Error("Unverified limits response");
      }
      var updated = await lookup(reviewed.id);
      if (invalidated) return;
      if (!canReviewLimits(updated) || updated.limit.enrollment_revision !== body.enrollment_revision) {
        throw new Error("Agent enrollment changed");
      }
      showRecord(updated);
      message("Limits applied and recorded in the Audit trail.");
      if (!panel.hidden) open.focus();
    } catch (error) {
      if (invalidated) return;
      if (error.status === 409 || (!applyingLimits && error.status === 404)) {
        showRecord(null);
        message("The agent or its limits changed. Find the agent again to review the current limits.", true);
      } else if (applyingLimits) {
        showRecord(null);
        message("Second Shift could not confirm the change. Check the current limits and the Audit trail before reviewing again.", true);
      } else {
        message(error.status === 422 ? "Choose at least one limit that tightens the current rules."
          : "Second Shift could not review these limits. Check the agent and try again.", true);
      }
    } finally {
      applyingLimits = false;
      reviewDialog = null;
      setBusy(false);
      if (!invalidated && !panel.hidden && document.activeElement === document.body) {
        (limit.hidden ? recordId : limit).focus();
      }
    }
  }

  function canReviewIsolation(agent) {
    var action = agent && agent.isolation;
    return !!(action && action.principal === "agent:" + agent.id &&
      (action.verb === "contain" || action.verb === "release") &&
      typeof action.selection_revision === "string" && action.selection_revision.length === 64 &&
      /^[0-9a-f]{64}$/.test(action.selection_revision));
  }

  async function refreshIsolationAgent(id) {
    try {
      var agent = await lookup(id);
      if (!invalidated) showRecord(agent);
      return agent;
    } catch (_) {
      if (!invalidated) showRecord(null);
      return null;
    }
  }

  async function reviewIsolation() {
    if (!isolation || busy || invalidated || !canReviewIsolation(selected)) return;
    var reviewed = selected;
    var action = reviewed.isolation;
    var contain = action.verb === "contain";
    var verbLabel = contain ? "Isolate" : "End isolation";
    var target = reviewed.label === action.principal ? action.principal : reviewed.label + " (" + action.principal + ")";
    var body = {principal: action.principal, verb: action.verb, selection_revision: action.selection_revision};
    busy = true;
    try {
      if (!confirmation || typeof confirmation.showModal !== "function" || typeof window.mvConfirm !== "function" ||
          (contain && (!approvalForm || typeof approvalForm.showModal !== "function" || typeof window.mvForm !== "function"))) {
        message("The isolation review could not be opened. Try again.", true);
        return;
      }
      if (confirmation.open || (approvalForm && approvalForm.open)) return;
      if (contain) {
        reviewDialog = approvalForm;
        var fields = await window.mvForm("Review isolation for " + target, [
          {key: "reason", label: "Reason", type: "text", required: true, maxlength: 500, autocomplete: "off",
            help: "The reason is recorded in the Audit trail."}
        ], {okText: "Review isolation"});
        reviewDialog = null;
        if (!fields || invalidated) return;
        body.reason = typeof fields.reason === "string" ? fields.reason.trim() : "";
        if (!body.reason || body.reason.length > 500) {
          message("Enter a reason of up to 500 characters before reviewing isolation.", true);
          return;
        }
      }
      setBusy(true);
      message("Checking the agent's isolation…");
      var review = await window.mvFetchJSON("/api/v1/agent-control-plane/principals/isolation-review", {
        method: "POST", body: body, timeout: 8000, onAccess: invalidate, onContextChange: invalidate
      }, "review this isolation change");
      if (invalidated) return;
      if (!review || review.principal !== body.principal || review.verb !== body.verb ||
          typeof review.review_revision !== "string" || review.review_revision.length !== 64 ||
          !/^[0-9a-f]{64}$/.test(review.review_revision)) {
        throw new Error("Unverified isolation review");
      }
      if (confirmation.open) {
        message("Close the open dialog, then review the agent again.", true);
        return;
      }
      var question = contain
        ? "Isolate " + target + "? This puts the agent in protected isolation and blocks its requests. The reason is “" + body.reason + "”."
        : "End isolation for " + target + "? This agent is isolated. It can work again if its other rules allow it.";
      var prompt = document.getElementById("mv-confirm-msg");
      var confirmed;
      reviewDialog = confirmation;
      try {
        confirmed = await window.mvConfirm(question, {okText: verbLabel, danger: contain});
      } finally {
        if (prompt && prompt.textContent === question) prompt.textContent = "";
        reviewDialog = null;
      }
      if (invalidated) return;
      if (confirmed !== true) {
        message("No isolation change was made.");
        return;
      }
      applyingIsolation = true;
      message(contain ? "Isolating the agent…" : "Ending isolation…");
      var answer = await window.mvFetchJSON("/api/v1/agent-control-plane/principals/isolation-apply", {
        method: "POST", body: Object.assign({}, body, {review_revision: review.review_revision}), timeout: 10000,
        onAccess: invalidate, onContextChange: invalidate
      }, "apply this isolation change");
      if (invalidated) return;
      if (!answer || answer.principal !== body.principal || answer.verb !== body.verb ||
          answer.ok !== true || answer.audit_written !== true) {
        throw new Error("Unverified isolation response");
      }
      var updated = await refreshIsolationAgent(reviewed.id);
      if (invalidated) return;
      if (updated && updated.revision === reviewed.revision && canReviewIsolation(updated) && updated.isolation.verb !== body.verb) {
        message(contain ? "Agent isolated and recorded in the Audit trail." : "Isolation ended and recorded in the Audit trail.");
        if (!panel.hidden) open.focus();
      } else {
        message("The change was recorded. Check Agent controls and Audit trail for the current isolation state.", true);
      }
    } catch (error) {
      if (invalidated) return;
      if (error.status === 401 || error.status === 403) {
        invalidate();
      } else if (error.status === 409) {
        showRecord(null);
        var fresh = await refreshIsolationAgent(reviewed.id);
        if (!invalidated) message(fresh
          ? "The agent or its isolation changed. Review the refreshed agent before trying again."
          : "The agent or its isolation changed. Find the agent again to review it.", true);
      } else if (applyingIsolation) {
        showRecord(null);
        message("The isolation may have changed. Check Agent controls and Audit trail before reviewing again.", true);
      } else {
        message(error.status === 422 ? "Enter a reason without private values or control characters and review again."
          : "Second Shift could not review this isolation. No change was submitted.", true);
      }
    } finally {
      applyingIsolation = false;
      reviewDialog = null;
      setBusy(false);
      if (!invalidated && !panel.hidden && document.activeElement === document.body) {
        (isolation && !isolation.hidden ? isolation : recordId).focus();
      }
    }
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
    // Keep the opener focusable for the shared dialog to restore on cancel.
    busy = true;
    try {
      reviewDialog = confirmation && !confirmation.open ? confirmation : null;
      var confirmed = await window.mvConfirm(
        (pausing ? "Pause " : "Resume ") + reviewed.label + " (" + reviewed.id + ")?" + description,
        {okText: label}
      );
      reviewDialog = null;
      if (!confirmed || invalidated) return;
      setBusy(true);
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
      reviewDialog = null;
      setBusy(false);
      if (!invalidated && !panel.hidden && document.activeElement === document.body && !actionButton.hidden) {
        actionButton.focus();
      }
    }
  }

  async function reviewDecision(reviewed, approving) {
    // The shared prompt fallback only shows fields, so it cannot present
    // the full review the person is about to confirm.
    if (!approvalForm || typeof approvalForm.showModal !== "function" ||
        typeof window.mvForm !== "function") {
      throw new Error("Review dialog unavailable");
    }
    if (approvalForm.open) return null;
    var review = approving ? reviewed.approval : reviewed.rejection;
    var fields = [];
    if (review.acknowledgement_required) {
      fields.push({key: "acknowledged", type: "bool", label: "I read what this action will do"});
    }
    if (review.typed_confirmation_required) {
      fields.push({key: "confirmation", type: "text", label: "Type APPROVE",
        required: true, preserveWhitespace: true});
    }
    if (!approving) {
      fields.push({key: "reason", type: "textarea", label: "Reason (optional)", maxlength: 2000,
        autocomplete: "off", help: "The reason is saved in the audit record."});
    }
    reviewDialog = approvalForm;
    var result = window.mvForm((approving ? "Approve" : "Reject") + " request #" + reviewed.id + "?", fields,
      {okText: approving ? "Confirm approval" : "Confirm rejection", danger: !approving});
    var details = document.createElement("div");
    details.id = "workspace-copilot-approval-review";
    var target = document.createElement("p");
    target.setAttribute("data-user-content", "");
    target.dir = "auto";
    target.textContent = reviewed.label + " for " + reviewed.target +
      (reviewed.risk ? " · " + reviewed.risk + " risk" : "");
    var summary = document.createElement("p");
    summary.setAttribute("data-user-content", "");
    summary.dir = "auto";
    summary.textContent = review.summary;
    var consequence = document.createElement("p");
    consequence.textContent = approving
      ? "This records your approval. The action may proceed once it has all required approvals and passes its other checks."
      : "Second Shift will keep this screened action blocked.";
    details.append(target, summary, consequence);
    if (approving) {
      var progress = document.createElement("p");
      progress.textContent = tallyText(review.approved_count, review.approvals_required);
      details.append(progress);
    }
    document.getElementById("mv-form-fields").prepend(details);
    var describedBy = approvalForm.getAttribute("aria-describedby");
    approvalForm.setAttribute("aria-describedby", details.id);
    var submit = document.getElementById("mv-form-ok");
    var acknowledgement = document.getElementById("mvf-acknowledged");
    var typed = document.getElementById("mvf-confirmation");
    var rejectionReason = document.getElementById("mvf-reason");
    function validate() {
      submit.disabled = (!!acknowledgement && !acknowledgement.checked) ||
        (!!typed && !confirmsApproval(typed.value));
    }
    if (acknowledgement) {
      acknowledgement.required = true;
      acknowledgement.addEventListener("change", validate);
    }
    if (typed) {
      typed.autocomplete = "off";
      typed.spellcheck = false;
      typed.maxLength = 64;
      typed.addEventListener("input", validate);
    }
    validate();
    document.getElementById("mv-form-cancel").focus();
    try {
      var values = await result;
      if (!values ||
          (review.acknowledgement_required && values.acknowledged !== true) ||
          (review.typed_confirmation_required && !confirmsApproval(values.confirmation))) return null;
      return values;
    } finally {
      details.remove();
      if (describedBy === null) approvalForm.removeAttribute("aria-describedby");
      else approvalForm.setAttribute("aria-describedby", describedBy);
      if (acknowledgement) acknowledgement.removeEventListener("change", validate);
      if (typed) {
        typed.removeEventListener("input", validate);
        typed.value = "";
      }
      if (rejectionReason) rejectionReason.value = "";
      submit.disabled = false;
    }
  }

  function waitForDecision(decision, text, error) {
    pendingDecision = decision;
    approve.hidden = true;
    reject.hidden = true;
    checkDecision.hidden = false;
    message(text, error);
  }

  function finishDecision(text) {
    approvalRecord = null;
    pendingDecision = null;
    approve.hidden = true;
    reject.hidden = true;
    checkDecision.hidden = true;
    open.href = "/approvals";
    open.textContent = "Open approvals";
    message(text);
  }

  function approvalReceipt(answer, state) {
    if (state === "approved") return "Request approved.";
    if (state === "denied") return "Your approval is recorded. The request was rejected.";
    if (state !== "pending") return "";
    var text = "Your approval is recorded.";
    if (answer.headers.get("X-Second-Shift-Approval-State-Read") !== "current") return text;
    var count = answer.headers.get("X-Second-Shift-Approval-Count");
    var required = answer.headers.get("X-Second-Shift-Approval-Required");
    if (/^\d+$/.test(count || "") && /^\d+$/.test(required || "") && validTally(Number(count), Number(required))) {
      text += " " + tallyText(Number(count), Number(required));
    }
    return text;
  }

  async function decideApproval(action, checking) {
    if (busy || invalidated || !approvalRecord || !!pendingDecision !== checking) return;
    var approving = action === "approve";
    var reviewed = approvalRecord;
    var review = approving ? reviewed.approval : reviewed.rejection;
    if (!review) return;
    var decision = pendingDecision || {action: action, id: ""};
    var submitted = false;
    busy = true;
    try {
      var values = null;
      if (!checking) {
        values = await reviewDecision(reviewed, approving);
        reviewDialog = null;
        if (!values || invalidated) return;
      }
      setBusy(true);
      var body = {
        approval_id: reviewed.id,
        review_revision: review.review_revision,
        confirmed: true
      };
      if (checking) body.receipt_only = true;
      if (values && review.acknowledgement_required) body.acknowledged = true;
      if (values && review.typed_confirmation_required) body.confirmation = values.confirmation;
      if (!approving && values && values.reason) body.reason = values.reason;
      submitted = true;
      message(checking ? "Checking the decision…" : approving ? "Recording your approval…" : "Recording the rejection…");
      var answer = await window.mvFetchJSON("/api/v1/workspace-copilot/approval/" + action, {
        method: "POST", body: body, raw: true, timeout: 10000, onAccess: invalidate
      }, approving ? "check this approval" : "check this rejection");
      if (invalidated) return;
      var id = answer.headers.get("X-Second-Shift-Decision-Id");
      var audit = answer.headers.get("X-Second-Shift-Approval-Audit");
      var state = answer.headers.get("X-Second-Shift-Approval-State");
      if (!/^approval-v1-[0-9a-f]{64}$/.test(id || "") ||
          (decision.id && id !== decision.id)) {
        throw new Error("Unverified decision receipt");
      }
      if (answer.status === 202 && audit === "pending" && state === "pending") {
        if (answer.body) answer.body.cancel().catch(function () {});
        decision.id = id;
        waitForDecision(decision, "Decision saved. The signed audit is pending. Check the decision in a moment.");
        return;
      }
      var outcome = approving ? approvalReceipt(answer, state) : state === "denied" ? "Request rejected." : "";
      if (answer.status !== 204 || audit !== "delivered" || !outcome) throw new Error("Unverified decision state");
      finishDecision(outcome);
    } catch (error) {
      if (invalidated) return;
      if (error.status === 409 || error.status === 404) {
        showRecord(null);
        message(checking ? "No matching decision could be confirmed. Find the approval to check its current state."
                         : "The request or its review state changed. Find the approval and review it again.", true);
      } else if (submitted) {
        waitForDecision(decision, "Second Shift could not confirm the outcome. Check the decision before trying again.", true);
      } else {
        message("The confirmation could not be opened. Try again.", true);
      }
    } finally {
      reviewDialog = null;
      setBusy(false);
      if (!invalidated && !panel.hidden && document.activeElement === document.body) {
        (!checkDecision.hidden ? checkDecision : !approve.hidden ? approve : !reject.hidden ? reject : !record.hidden ? open : recordId).focus();
      }
    }
  }

  pause.addEventListener("click", function () { act(true); });
  resume.addEventListener("click", function () { act(false); });
  limit.addEventListener("click", reviewLimits);
  if (isolation) isolation.addEventListener("click", reviewIsolation);
  approve.addEventListener("click", function () { decideApproval("approve", false); });
  reject.addEventListener("click", function () { decideApproval("reject", false); });
  checkDecision.addEventListener("click", function () {
    if (pendingDecision) decideApproval(pendingDecision.action, true);
  });
  if (demand) register(togglePanel);
})();
