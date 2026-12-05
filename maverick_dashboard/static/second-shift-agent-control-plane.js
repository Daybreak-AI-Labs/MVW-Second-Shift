(function () {
  "use strict";

  var root = document.getElementById("acp-root");
  if (!root) { return; }

  var apiBase = root.dataset.apiBase || "/api/v1/agent-control-plane";
  var canOperate = root.dataset.canOperate === "true";
  var canAudit = root.dataset.canAudit === "true";
  var canAdmin = root.dataset.canAdmin === "true";
  var canHalt = root.dataset.canHalt === "true";
  var haltScope = root.dataset.haltScope || "unknown";
  var maxResponseBytes = 2 * 1024 * 1024;
  var maxAnnouncedErrorChars = 1000;
  var configuredTimeout = Number(root.dataset.requestTimeoutMs || 15000);
  var requestTimeoutMs = Number.isFinite(configuredTimeout) && configuredTimeout >= 10
    ? Math.min(configuredTimeout, 120000)
    : 15000;
  var rosterLimit = 100;
  var rosterOffset = 0;
  var rosterNextOffset = null;
  var desiredRosterOffset = 0;
  var mutationInFlight = false;
  var controlPlaneReady = false;
  var haltAuthorityReady = false;
  var operationRequested = 0;
  var toolPattern = /^[A-Za-z0-9_.-]{1,64}$/;

  var state = document.getElementById("acp-state");
  var output = document.getElementById("acp-output");
  var operationState = document.getElementById("acp-operation-state");
  var rows = document.getElementById("acp-rows");
  var rosterHeading = document.getElementById("acp-roster-title");
  var rosterPage = document.getElementById("acp-roster-page");
  var rosterPrevious = document.getElementById("acp-roster-prev");
  var rosterNext = document.getElementById("acp-roster-next");
  var verbControls = document.getElementById("acp-verb-controls");
  var verbSelect = document.getElementById("acp-verb-select");
  var verbSubmit = document.getElementById("acp-verb-submit");
  var attenuateControls = document.getElementById("acp-attenuate-controls");
  var fleetControls = document.getElementById("acp-fleet-controls");
  var fleetForm = document.getElementById("acp-fleet-form");
  var fleetVerb = document.getElementById("acp-fleet-verb");
  var fleetReview = document.getElementById("acp-fleet-review");
  var fleetApply = document.getElementById("acp-fleet-apply");
  var fleetSelectionState = document.getElementById("acp-fleet-selection-state");
  var timeboxCheck = document.getElementById("acp-timebox-check");
  var timeboxSweep = document.getElementById("acp-timebox-sweep");
  var timeboxStatus = document.getElementById("acp-timebox-status");
  var timeboxTable = document.getElementById("acp-timebox-table");
  var timeboxRows = document.getElementById("acp-timebox-rows");
  var timeboxBusy = false;
  var timeboxCanSweep = false;
  var haltControls = document.getElementById("acp-halt-controls");
  var clearHalt = document.getElementById("acp-clear-halt");
  var outputSummary = document.getElementById("acp-output-summary");
  var verbPrincipal = document.getElementById("acp-verb-principal");
  var attenuatePrincipal = document.getElementById("acp-attenuate-principal");
  var denyTools = document.getElementById("acp-deny-tools");
  var workspaceScopeKnown = root.dataset.workspaceScope === "true";
  var workspaceScopeValue = root.dataset.workspaceValue || "";
  var rosterRows = [];
  var fleetSelection = null;
  var fleetFormVersion = 0;
  var fleetContextChanged = false;
  var reviewedFleetDialog = null;
  var fleetSubmittedScheduleKey = null;
  var fleetTargetsStale = "The group or its agents changed. Review the group again.";
  var fleetReleaseStale = "The group or its isolations changed. Review the group again.";
  var fleetResumeStale = "The group or its pauses changed. Review the group again.";
  var fleetWaitLabels = {3600: "1 hour", 86400: "1 day", 604800: "7 days", 2678400: "31 days"};
  var fleetScheduleKeyPattern = /^[A-Za-z0-9._:-]{1,160}$/;

  var planeRequested = 0;
  var planeApplied = 0;
  var planeRefreshPromise = null;
  var planeLastResult = {
    planeOk: false, halt: null, haltComplete: false, planeError: null, haltError: null
  };

  function fail(message) {
    var error = new Error(message);
    error.code = "invalid_input";
    return error;
  }

  // A reply that does not match what this page expects. The person sees one
  // plain sentence; the precise reason stays in Technical details.
  function failServer(technical) {
    var error = new Error("Second Shift returned something unexpected. Refresh the page and try again.");
    error.code = "invalid_response";
    error.technical = technical;
    return error;
  }

  var VERB_LABELS = {
    suspend: "Pause", resume: "Resume", contain: "Isolate",
    release: "End isolation", ledger: "View history", attenuate: "Limit"
  };
  var STATE_LABELS = {
    running: ["Working", "running"], active: ["Active", "ok"], idle: ["Idle", "idle"],
    suspended: ["Paused", "paused"], contained: ["Isolated", "failed"],
    expired: ["Access expired", "warn"], missing_trust: ["Not yet trusted", "warn"],
    not_yet_valid: ["Not active yet", "warn"], revoked: ["Paused", "paused"]
  };
  var RESULT_CODES = {
    protected_containment: "This agent is isolated. An administrator must end the isolation first.",
    dependency_unavailable: "Part of Second Shift needed for this is not available right now. Try again in a minute.",
    not_applied: "The change did not take effect.",
    containment_failed: "The agent could not be fully isolated. Try again.",
    schedule_unavailable: "A release could not be scheduled. End the isolation manually when it is no longer needed.",
    concurrent_containment: "Someone else changed this agent at the same time. Check the list and try again.",
    already_released: "This agent was already released from isolation.",
    superseded: "Controls changed, so this isolation was not released.",
    release_failed: "The isolation could not be ended. Try again.",
    action_error: "The change could not be completed. Try again.",
    concurrent_halt: "Someone else changed the emergency stop at the same time. Check its state and try again.",
    idempotent_replay: "This exact change had already been applied.",
    recovered: "An earlier unfinished change was completed."
  };
  var TIMEBOX_STATUS_LABELS = {
    arming: "Preparing schedule", scheduled: "Scheduled", releasing: "Release in progress", released: "Released",
    manually_released: "Already ended", superseded: "Not released — controls changed", failed: "Schedule failed"
  };

  function human(value) {
    if (typeof window.mvHuman === "function") { return window.mvHuman(value); }
    var text = String(value || "").replace(/[_-]+/g, " ").trim();
    return text ? text.charAt(0).toUpperCase() + text.slice(1) : "";
  }

  function nameOf(principal) {
    for (var index = 0; index < rosterRows.length; index += 1) {
      if (rosterRows[index].principal === principal) { return displayName(rosterRows[index]); }
    }
    return String(principal || "").replace(/^(user|agent|agents|external|service):/, "");
  }

  function displayName(row) {
    var label = typeof row.label === "string" ? row.label.trim() : "";
    return label || String(row.principal).replace(/^(user|agent|agents|external|service):/, "");
  }

  function duration(seconds) {
    var value = Number(seconds);
    if (!Number.isFinite(value) || value <= 0) { return ""; }
    if (value < 90) { return Math.round(value) + " seconds"; }
    if (value < 5400) { return Math.round(value / 60) + " minutes"; }
    if (value < 129600) { return Math.round(value / 3600) + " hours"; }
    return Math.round(value / 86400) + " days";
  }

  function plainFailure(status, detail, headers) {
    if (detail === "control_plane_disabled") {
      return "Agent controls are turned off. Ask an administrator to turn them on.";
    }
    if (status === 409) {
      return "This changed since you last looked. The list has been refreshed; check it and try again.";
    }
    if (typeof window.mvErrorText === "function") {
      // Headers carry the turned-off reason, so "off" is never read as "no permission".
      return window.mvErrorText({ status: status, headers: headers }, "finish this");
    }
    if (status === 403) { return "You do not have permission to do this. Ask an administrator."; }
    if (status === 400 || status === 422) { return "Some of the details need fixing. Check them and try again."; }
    return "Something went wrong. Try again.";
  }

  function boundedError(error) {
    var message = error && error.message ? error.message : String(error);
    if (message.length <= maxAnnouncedErrorChars) { return message; }
    return message.slice(0, maxAnnouncedErrorChars - 1) + "…";
  }

  function responseDetail(payload) {
    var detail = payload && payload.detail;
    if (typeof detail === "string" && detail) { return detail; }
    if (Array.isArray(detail)) {
      var entries = detail.slice(0, 8).map(function (entry) {
        if (typeof entry === "string") { return entry.slice(0, 250); }
        if (!entry || typeof entry !== "object") { return "One of the values sent was not accepted."; }
        var location = Array.isArray(entry.loc)
          ? entry.loc.filter(function (part) {
            return part !== "body" && part !== "query" && part !== "path";
          }).map(String).join(".")
          : "";
        var message = typeof entry.msg === "string" && entry.msg
          ? entry.msg
          : "One of the values sent was not accepted.";
        return (location ? location + ": " : "") + message.slice(0, 250);
      });
      if (detail.length > entries.length) {
        entries.push(String(detail.length - entries.length) + " more validation error(s)");
      }
      if (entries.length) { return boundedError(entries.join("; ")); }
    }
    if (detail && typeof detail === "object" &&
        typeof detail.message === "string" && detail.message) {
      return detail.message;
    }
    return "That didn't work. Refresh the page and try again.";
  }

  function utf8ByteLength(value) {
    var bytes = 0;
    for (var index = 0; index < value.length; index += 1) {
      var code = value.charCodeAt(index);
      if (code <= 0x7f) { bytes += 1; }
      else if (code <= 0x7ff) { bytes += 2; }
      else if (code >= 0xd800 && code <= 0xdbff &&
          index + 1 < value.length &&
          value.charCodeAt(index + 1) >= 0xdc00 &&
          value.charCodeAt(index + 1) <= 0xdfff) {
        bytes += 4;
        index += 1;
      } else { bytes += 3; }
    }
    return bytes;
  }

  async function boundedResponseText(response) {
    var declared = Number(response.headers.get("content-length") || 0);
    if (declared > maxResponseBytes) {
      if (response.body && typeof response.body.cancel === "function") {
        await response.body.cancel();
      }
      throw failServer("The reply was too large.");
    }
    if (response.body && typeof response.body.getReader === "function" &&
        typeof TextDecoder === "function") {
      var reader = response.body.getReader();
      var decoder = new TextDecoder("utf-8", { fatal: false });
      var received = 0;
      var text = "";
      while (true) {
        var chunk = await reader.read();
        if (chunk.done) { break; }
        received += chunk.value.byteLength;
        if (received > maxResponseBytes) {
          await reader.cancel();
          throw failServer("The reply was too large.");
        }
        text += decoder.decode(chunk.value, { stream: true });
      }
      return text + decoder.decode();
    }
    // Test doubles and older non-browser fetch implementations may not expose a
    // ReadableStream. Keep the validation byte-accurate there, while real
    // browsers take the bounded streaming path above before allocating the body.
    var fallback = await response.text();
    if (utf8ByteLength(fallback) > maxResponseBytes) {
      throw failServer("The reply was too large.");
    }
    return fallback;
  }

  async function readJson(response) {
    var text = await boundedResponseText(response);
    var payload;
    try { payload = text ? JSON.parse(text) : {}; }
    catch (_error) { throw failServer("The reply could not be read. Refresh the page and try again."); }
    if (!response.ok) {
      var detail = responseDetail(payload);
      var responseError = fail(plainFailure(response.status, detail, response.headers));
      responseError.technical = detail;
      responseError.status = response.status;
      responseError.payload = payload;
      throw responseError;
    }
    return payload;
  }

  async function requestAt(url, options, observeResponse) {
    var supplied = options || {};
    var settings = Object.assign({ credentials: "same-origin" }, supplied);
    settings.headers = Object.assign(
      { Accept: "application/json" }, supplied.headers || {}
    );
    if (settings.body) { settings.headers["Content-Type"] = "application/json"; }
    var controller = typeof AbortController === "function" ? new AbortController() : null;
    var timeout = null;
    if (controller) {
      settings.signal = controller.signal;
      timeout = setTimeout(function () { controller.abort(); }, requestTimeoutMs);
    }
    try {
      var response = await fetch(url, settings);
      if (observeResponse) { observeResponse(response); }
      return await readJson(response);
    } catch (error) {
      if (controller && controller.signal.aborted) {
        throw fail("Second Shift took too long to answer. Nothing is assumed to have changed; refresh to check.");
      }
      throw error;
    } finally {
      if (timeout !== null) { clearTimeout(timeout); }
    }
  }

  function request(path, options) {
    return requestAt(apiBase + path, options);
  }

  function isReviewedFleetVerb(verb) {
    return verb === "release" || verb === "resume" || verb === "suspend" || verb === "contain";
  }

  function summaryLines(payload) {
    var lines = [];
    if (!payload || typeof payload !== "object") { return lines; }
    if (Array.isArray(payload)) {
      payload.slice(0, 100).forEach(function (item) {
        if (!item || typeof item !== "object") { return; }
        var when = typeof window.mvWhen === "function" ? window.mvWhen(item.ts) : "";
        var text = human(item.kind || "event");
        if (typeof item.detail === "string" && item.detail) { text += ": " + boundedError(item.detail); }
        lines.push((when ? when + " — " : "") + text);
      });
      if (!lines.length) { lines.push("No history has been recorded yet. Actions on this agent appear here."); }
      return lines;
    }
    if (Array.isArray(payload.results)) {
      payload.results.forEach(function (item) {
        if (!item || typeof item !== "object") { return; }
        if (payload.verb === "release") {
          lines.push(item.principal + " · " + (item.ok ? "Isolation ended" : "Not released"));
          return;
        }
        if (payload.verb === "resume") {
          lines.push(item.principal + " · " + (item.ok ? "Resumed" : "Not resumed"));
          return;
        }
        if (payload.verb === "suspend") {
          lines.push(item.principal + " · " + (item.ok ? "Paused" : "Not paused"));
          return;
        }
        if (payload.verb === "contain") {
          lines.push(item.principal + " · " + (item.ok
            ? (item.release_scheduled ? "Isolated, release eligible after the reviewed wait" : "Isolated")
            : "Not isolated"));
          return;
        }
        lines.push(nameOf(item.principal) + ": " + (item.ok ? "done" :
          "not done" + (RESULT_CODES[item.code] ? " — " + RESULT_CODES[item.code] : "")));
      });
    }
    if (Array.isArray(payload.principals) && !Array.isArray(payload.results)) {
      payload.principals.forEach(function (principal) { lines.push(isReviewedFleetVerb(payload.verb) ? principal : nameOf(principal)); });
    }
    return lines;
  }

  function show(label, payload, ticket) {
    if (ticket !== undefined && ticket !== null && ticket !== operationRequested) {
      return false;
    }
    var parts = [label];
    if (payload && typeof payload === "object" && !Array.isArray(payload)) {
      if (payload.ok === false && RESULT_CODES[payload.code]) {
        parts.push(RESULT_CODES[payload.code]);
      }
      if (Object.prototype.hasOwnProperty.call(payload, "audit_written")) {
        parts.push(payload.audit_written === true
          ? "It was recorded in the history."
          : payload.audit_written === false
            ? "Warning: it was not recorded in the history."
            : "Second Shift could not confirm it was recorded in the history. Refresh the page to see the latest.");
      }
    }
    var announced = parts.map(function (part) {
      return /[.!?]$/.test(part) ? part : part + ".";
    }).join(" ");
    operationState.textContent = announced;
    if (outputSummary) {
      outputSummary.textContent = "";
      var lines = summaryLines(payload);
      if (lines.length) {
        var list = document.createElement("ul");
        lines.forEach(function (line) {
          var item = document.createElement("li");
          item.textContent = line;
          list.appendChild(item);
        });
        outputSummary.appendChild(list);
      }
    }
    output.textContent = typeof payload === "string"
      ? payload
      : JSON.stringify(payload, null, 2);
    return true;
  }

  function showError(error, prefix, ticket) {
    if (ticket !== undefined && ticket !== null && ticket !== operationRequested) {
      return false;
    }
    var message = boundedError(error);
    operationState.textContent = (prefix || "That did not work") + ". " + message;
    if (outputSummary) { outputSummary.textContent = ""; }
    output.textContent = error && error.technical ? boundedError({ message: String(error.technical) }) : message;
    return true;
  }

  function checkPrincipal(value) {
    var principal = String(value || "");
    if (!principal || principal !== principal.trim() || principal.length > 512 ||
        /[\u0000-\u001f\u007f-\u009f]/.test(principal)) {
      throw fail("Choose an agent or person from the list.");
    }
    return principal;
  }

  function isOutsideIsolation(verb, principal) {
    return (verb === "contain" || verb === "release") && principal.startsWith("agent:");
  }

  function requiresIsolationReview(verb, principal) {
    if (!isOutsideIsolation(verb, principal)) return false;
    // Execution rows can share an outside agent's principal. Only outside
    // roster rows carry enrollment authority, and an unknown stays reviewed.
    var outsideRows = rosterRows.filter(function (row) {
      return row.kind === "external" && row.principal === principal;
    });
    return !outsideRows.length || outsideRows.some(function (row) { return row.enrolled_outside_agent !== false; });
  }

  function outsideAgentName(principal, label) {
    var name = label || nameOf(principal);
    return name === principal ? principal : name + " (" + principal + ")";
  }

  function hasProtectedIsolation(principal) {
    return rosterRows.some(function (row) {
      return row.kind === "external" && row.principal === principal && row.enrolled_outside_agent !== false &&
        row.protected_containment === true;
    });
  }

  function setMark(marker, text) {
    state.dataset.state = marker;
    state.className = "badge " + (marker === "ready" ? "ok" : marker === "failed" ? "failed" : "warn");
    state.textContent = text;
  }

  function setBusy(control, busy) {
    if (!control) { return; }
    if (busy) {
      control.dataset.acpBusy = "true";
      control.setAttribute("aria-busy", "true");
      control.disabled = true;
      return;
    }
    delete control.dataset.acpBusy;
    control.removeAttribute("aria-busy");
    if (control === rosterPrevious) {
      control.disabled = rosterOffset <= 0;
    } else if (control === rosterNext) {
      control.disabled = rosterNextOffset === null;
    } else if (control === clearHalt) {
      control.disabled = !canHalt || !haltAuthorityReady;
    } else if (control === verbSubmit) {
      updateVerbSubmit();
    } else if (control === fleetReview || control === fleetApply) {
      updateFleetControls();
    } else if (control.dataset.requiresControlPlane === "true") {
      control.disabled = !controlPlaneReady;
    } else {
      control.disabled = control.dataset.roleDisabled === "true";
    }
  }

  async function withBusy(control, task) {
    setBusy(control, true);
    try { return await task(); }
    finally { setBusy(control, false); }
  }

  function runGuarded(target, isMutation, task, ownsOutput) {
    if (!target || target.dataset.inFlight === "true") {
      return Promise.resolve(null);
    }
    if (isMutation && mutationInFlight) { return Promise.resolve(null); }
    target.dataset.inFlight = "true";
    if (isMutation) {
      mutationInFlight = true;
      root.dataset.mutationPending = "true";
    }
    var ticket = ownsOutput ? ++operationRequested : null;
    return Promise.resolve()
      .then(function () { return task(ticket); })
      .catch(function (error) {
        if (ownsOutput) { showError(error, undefined, ticket); }
        return null;
      })
      .finally(function () {
        delete target.dataset.inFlight;
        if (isMutation) {
          mutationInFlight = false;
          delete root.dataset.mutationPending;
        }
      });
  }

  async function collectReason(verb, principal) {
    if (typeof window.mvForm !== "function") {
      throw fail("The reason form could not open. Nothing was changed; refresh the page and try again.");
    }
    var reviewedIsolation = requiresIsolationReview(verb, principal);
    var target = isOutsideIsolation(verb, principal) ? outsideAgentName(principal) : nameOf(principal);
    var values = await window.mvForm(
      reviewedIsolation ? "Review isolation for " + target : VERB_LABELS[verb] + " " + target,
      [{
        key: "reason",
        label: "Reason",
        type: "text",
        required: true,
        placeholder: "Why is this needed?",
        help: "The reason is saved in this agent's history."
      }],
      { okText: reviewedIsolation ? "Review isolation" : VERB_LABELS[verb] }
    );
    if (values === null) { return null; }
    var reason = String(values.reason || "").trim();
    if (!reason) { throw fail("A reason is required."); }
    if (reason.length > 500) { throw fail("Reason must be at most 500 characters."); }
    return reason;
  }

  async function confirmAction(message, okText) {
    if (typeof window.mvConfirm !== "function") {
      throw fail("The confirmation could not open. Nothing was changed; refresh the page and try again.");
    }
    return window.mvConfirm(message, { okText: okText });
  }

  function updateVerbSubmit() {
    var verb = verbSelect ? verbSelect.value : "";
    var principal = verbPrincipal ? verbPrincipal.value : "";
    var mutation = verb !== "ledger";
    var releaseUnavailable = requiresIsolationReview("release", principal) && !hasProtectedIsolation(principal);
    var releaseOption = verbSelect && verbSelect.querySelector('option[value="release"]');
    if (releaseOption) releaseOption.disabled = !controlPlaneReady || releaseUnavailable;
    if (verbSubmit) {
      verbSubmit.disabled = verbControls.dataset.roleDisabled === "true" ||
        (mutation && !controlPlaneReady) || (verb === "release" && releaseUnavailable);
    }
  }

  function updateFleetControls() {
    if (!fleetControls || !fleetReview || !fleetApply) { return; }
    var fleetAllowed = workspaceScopeKnown && (canOperate || canAdmin);
    if (fleetControls.dataset.roleDisabled !== "true") {
      fleetControls.disabled = !fleetAllowed || !controlPlaneReady;
      fleetControls.setAttribute("aria-disabled", String(fleetControls.disabled));
    }
    var contextUnavailable = fleetContextChanged && fleetVerb && isReviewedFleetVerb(fleetVerb.value);
    fleetReview.disabled = !fleetAllowed || !controlPlaneReady || contextUnavailable;
    fleetApply.disabled = !fleetAllowed || !controlPlaneReady || !fleetSelection || contextUnavailable;
  }

  function updateRuntimeControls() {
    var options = verbSelect.querySelectorAll("option[data-requires-control-plane]");
    options.forEach(function (option) { option.disabled = !controlPlaneReady; });
    if (verbControls.dataset.roleDisabled !== "true") {
      verbControls.disabled = false;
      verbControls.removeAttribute("aria-disabled");
    }
    if (attenuateControls) {
      attenuateControls.disabled = !canOperate || !controlPlaneReady;
      attenuateControls.setAttribute("aria-disabled", String(attenuateControls.disabled));
    }
    updateFleetControls();
    haltControls.disabled = !canHalt || !haltAuthorityReady;
    haltControls.setAttribute("aria-disabled", String(haltControls.disabled));
    clearHalt.disabled = !canHalt || !haltAuthorityReady;
    var rowMutations = rows.querySelectorAll("button[data-requires-control-plane]");
    rowMutations.forEach(function (button) { button.disabled = !controlPlaneReady; });
    updateVerbSubmit();
  }

  function checkSelectionText(value, label, required) {
    var text = String(value || "");
    if (!text && !required) { return ""; }
    if (!text || text !== text.trim() || text.length > 160 ||
        /[\u0000-\u001f\u007f-\u009f]/.test(text)) {
      throw fail("Choose a group from the list.");
    }
    return text;
  }

  function fleetScopeFromForm() {
    if (!fleetForm) { throw fail("Group actions are unavailable. Refresh the page and try again."); }
    if (!workspaceScopeKnown) { throw fail("Second Shift could not confirm your workspace. Reopen Agent controls and try again."); }
    var form = new FormData(fleetForm);
    var scope = String(form.get("scope") || "");
    if (scope === "workspace") {
      return { tenant: workspaceScopeValue, platform: null };
    }
    if (scope.indexOf("platform:") === 0) {
      var platform = checkSelectionText(scope.slice(9), "Platform", true);
      return { tenant: null, platform: platform };
    }
    throw fail("Choose a group first.");
  }

  function sameFleetScope(first, second) {
    return Boolean(first && second && first.tenant === second.tenant &&
      first.platform === second.platform);
  }

  function validateFleetSelection(payload, requestedScope, requestedVerb) {
    if (!payload || typeof payload !== "object" ||
        payload.schema !== "second-shift.agent-control-plane-selection.v1" ||
        typeof payload.tenant !== "string" || payload.tenant !== payload.tenant.trim() ||
        typeof payload.snapshot_sha256 !== "string" || payload.snapshot_sha256.length !== 64 ||
        !/^[0-9a-f]{64}$/.test(payload.snapshot_sha256) ||
        typeof payload.captured_at !== "number" || !Number.isFinite(payload.captured_at) ||
        payload.captured_at <= 0 || !Array.isArray(payload.principals) ||
        !payload.principals.every(function (principal) { return typeof principal === "string"; }) ||
        !payload.principals.length || payload.principals.length > 500) {
      throw failServer("The group review reply was incomplete.");
    }
    if (payload.verb !== requestedVerb) {
      throw failServer("The group review reply was for a different action. Review the group again.");
    }
    if (["reason", "release_after_seconds", "idempotency_key"].some(function (field) {
      return Object.prototype.hasOwnProperty.call(payload, field);
    })) {
      throw failServer("The group review reply included unexpected details. Review the group again.");
    }
    if (payload.platform !== null && payload.platform !== undefined &&
        (typeof payload.platform !== "string" || !payload.platform ||
         payload.platform !== payload.platform.trim() || payload.platform.length > 160)) {
      throw failServer("The group review reply named an unexpected platform.");
    }
    var principals = payload.principals.map(checkPrincipal);
    var canonical = principals.slice().sort();
    if (principals.some(function (principal, index) { return principal !== canonical[index]; }) ||
        new Set(principals).size !== principals.length) {
      throw failServer("The group review reply was not in the expected order.");
    }
    var expectedTenant = requestedScope.tenant === null && workspaceScopeKnown
      ? workspaceScopeValue : requestedScope.tenant;
    if (expectedTenant !== null && payload.tenant !== expectedTenant) {
      throw failServer("The group review reply was for a different workspace.");
    }
    if ((requestedScope.platform || null) !== (payload.platform || null)) {
      throw failServer("The group review reply was for a different platform.");
    }
    return {
      schema: payload.schema,
      tenant: payload.tenant,
      platform: payload.platform || null,
      principals: principals,
      snapshot_sha256: payload.snapshot_sha256,
      captured_at: payload.captured_at,
      verb: requestedVerb,
      requested_scope: requestedScope,
      requested_verb: requestedVerb
    };
  }

  function invalidateFleetSelection(message) {
    fleetSelection = null;
    if (fleetSelectionState && message) { fleetSelectionState.textContent = message; }
    updateFleetControls();
  }

  function fleetDraft() {
    var form = new FormData(fleetForm);
    return {
      reason: String(form.get("reason") || ""),
      release_after_seconds: String(form.get("release_after_seconds") || ""),
      idempotency_key: String(form.get("idempotency_key") || "")
    };
  }

  function sameFleetDraft(first, second) {
    return first.reason === second.reason && first.release_after_seconds === second.release_after_seconds &&
      first.idempotency_key === second.idempotency_key;
  }

  function renewSubmittedFleetScheduleKey(draft) {
    if (!draft.release_after_seconds || draft.idempotency_key !== fleetSubmittedScheduleKey) return draft;
    var field = fleetForm.querySelector('input[type="hidden"][name="idempotency_key"]');
    var key;
    try {
      if (field && typeof window.mvNewId === "function") key = window.mvNewId();
    } catch (_) { /* Refuse below if a fresh operation ID could not be made. */ }
    if (typeof key !== "string" || !fleetScheduleKeyPattern.test(key) || key === fleetSubmittedScheduleKey) {
      throw fail("The new review could not be prepared. Refresh Agent controls and try again.");
    }
    field.value = key;
    return fleetDraft();
  }

  function fleetReason(value) {
    // Match the server's str.strip() before reviewing or comparing a draft.
    return value.replace(/^[\u0009-\u000d\u001c-\u0020\u0085\u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000]+|[\u0009-\u000d\u001c-\u0020\u0085\u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000]+$/g, "");
  }

  function fleetActionFromForm(draft) {
    if (!fleetForm || !fleetVerb) { throw fail("Group actions are unavailable. Refresh the page and try again."); }
    var verb = String(fleetVerb.value || "");
    var allowed = (verb === "suspend" || verb === "resume") ? canOperate : canAdmin;
    if (!allowed || !isReviewedFleetVerb(verb)) {
      throw fail("Your role cannot use this group action.");
    }
    var pause = verb === "suspend";
    var isolate = verb === "contain";
    var reason = pause || isolate ? fleetReason(draft.reason) : draft.reason.trim();
    if ((pause || isolate) && !reason) {
      throw fail("Give a reason to " + VERB_LABELS[verb].toLowerCase() + " this group.");
    }
    var reasonLength = Array.from(reason).length;
    if (reasonLength > 500) {
      throw fail("Reason must be at most 500 characters.");
    }
    if ((pause || isolate) && /(?! )[\p{C}\p{Z}]/u.test(reason)) {
      throw fail("Enter a printable reason to " + VERB_LABELS[verb].toLowerCase() + " this group.");
    }
    if ((verb === "resume" || verb === "release") && reason) {
      throw fail("Leave the reason empty to " + VERB_LABELS[verb].toLowerCase() + " a group.");
    }
    var secondsRaw = draft.release_after_seconds;
    var seconds = null;
    if (secondsRaw) {
      if (!Object.prototype.hasOwnProperty.call(fleetWaitLabels, secondsRaw)) {
        throw fail("Choose when the release becomes eligible from the list.");
      }
      seconds = Number(secondsRaw);
    }
    var idempotencyKey = draft.idempotency_key;
    if (seconds !== null) {
      if (!isolate) {
        throw fail("Scheduled releases only apply when you isolate a group. Choose No scheduled release, or choose Isolate.");
      }
      if (!fleetScheduleKeyPattern.test(idempotencyKey)) {
        throw fail("The page is not ready yet. Refresh it and try again.");
      }
      if (reasonLength > 462) {
        throw fail("Use at most 462 characters for an isolation reason with a scheduled release.");
      }
    }
    return {
      verb: verb,
      reason: reason || null,
      release_after_seconds: seconds,
      idempotency_key: seconds !== null ? idempotencyKey : null
    };
  }

  function addFleetProposal(payload, proposal) {
    if (!proposal) return;
    if (proposal.reason !== null) payload.reason = proposal.reason;
    if (proposal.release_after_seconds !== null) {
      payload.release_after_seconds = proposal.release_after_seconds;
      payload.idempotency_key = proposal.idempotency_key;
    }
  }

  async function reviewFleetSelection(ticket) {
    if (!controlPlaneReady) {
      throw fail("Second Shift has not confirmed the current state of your agents yet, so nothing was sent. Refresh and try again.");
    }
    var requestedVerb = fleetVerb ? String(fleetVerb.value || "") : "";
    var pause = requestedVerb === "suspend";
    var isolate = requestedVerb === "contain";
    var requiresAdmin = requestedVerb === "release" || isolate;
    if (!isReviewedFleetVerb(requestedVerb) || fleetContextChanged || !(requiresAdmin ? canAdmin : canOperate)) {
      throw fail("Your access could not be confirmed. Reopen Agent controls to review this group.");
    }
    var requestedScope = fleetScopeFromForm();
    var version = fleetFormVersion;
    invalidateFleetSelection("Checking the exact group…");
    var draft = fleetDraft();
    var proposal = null;
    if (pause || isolate) {
      try {
        if (isolate) draft = renewSubmittedFleetScheduleKey(draft);
        proposal = fleetActionFromForm(draft);
      } catch (error) {
        invalidateFleetSelection("Check the group details and press Review group again.");
        throw error;
      }
    }
    var payload = {verb: requestedVerb};
    if (requestedScope.tenant !== null) { payload.tenant = requestedScope.tenant; }
    if (requestedScope.platform) { payload.platform = requestedScope.platform; }
    addFleetProposal(payload, proposal);
    var returned;
    try {
      returned = await request("/bulk/select", {method: "POST", body: JSON.stringify(payload)});
    } catch (error) {
      if (fleetContextChanged) {
        showChangedFleetContext(ticket);
        return null;
      }
      var emptyMessage = requestedVerb === "release" ? "No protected isolations match this group." :
        (pause || isolate) ? "No active agents or people match this group." : "No paused agents or people match this group.";
      var empty = error.status === 404 && error.payload && error.payload.detail === emptyMessage;
      invalidateFleetSelection(empty ? error.payload.detail : "The group could not be reviewed. Check the selection and review again.");
      if (pause && error.status === 422) {
        throw fail("Check the group and enter a pause reason without private values or control characters, then review again.");
      }
      if (isolate && error.status === 422) {
        throw fail("Check the release schedule and enter an isolation reason without private values or control characters, then review again.");
      }
      if (!empty) throw error;
      show(error.payload.detail, null, ticket);
      return null;
    }
    if (fleetContextChanged) {
      showChangedFleetContext(ticket);
      return null;
    }
    if (version !== fleetFormVersion || !fleetVerb || fleetVerb.value !== requestedVerb ||
        !sameFleetScope(requestedScope, fleetScopeFromForm()) || !sameFleetDraft(draft, fleetDraft())) {
      invalidateFleetSelection("The group or action changed. Press Review group again.");
      return null;
    }
    try {
      fleetSelection = validateFleetSelection(returned, requestedScope, requestedVerb);
      fleetSelection.draft = draft;
      fleetSelection.proposal = proposal;
    } catch (error) {
      invalidateFleetSelection("The group review could not be confirmed. Press Review group again.");
      throw error;
    }
    fleetSelectionState.textContent = "Reviewed " + fleetSelection.principals.length +
      (fleetSelection.principals.length === 1 ? " agent or person." : " agents and people.") +
      " You can now apply the action.";
    updateFleetControls();
    show("Group reviewed. These are the agents and people it includes", fleetSelectionBody(fleetSelection), ticket);
    return returned;
  }

  function fleetSelectionBody(selection) {
    var body = {
      schema: selection.schema,
      tenant: selection.tenant,
      platform: selection.platform,
      principals: selection.principals,
      snapshot_sha256: selection.snapshot_sha256,
      captured_at: selection.captured_at
    };
    body.verb = selection.verb;
    return body;
  }

  async function confirmReviewedFleetAction(selection) {
    var dialog = document.getElementById("mv-confirm");
    var heading = document.getElementById("mv-confirm-msg");
    if (!dialog || typeof dialog.showModal !== "function" || !heading) {
      throw fail("The exact group could not be shown in a confirmation. No changes were submitted.");
    }
    if (dialog.open) return false;
    var region = document.createElement("div");
    var resume = selection.verb === "resume";
    var pause = selection.verb === "suspend";
    var isolate = selection.verb === "contain";
    var action = resume ? "resume" : pause ? "pause" : isolate ? "isolate" : "release";
    region.id = "acp-fleet-" + action + "-targets";
    region.tabIndex = 0;
    region.setAttribute("role", "region");
    region.setAttribute("aria-label", (pause || isolate) ? "Reviewed details and targets" : "Reviewed targets");
    region.style.maxHeight = "min(16rem, 35vh)";
    region.style.overflow = "auto";
    region.style.overflowWrap = "anywhere";
    var description = dialog.getAttribute("aria-describedby");
    if (pause || isolate) {
      var descriptions = description ? [description] : [];
      var reason = document.createElement("p");
      reason.id = "acp-fleet-" + action + "-reason";
      reason.textContent = "Reason: " + selection.proposal.reason;
      region.appendChild(reason);
      descriptions.push(reason.id);
      if (isolate) {
        var schedule = document.createElement("p");
        schedule.id = "acp-fleet-isolate-schedule";
        var wait = selection.proposal.release_after_seconds;
        schedule.textContent = wait === null
          ? "No scheduled release. An administrator must end the isolation."
          : "Release becomes eligible after " + fleetWaitLabels[wait] +
            ". An administrator must run due releases. There is no automatic release.";
        region.appendChild(schedule);
        descriptions.push(schedule.id);
      }
      dialog.setAttribute("aria-describedby", descriptions.join(" "));
    }
    var targets = document.createElement("ul");
    selection.principals.forEach(function (principal) {
      var item = document.createElement("li");
      item.textContent = principal;
      targets.appendChild(item);
    });
    region.appendChild(targets);
    heading.insertAdjacentElement("afterend", region);
    reviewedFleetDialog = dialog;
    var count = selection.principals.length;
    var group = count + (count === 1 ? " reviewed agent or person" : " reviewed agents or people");
    try {
      if (isolate) {
        return await confirmAction("Isolate " + group + "? Isolation prevents ordinary resume. Each target is checked again, so some can stay active even when others are isolated.", "Isolate group");
      }
      if (pause) {
        return await confirmAction("Pause " + group + "? Each target is checked again. Some can stay active even when others are paused.", "Pause group");
      }
      if (resume) {
        return await confirmAction("Resume " + group + "? This removes the reviewed pauses. Other restrictions still apply, and some targets can remain paused even when others resume.", "Resume group");
      }
      return await confirmAction("End isolation for " + group +
        "? Each target is checked before release. Some can stay isolated even when others are released.", "End isolation for group");
    } finally {
      reviewedFleetDialog = null;
      region.remove();
      if (pause || isolate) {
        if (description === null) dialog.removeAttribute("aria-describedby");
        else dialog.setAttribute("aria-describedby", description);
      }
    }
  }

  function validateReviewedFleetReceipt(receipt, selection, partial) {
    var wait = selection.verb === "contain" ? selection.proposal.release_after_seconds : null;
    if (!receipt || receipt.verb !== selection.verb || receipt.audit_written !== true || receipt.ok !== !partial ||
        !Array.isArray(receipt.results) || receipt.results.length !== selection.principals.length ||
        Object.prototype.hasOwnProperty.call(receipt, "reason") || Object.prototype.hasOwnProperty.call(receipt, "idempotency_key") ||
        (wait === null ? Object.prototype.hasOwnProperty.call(receipt, "release_after_seconds") : receipt.release_after_seconds !== wait)) {
      throw failServer("The group outcome could not be confirmed.");
    }
    var returned = validateFleetSelection(receipt.selection, selection.requested_scope, selection.verb);
    if (returned.tenant !== selection.tenant || returned.platform !== selection.platform ||
        returned.snapshot_sha256 !== selection.snapshot_sha256 || returned.captured_at !== selection.captured_at ||
        returned.principals.length !== selection.principals.length || returned.principals.some(function (id, index) {
          return id !== selection.principals[index];
        })) {
      throw failServer("The group reply did not identify the exact reviewed targets.");
    }
    var outcomes = receipt.results.map(function (item, index) {
      if (!item || item.principal !== selection.principals[index] || item.verb !== selection.verb || item.audit_written !== true ||
          (item.ok !== true && !(partial && item.ok === false && item.code === "stale_selection")) ||
          (wait === null ? Object.prototype.hasOwnProperty.call(item, "release_scheduled") : item.release_scheduled !== item.ok)) {
        throw failServer("A reviewed target's outcome could not be confirmed.");
      }
      var outcome = {principal: item.principal, ok: item.ok};
      if (wait !== null) outcome.release_scheduled = item.release_scheduled;
      return outcome;
    });
    if (partial && outcomes.every(function (item) { return item.ok; })) {
      throw failServer("The group outcome could not be confirmed.");
    }
    return outcomes;
  }

  function showReviewedFleetResult(result, requestError, selection, refreshed, ticket) {
    var partial = requestError && requestError.status === 409;
    var receipt = partial ? requestError.payload : result;
    var resume = selection.verb === "resume";
    var pause = selection.verb === "suspend";
    var isolate = selection.verb === "contain";
    var wait = isolate ? selection.proposal.release_after_seconds : null;
    var staleMessage = resume ? fleetResumeStale : (pause || isolate) ? fleetTargetsStale : fleetReleaseStale;
    var rosterNote = refreshed.planeOk ? "" : " Reload the agent list to check current state.";
    if (partial && receipt && receipt.detail === staleMessage && !Object.prototype.hasOwnProperty.call(receipt, "results")) {
      show(staleMessage + rosterNote, null, ticket);
      return null;
    }
    if (requestError && (requestError.status === 401 || requestError.status === 403)) {
      show("Second Shift refused the group " + (resume ? "resume" : pause ? "pause" : isolate ? "isolation" : "release") +
        " because access could not be confirmed. Reopen Agent controls before reviewing again", null, ticket);
      return null;
    }
    try {
      var outcomes = validateReviewedFleetReceipt(receipt, selection, Boolean(partial));
      var changed = outcomes.filter(function (item) { return item.ok; }).length;
      var summary;
      if (isolate) {
        summary = partial
          ? "Isolated " + changed + " of " + outcomes.length + " reviewed targets. Review the group again before isolating others."
          : "Isolated all " + outcomes.length + " reviewed targets.";
        if (wait !== null && changed > 0) {
          summary += " Scheduled releases become eligible after " + fleetWaitLabels[wait] + ". An administrator must run due releases.";
        }
      } else if (pause) {
        summary = partial
          ? "Paused " + changed + " of " + outcomes.length + " reviewed targets. Review the group again before pausing others."
          : "Paused all " + outcomes.length + " reviewed targets.";
      } else if (resume) {
        summary = partial
          ? "Resumed " + changed + " of " + outcomes.length + " reviewed targets. Review the group again before resuming others."
          : "Resumed all " + outcomes.length + " reviewed targets.";
      } else {
        summary = partial
          ? "Isolation ended for " + changed + " of " + outcomes.length + " reviewed targets. Review the group again before another release."
          : "Isolation ended for all " + outcomes.length + " reviewed targets.";
      }
      show(summary + rosterNote, {verb: selection.verb, selection: fleetSelectionBody(selection), results: outcomes, audit_written: true}, ticket);
      return receipt;
    } catch (_) {
      var warning = resume ? "Some agents or people may have resumed." : pause ? "Some agents or people may have paused." :
        isolate ? "Some agents or people may have been isolated." : "Some isolations may have changed.";
      show(warning + " Check Agent controls and the Audit trail before reviewing again." +
        (wait !== null ? " Check scheduled releases as well." : "") + rosterNote, null, ticket);
      return null;
    }
  }

  function showChangedFleetContext(ticket) {
    show("Your access or workspace changed. Reopen Agent controls to check the current state and Audit trail before reviewing again", null, ticket);
  }

  async function applyFleetAction(ticket) {
    if (!controlPlaneReady || !fleetSelection) {
      throw fail("Press Review group before applying an action.");
    }
    var selection = fleetSelection;
    var requestedScope = fleetScopeFromForm();
    var draft = fleetDraft();
    if (!sameFleetScope(requestedScope, selection.requested_scope) || selection.verb !== fleetVerb.value ||
        fleetContextChanged || !sameFleetDraft(selection.draft, draft)) {
      invalidateFleetSelection("The group or action changed. Press Review group again.");
      throw fail("The group or action changed. Press Review group again.");
    }
    var action = fleetActionFromForm(draft);
    var version = fleetFormVersion;
    var confirmed = await confirmReviewedFleetAction(selection);
    if (confirmed !== true) return null;
    if (fleetContextChanged || !controlPlaneReady || selection !== fleetSelection || version !== fleetFormVersion ||
        fleetVerb.value !== action.verb || !sameFleetScope(requestedScope, fleetScopeFromForm()) ||
        !sameFleetDraft(selection.draft, fleetDraft())) {
      invalidateFleetSelection("The group or action changed. Press Review group again.");
      return null;
    }
    var body = {selection: fleetSelectionBody(selection), verb: action.verb};
    addFleetProposal(body, selection.proposal);
    // Even an uncertain reply can mean the server bound this key to the reviewed group.
    if (body.idempotency_key) fleetSubmittedScheduleKey = body.idempotency_key;
    var result = null;
    var requestError = null;
    try {
      result = await request("/bulk/actions", {
        method: "POST", body: JSON.stringify(body)
      });
    } catch (error) {
      requestError = error;
    }
    invalidateFleetSelection("Review the group again before another group action.");
    if (fleetContextChanged) {
      showChangedFleetContext(ticket);
      return null;
    }
    var refreshed = await refresh().catch(function () { return {planeOk: false}; });
    if (fleetContextChanged) {
      showChangedFleetContext(ticket);
      return null;
    }
    return showReviewedFleetResult(result, requestError, selection, refreshed, ticket);
  }

  function isNonNegativeInteger(value) {
    return typeof value === "number" && Number.isFinite(value) &&
      Number.isInteger(value) && value >= 0;
  }

  function updateTimeboxButtons() {
    timeboxCheck.disabled = timeboxBusy;
    if (timeboxSweep) timeboxSweep.disabled = !canAdmin || timeboxBusy || !timeboxCanSweep;
  }

  async function readTimeboxList() {
    timeboxCanSweep = false;
    try {
      var payload = await request("/timeboxes", {cache: "no-store"});
      if (!payload || !Array.isArray(payload.items) || payload.items.length !== payload.count || payload.count > 2000) {
        throw failServer("The schedule list could not be read.");
      }
      var rows = payload.items.map(function (item) {
        if (!item || typeof item.principal !== "string" || typeof item.release_at !== "number" ||
            !Number.isFinite(item.release_at) || item.release_at <= 0 ||
            typeof item.status !== "string" ||
            !Object.prototype.hasOwnProperty.call(TIMEBOX_STATUS_LABELS, item.status)) {
          throw failServer("A release schedule could not be read.");
        }
        var principal = document.createElement("th");
        principal.scope = "row";
        principal.textContent = checkPrincipal(item.principal);
        var timestamp = document.createElement("time");
        timestamp.dateTime = new Date(item.release_at * 1000).toISOString();
        timestamp.textContent = timestamp.dateTime.replace("T", " ").replace(/(?:\.000)?Z$/, "");
        var eligibleAt = document.createElement("td");
        eligibleAt.appendChild(timestamp);
        var row = document.createElement("tr");
        row.append(principal, cell(TIMEBOX_STATUS_LABELS[item.status]), eligibleAt);
        return row;
      });
      timeboxRows.replaceChildren(...rows);
      timeboxTable.hidden = rows.length === 0;
      timeboxCanSweep = payload.items.some(function (item) {
        return item.status === "scheduled" || item.status === "releasing";
      });
      return payload.items;
    } catch (_) {
      timeboxRows.replaceChildren();
      timeboxTable.hidden = true;
      return null;
    }
  }

  async function checkTimeboxSchedules() {
    if (timeboxBusy) return;
    timeboxBusy = true;
    updateTimeboxButtons();
    timeboxStatus.textContent = "Checking scheduled releases…";
    try {
      var items = await readTimeboxList();
      timeboxStatus.textContent = items === null ? "Second Shift could not read scheduled releases. Check again."
        : items.length === 0 ? "No scheduled releases found." : "Scheduled releases checked.";
    } finally {
      timeboxBusy = false;
      updateTimeboxButtons();
    }
  }

  function timeboxSweepMessage(payload) {
    if (!payload || !Array.isArray(payload.items) || payload.items.length !== payload.count) {
      throw failServer("The release outcome could not be confirmed.");
    }
    if (payload.count === 0 && payload.summary === undefined) return "No due releases were processed.";
    var counts = {released: 0, already_ended: 0, superseded: 0};
    payload.items.forEach(function (item) {
      if (!item || typeof item.principal !== "string" || item.audit_written !== true ||
          typeof item.ok !== "boolean" || (!item.ok && item.code !== "superseded")) {
        throw failServer("The release outcome could not be confirmed.");
      }
      checkPrincipal(item.principal);
      if (item.code === "superseded") counts.superseded += 1;
      else if (item.code === "already_released") counts.already_ended += 1;
      else counts.released += 1;
    });
    var summary = payload.summary;
    if (!summary || !Object.keys(counts).every(function (key) { return summary[key] === counts[key]; })) {
      throw failServer("The release outcome could not be confirmed.");
    }
    var outcomes = [];
    if (summary.released) outcomes.push(summary.released + (summary.released === 1 ? " isolation ended." : " isolations ended."));
    if (summary.already_ended) outcomes.push(summary.already_ended +
      (summary.already_ended === 1 ? " isolation had already ended." : " isolations had already ended."));
    if (summary.superseded) outcomes.push(summary.superseded +
      (summary.superseded === 1 ? " scheduled release was skipped because controls changed."
        : " scheduled releases were skipped because controls changed."));
    return outcomes.join(" ") || "No due releases were processed.";
  }

  async function runDueTimeboxes() {
    if (!canAdmin || timeboxBusy || !timeboxCanSweep) return;
    timeboxBusy = true;
    updateTimeboxButtons();
    try {
      var confirmed;
      try {
        confirmed = await confirmAction("Run due releases in this workspace? Second Shift checks schedules that are due. " +
          "Each release applies only to its original isolation. A newer isolation stays in place.", "Run due releases");
      } catch (_) {
        timeboxStatus.textContent = "The confirmation could not open. No releases were submitted.";
        return;
      }
      if (confirmed !== true) return;
      timeboxStatus.textContent = "Checking due releases…";
      var result = "";
      try {
        result = timeboxSweepMessage(await request("/timeboxes/sweep", {method: "POST"}));
      } catch (_) {
        // A lost receipt can follow a completed release. Re-read without replaying the write.
      }
      var refreshed = await Promise.allSettled([readTimeboxList(), refresh()]);
      if (!result) {
        timeboxCanSweep = false;
        timeboxStatus.textContent = "Isolation state may have changed. Check scheduled releases, Agent controls, and Audit trail before running again.";
        return;
      }
      var schedulesRead = refreshed[0].status === "fulfilled" && refreshed[0].value !== null;
      var rosterRead = refreshed[1].status === "fulfilled" && refreshed[1].value.planeOk;
      timeboxStatus.textContent = result + (schedulesRead ? "" : " Check scheduled releases again for the current schedule list.") +
        (rosterRead ? "" : " Reload the agent list for the current isolation state.");
    } finally {
      timeboxBusy = false;
      updateTimeboxButtons();
    }
  }

  function hasMetricContract(value, names) {
    if (!value || typeof value !== "object" || Array.isArray(value)) { return false; }
    return names.every(function (name) { return isNonNegativeInteger(value[name]); });
  }

  function validatePlaneSnapshot(payload) {
    if (!payload || typeof payload !== "object" ||
        !payload.status || !payload.agents) {
      throw failServer("The agent status reply was incomplete.");
    }
    var st = payload.status;
    var agents = payload.agents;
    var capturedAt = st.captured_at;
    var rosterCapturedAt = agents.captured_at;
    var complete = st.schema === "second-shift.agent-control-plane-status.v1" &&
      typeof capturedAt === "number" && Number.isFinite(capturedAt) && capturedAt >= 0 &&
      typeof rosterCapturedAt === "number" && Number.isFinite(rosterCapturedAt) &&
      rosterCapturedAt === capturedAt &&
      typeof st.enabled === "boolean" && typeof st.halted === "boolean" &&
      typeof st.halt_scope === "string" && st.halt_scope.length > 0 &&
      typeof st.trust_enforced === "boolean" &&
      typeof st.external_agents_enabled === "boolean" &&
      hasMetricContract(
        st.native, ["principals", "running_goals", "suspended", "contained"]
      ) &&
      hasMetricContract(
        st.external, ["agents", "active", "suspended", "contained"]
      );
    if (!complete) {
      throw failServer("The agent status reply was incomplete or out of date.");
    }
    return { status: st, agents: agents };
  }

  function applyStatus(st, halt, haltError) {
    var haltStatusComplete = !haltError && halt && typeof halt.active === "boolean" &&
      halt.scope === haltScope &&
      (haltScope === "local" ||
        (haltScope === "cluster" && typeof halt.cluster_halt === "boolean")) &&
      st.halted === halt.active;
    haltAuthorityReady = Boolean(haltStatusComplete);
    controlPlaneReady = Boolean(st.enabled === true && haltStatusComplete);
    updateRuntimeControls();
    var native = st && st.native ? st.native : {};
    var external = st && st.external ? st.external : {};
    document.getElementById("acp-native").textContent = String(native.principals ?? "—");
    document.getElementById("acp-external").textContent = String(external.agents ?? "—");
    var suspended = Number(native.suspended);
    var externalSuspended = Number(external.suspended);
    var nativeContained = Number(native.contained);
    var externalContained = Number(external.contained);
    document.getElementById("acp-suspended").textContent =
      Number.isFinite(suspended) && Number.isFinite(externalSuspended) &&
        Number.isFinite(nativeContained) && Number.isFinite(externalContained)
        ? String(suspended + externalSuspended) + " / " +
          String(nativeContained + externalContained)
        : "—";

    var title = document.getElementById("acp-health-title");
    var detail = document.getElementById("acp-health-detail");
    if (!haltStatusComplete) {
      setMark("partial", "Unknown");
      title.textContent = "Emergency stop state is unknown";
      detail.textContent = "Second Shift could not check the emergency stop. Don't assume agents are running or stopped; refresh to try again.";
    } else if (halt.active) {
      if (haltScope === "cluster" && halt.cluster_halt !== true) {
        setMark("failed", "Partly stopped");
        title.textContent = "The stop is not confirmed everywhere";
        detail.textContent = "This Second Shift server is stopped, but others may still be running.";
      } else {
        setMark("failed", "Stopped");
        title.textContent = haltScope === "cluster"
          ? "All agents on every server are stopped"
          : "All agents on this server are stopped";
        detail.textContent = "The emergency stop is on and confirmed. Use Resume all work when it is safe.";
      }
    } else if (!st.enabled) {
      setMark("partial", "View only");
      title.textContent = "Agent controls are turned off";
      detail.textContent = "You can see your agents, but pausing, isolating and limiting are turned off. Ask an administrator to turn agent controls on.";
    } else {
      setMark("ready", "Ready");
      title.textContent = "Agent controls are ready";
      detail.textContent = (st.trust_enforced
        ? "Only trusted agents may act. "
        : "Agents do not need to be approved as trusted before they act. ") +
        (st.external_agents_enabled ? "Outside agents can connect." : "Outside agents cannot connect.");
    }
  }

  function cell(text) {
    var td = document.createElement("td");
    td.textContent = text;
    return td;
  }

  function currentRosterFocus() {
    var active = document.activeElement;
    if (!active || !rows.contains(active)) { return null; }
    var principal = active.dataset.acpPrincipal;
    var verb = active.dataset.acpVerb;
    return principal ? { principal: principal, verb: verb || "" } : { principal: "", verb: "" };
  }

  function restoreRosterFocus(previous) {
    if (!previous) { return; }
    var buttons = rows.querySelectorAll("button[data-acp-principal]");
    var principalMatch = null;
    for (var index = 0; index < buttons.length; index += 1) {
      var button = buttons[index];
      if (button.dataset.acpPrincipal !== previous.principal) { continue; }
      if (!principalMatch) { principalMatch = button; }
      if (button.dataset.acpVerb === previous.verb) {
        button.focus();
        return;
      }
    }
    if (principalMatch) { principalMatch.focus(); return; }
    rosterHeading.focus();
  }

  function ceilingOf(row) {
    if (row.kind !== "external") { return "—"; }
    var parts = [];
    parts.push(row.max_risk ? "Highest risk: " + human(row.max_risk) : "No risk limit");
    parts.push(row.max_dollars === null || row.max_dollars === undefined
      ? "No spending limit"
      : "Spending limit: " + (window.mvMoney ? window.mvMoney(row.max_dollars) : "$" + row.max_dollars));
    if (row.deny_tools && row.deny_tools.length) {
      parts.push("Blocked tools: " + row.deny_tools.map(human).join(", "));
    }
    if (row.allow_tools && row.allow_tools.length) {
      parts.push("Only these tools: " + row.allow_tools.map(human).join(", "));
    }
    if (row.max_wall_seconds !== null && row.max_wall_seconds !== undefined) {
      parts.push("Time limit: " + duration(row.max_wall_seconds));
    }
    return parts.join(" · ");
  }

  function validateToolList(value, field) {
    if (!Array.isArray(value) || value.length > 256 ||
        value.some(function (name) { return !toolPattern.test(name); })) {
      throw failServer("The list had a " + field + " tool list that could not be read.");
    }
    return value.slice();
  }

  function validateRosterRow(value) {
    if (!value || typeof value !== "object" || Array.isArray(value)) {
      throw failServer("The list had a row that could not be read.");
    }
    var row = Object.assign({}, value);
    row.principal = checkPrincipal(row.principal);
    if (row.kind !== "native" && row.kind !== "external") {
      throw failServer("The list had a row whose kind of agent or person is not recognized.");
    }
    if (typeof row.state !== "string" || !row.state || row.state.length > 64 ||
        /[\u0000-\u001f\u007f-\u009f]/.test(row.state)) {
      throw failServer("The list had a row with a state that is not recognized.");
    }
    if (!isNonNegativeInteger(row.running_goals) ||
        typeof row.revoked !== "boolean" || typeof row.contained !== "boolean") {
      throw failServer("The list had a row whose controls could not be read.");
    }
    if ((row.enrolled_outside_agent !== undefined && typeof row.enrolled_outside_agent !== "boolean") ||
        (row.protected_containment !== undefined && typeof row.protected_containment !== "boolean")) {
      throw failServer("The list had a row whose isolation state could not be read.");
    }
    if (row.label !== undefined && (typeof row.label !== "string" || row.label.length > 512)) {
      row.label = "";
    }
    if (row.platform !== undefined &&
        (typeof row.platform !== "string" || row.platform.length > 128 ||
         /[\u0000-\u001f\u007f-\u009f]/.test(row.platform))) {
      throw failServer("The list had a row whose platform name could not be read.");
    }
    if (row.revoked_reason !== undefined &&
        (typeof row.revoked_reason !== "string" || row.revoked_reason.length > 500 ||
         /[\u0000-\u001f\u007f-\u009f]/.test(row.revoked_reason))) {
      throw failServer("The list had a row whose incident summary could not be read.");
    }
    if (row.max_risk !== null && row.max_risk !== undefined &&
        !["low", "medium", "high"].includes(row.max_risk)) {
      throw failServer("The list had a row whose risk limit could not be read.");
    }
    ["max_dollars", "max_wall_seconds"].forEach(function (field) {
      if (row[field] !== null && row[field] !== undefined &&
          (typeof row[field] !== "number" || !Number.isFinite(row[field]) || row[field] <= 0)) {
        throw failServer("The list had a row whose number limit could not be read.");
      }
    });
    row.allow_tools = validateToolList(row.allow_tools || [], "allowed");
    row.deny_tools = validateToolList(row.deny_tools || [], "denied");
    return row;
  }

  async function mutatePrincipal(verb, principal, reason, ticket) {
    if (!controlPlaneReady) {
      throw fail("Second Shift has not confirmed the current state of your agents yet, so nothing was sent. Refresh and try again.");
    }
    var body = { principal: principal };
    if (isOutsideIsolation(verb, principal)) {
      if (requiresIsolationReview(verb, principal)) {
        throw fail("The agent's enrollment changed. Review this action again.");
      }
      body.unenrolled_only = true;
    }
    if (reason !== undefined) { body.reason = reason; }
    var options = { method: "POST", body: JSON.stringify(body) };
    var result = null;
    var requestError = null;
    try {
      result = await request("/principals/" + verb, options);
    } catch (error) {
      requestError = error;
    }
    var refreshed = await refresh();
    if (requestError) {
      if (requestError.payload && requestError.payload.ok === false) {
        show("Not done: " + VERB_LABELS[verb] + " " + nameOf(principal) +
          (refreshed.planeOk ? "" : ". The list could not be refreshed"),
        requestError.payload, ticket);
        return requestError.payload;
      }
      showError(requestError, refreshed.planeOk
        ? VERB_LABELS[verb] + " did not go through. The list has been refreshed"
        : VERB_LABELS[verb] + " did not go through, and the list could not be refreshed", ticket);
      return null;
    }
    show((result.ok ? "Done: " : "Not done: ") + VERB_LABELS[verb] + " " + nameOf(principal) +
      (refreshed.planeOk ? "" : ". The list could not be refreshed, so check it before relying on this"), result, ticket);
    return result;
  }

  async function reviewOutsideIsolation(verb, principal, reason, ticket) {
    if (!canAdmin) throw fail("Only an administrator can isolate an agent or end its isolation.");
    if (!controlPlaneReady) throw fail("Refresh the agent list before reviewing this change.");
    if (verb === "release" && !hasProtectedIsolation(principal)) {
      throw fail("Only an isolated outside agent can be released. Use Resume for a paused agent.");
    }
    var contain = verb === "contain";
    var target = outsideAgentName(principal);
    var wasBlocked = contain && !hasProtectedIsolation(principal) && rosterRows.some(function (row) {
      return row.kind === "external" && row.principal === principal && row.contained;
    });
    var body = {principal: principal, verb: verb};
    if (contain) body.reason = reason;
    var review;
    try {
      review = await request("/principals/isolation-review", {method: "POST", body: JSON.stringify(body)});
    } catch (error) {
      if (error.status === 409) {
        var updated = await refresh();
        show(updated.planeOk
          ? "The agent or its isolation changed. Check the refreshed list and review the action again."
          : "The agent or its isolation changed. Refresh the list and review the action again.", null, ticket);
      } else {
        showError(error, "Second Shift could not review the action. No change was submitted", ticket);
      }
      return null;
    }
    if (!review || review.principal !== principal || review.verb !== verb || typeof review.review_revision !== "string" ||
        review.review_revision.length !== 64 || !/^[0-9a-f]{64}$/.test(review.review_revision)) {
      throw fail("Second Shift could not confirm the exact agent and action. No change was submitted. Refresh and review again.");
    }
    var question = contain
      ? "Isolate " + target + "? " + (wasBlocked
        ? "This will establish protected isolation that an administrator can review and end."
        : "This will block the agent's next request.") + " The reason is “" + reason + "”."
      : "End isolation for " + target + "? This agent is isolated. It can work again if its other rules allow it.";
    var prompt = document.getElementById("mv-confirm-msg");
    try {
      if ((await confirmAction(question, VERB_LABELS[verb])) !== true) return null;
    } finally {
      if (prompt && prompt.textContent === question) prompt.textContent = "";
    }
    if (!controlPlaneReady) throw fail("The agent list is still being checked. Review the action again after it loads.");
    body.review_revision = review.review_revision;
    var result, requestError;
    try {
      result = await request("/principals/isolation-apply", {method: "POST", body: JSON.stringify(body)});
    } catch (error) {
      requestError = error;
    }
    var refreshed = await refresh().catch(function () { return {planeOk: false}; });
    if (requestError && requestError.status === 409) {
      show(refreshed.planeOk
        ? "The agent or its isolation changed. Check the refreshed list and review the action again."
        : "The agent or its isolation changed. Refresh the list and review the action again.", null, ticket);
      return null;
    }
    if (requestError && (requestError.status === 401 || requestError.status === 403)) {
      show("Second Shift refused this change because it could not confirm your access. Refresh your session before reviewing again", null, ticket);
      return null;
    }
    if (!result || result.principal !== principal || result.verb !== verb || result.ok !== true || result.audit_written !== true) {
      show("The agent's state may have changed. " + (refreshed.planeOk
        ? "Check the refreshed list and the Audit trail before reviewing again"
        : "Refresh the list and check the Audit trail before reviewing again"), null, ticket);
      return null;
    }
    show((contain ? "Outside agent isolated " : "Isolation ended for ") + target +
      (refreshed.planeOk ? "" : ". The list could not be refreshed, so check the current state"), result, ticket);
    return result;
  }

  async function ledger(principal, ticket) {
    var query = new URLSearchParams({ principal: principal, limit: "100" });
    var payload = await request("/principals/ledger?" + query.toString());
    if (ticket === operationRequested) {
      show(
        "History for " + nameOf(principal) + " (" + payload.count +
          (payload.count === 1 ? " event)" : " events)"),
        payload.items,
        ticket
      );
    }
    return payload;
  }

  function verbButton(verb, row, handler, isMutation) {
    var label = VERB_LABELS[verb];
    var principal = row.principal;
    var button = document.createElement("button");
    button.type = "button";
    button.className = verb === "contain" ? "btn btn--danger" : isMutation ? "btn" : "btn btn--ghost";
    button.textContent = label;
    button.dataset.acpPrincipal = principal;
    button.dataset.acpVerb = verb;
    if (isMutation) {
      button.dataset.requiresControlPlane = "true";
      button.disabled = !controlPlaneReady;
    }
    button.setAttribute("aria-label", label + " " + displayName(row));
    button.addEventListener("click", function () {
      runGuarded(button, isMutation, function (ticket) {
        return handler(button, ticket);
      }, true);
    });
    return button;
  }

  function renderRow(row) {
    var tr = document.createElement("tr");
    var needsProtectedIsolation = row.contained && requiresIsolationReview("contain", row.principal) &&
      !hasProtectedIsolation(row.principal);
    if (canOperate && !row.contained) {
      tr.dataset.bulkId = row.principal;
      tr.dataset.bulkLabel = displayName(row);
      tr.dataset.bulkPaused = row.revoked ? "true" : "false";
    }
    var principal = document.createElement("th");
    principal.scope = "row";
    principal.textContent = displayName(row);
    tr.appendChild(principal);
    tr.appendChild(cell((row.kind === "external" ? "Outside agent" : "Second Shift agent or person") +
      (row.platform ? " · " + row.platform : "")));
    var stateCell = document.createElement("td");
    var mark = document.createElement("span");
    var stateLabel = needsProtectedIsolation ? ["Blocked", "failed"] : STATE_LABELS[row.state] || [human(row.state), "idle"];
    mark.className = "badge " + stateLabel[1];
    mark.dataset.state = row.state;
    mark.textContent = stateLabel[0];
    stateCell.appendChild(mark);
    if (row.revoked_reason) {
      var why = document.createElement("div");
      why.className = "muted";
      why.textContent = "Reason: " + row.revoked_reason;
      stateCell.appendChild(why);
    }
    if (needsProtectedIsolation && canAdmin) {
      var explanation = document.createElement("div");
      explanation.className = "muted";
      explanation.textContent = "Use Isolate to establish protected isolation before ending it.";
      stateCell.appendChild(explanation);
    }
    tr.appendChild(stateCell);
    tr.appendChild(cell(String(row.running_goals ?? "—")));
    tr.appendChild(cell(ceilingOf(row)));
    var actions = document.createElement("td");
    var verbs = document.createElement("div");
    verbs.className = "acp-verbs";
    if (row.contained && !needsProtectedIsolation) {
      if (canAdmin) {
        verbs.appendChild(verbButton("release", row, async function (button, ticket) {
          if (requiresIsolationReview("release", row.principal)) {
            return withBusy(button, function () { return reviewOutsideIsolation("release", row.principal, undefined, ticket); });
          }
          var target = isOutsideIsolation("release", row.principal) ? outsideAgentName(row.principal) : displayName(row);
          if (!(await confirmAction(
            "End isolation for " + target + "? It can then be resumed and work again.",
            "End isolation"
          ))) { return null; }
          return withBusy(button, function () {
            return mutatePrincipal("release", row.principal, undefined, ticket);
          });
        }, true));
      }
    } else if (row.revoked && !needsProtectedIsolation) {
      if (canOperate) {
        verbs.appendChild(verbButton("resume", row, async function (button, ticket) {
          if (!(await confirmAction(
            "Resume " + displayName(row) + "? It will be able to work again straight away.",
            "Resume"
          ))) { return null; }
          return withBusy(button, function () {
            return mutatePrincipal("resume", row.principal, undefined, ticket);
          });
        }, true));
      }
    } else {
      if (canOperate && !needsProtectedIsolation) {
        verbs.appendChild(verbButton("suspend", row, async function (button, ticket) {
          var reason = await collectReason("suspend", row.principal);
          if (reason === null) { return null; }
          return withBusy(button, function () {
            return mutatePrincipal("suspend", row.principal, reason, ticket);
          });
        }, true));
      }
      if (canAdmin) {
        verbs.appendChild(verbButton("contain", row, async function (button, ticket) {
          var reason = await collectReason("contain", row.principal);
          if (reason === null) { return null; }
          return withBusy(button, function () {
            if (requiresIsolationReview("contain", row.principal)) return reviewOutsideIsolation("contain", row.principal, reason, ticket);
            return mutatePrincipal("contain", row.principal, reason, ticket);
          });
        }, true));
      }
    }
    if (canOperate && row.kind === "external" && !row.contained) {
      var limit = document.createElement("button");
      limit.type = "button";
      limit.className = "btn";
      limit.textContent = VERB_LABELS.attenuate;
      limit.dataset.acpPrincipal = row.principal;
      limit.dataset.acpVerb = "attenuate";
      limit.dataset.requiresControlPlane = "true";
      limit.disabled = !controlPlaneReady;
      limit.setAttribute("aria-label", "Limit " + displayName(row));
      limit.addEventListener("click", function () { openLimits(row.principal); });
      verbs.appendChild(limit);
    }
    if (canAudit) {
      verbs.appendChild(verbButton("ledger", row, function (button, ticket) {
        return withBusy(button, function () { return ledger(row.principal, ticket); });
      }, false));
    }
    actions.appendChild(verbs);
    tr.appendChild(actions);
    return tr;
  }

  function refillSelect(select, options, emptyLabel) {
    if (!select) { return; }
    var previous = select.value;
    select.textContent = "";
    var placeholder = document.createElement("option");
    placeholder.value = "";
    placeholder.textContent = options.length ? "Choose…" : emptyLabel;
    select.appendChild(placeholder);
    options.forEach(function (entry) {
      var option = document.createElement("option");
      option.value = entry[0];
      option.textContent = entry[1];
      select.appendChild(option);
    });
    var stillThere = options.some(function (entry) { return entry[0] === previous; });
    select.value = stillThere ? previous : "";
  }

  function fillSelectors() {
    refillSelect(verbPrincipal, rosterRows.map(function (row) {
      var label = displayName(row);
      return [row.principal, row.principal.startsWith("agent:") ? outsideAgentName(row.principal, label) : label];
    }), "No agents or people yet");
    refillSelect(attenuatePrincipal, rosterRows.filter(function (row) {
      return row.kind === "external" && !row.contained;
    }).map(function (row) { return [row.principal, displayName(row)]; }),
    "No outside agents connected");
    renderTools();
  }

  function renderTools() {
    if (!denyTools) { return; }
    var chosen = attenuatePrincipal ? attenuatePrincipal.value : "";
    var row = null;
    rosterRows.forEach(function (candidate) { if (candidate.principal === chosen) { row = candidate; } });
    Array.prototype.slice.call(denyTools.querySelectorAll("label, .muted")).forEach(function (node) {
      node.remove();
    });
    var names = [];
    if (row) {
      (row.allow_tools || []).forEach(function (name) {
        if (names.indexOf(name) < 0 && (row.deny_tools || []).indexOf(name) < 0) { names.push(name); }
      });
    }
    if (!names.length) {
      var note = document.createElement("span");
      note.className = "muted";
      note.id = "acp-deny-tools-help";
      note.textContent = !row
        ? "Choose an outside agent to see its tools."
        : "This agent has no listed tools to block. You can still limit its risk, spending and time.";
      denyTools.appendChild(note);
      return;
    }
    names.forEach(function (name) {
      var label = document.createElement("label");
      var box = document.createElement("input");
      box.type = "checkbox";
      box.name = "deny_tool";
      box.value = name;
      label.appendChild(box);
      label.appendChild(document.createTextNode(" " + human(name)));
      denyTools.appendChild(label);
    });
  }

  function openLimits(principal) {
    if (!attenuatePrincipal) { return; }
    attenuatePrincipal.value = principal;
    renderTools();
    var heading = document.getElementById("acp-attenuate-title");
    if (heading && typeof heading.scrollIntoView === "function") { heading.scrollIntoView({ block: "start" }); }
    if (typeof attenuatePrincipal.focus === "function") { attenuatePrincipal.focus(); }
  }

  if (attenuatePrincipal) { attenuatePrincipal.addEventListener("change", renderTools); }

  function applyRoster(payload) {
    if (!payload || !Array.isArray(payload.items)) {
      throw failServer("The list page was larger than allowed or could not be read.");
    }
    var validatedItems = payload.items.map(validateRosterRow);
    var focus = currentRosterFocus();
    var total = Number(payload.total);
    var offset = Number(payload.offset);
    var limit = Number(payload.limit);
    var count = Number(payload.count);
    var end = offset + validatedItems.length;
    var expectedHasMore = end < total;
    var suppliedNext = payload.next_offset === null ? null : Number(payload.next_offset);
    if (!Number.isInteger(total) || total < 0 || !Number.isInteger(offset) || offset < 0 ||
        offset > total || !Number.isInteger(limit) || limit < 1 || limit > rosterLimit ||
        !Number.isInteger(count) || count !== validatedItems.length || count > limit ||
        end > total || payload.has_more !== expectedHasMore ||
        (expectedHasMore && suppliedNext !== end) ||
        (!expectedHasMore && suppliedNext !== null)) {
      throw failServer("The details for moving between list pages could not be read.");
    }
    rosterOffset = offset;
    rosterNextOffset = expectedHasMore ? suppliedNext : null;
    rosterRows = validatedItems;
    rows.textContent = "";
    fillSelectors();
    if (!validatedItems.length) {
      var empty = document.createElement("tr");
      empty.appendChild(cell(total === 0
        ? "No agents or people are working in Second Shift yet. Agents you create, and outside agents you connect, appear here."
        : "This page of the list is empty. Use Previous to go back."));
      empty.firstChild.colSpan = 6;
      rows.appendChild(empty);
    } else {
      validatedItems.forEach(function (row) { rows.appendChild(renderRow(row)); });
    }
    var first = validatedItems.length ? offset + 1 : 0;
    var last = validatedItems.length ? end : 0;
    rosterPage.textContent = "Showing " + first + "–" + last + " of " + total + ".";
    rosterPrevious.disabled = offset <= 0;
    rosterNext.disabled = payload.has_more !== true || rosterNextOffset === null;
    restoreRosterFocus(focus);
    updateRuntimeControls();
    refreshBulk();
  }

  // Pause or resume many agents and people at once: filter the list,
  // select all matching, one confirmation states the count, and the report
  // undoes each change (resume undoes a pause and pause undoes a resume).
  var bulk = null;
  function bulkChange(verb) {
    return async function (item, extra) {
      if (!controlPlaneReady) {
        throw { bulkReason: "Second Shift has not confirmed the current state of your agents yet. Refresh and try again." };
      }
      var paused = item.row.dataset.bulkPaused === "true";
      if (verb === "suspend" && paused) { throw { bulkReason: "It is already paused." }; }
      if (verb === "resume" && !paused) { throw { bulkReason: "It is not paused." }; }
      async function send(how, reason) {
        var body = { principal: item.id };
        if (reason) { body.reason = reason; }
        var result;
        try {
          result = await request("/principals/" + how, { method: "POST", body: JSON.stringify(body) });
        } catch (error) {
          throw { bulkReason: (error && error.message) || "It could not be changed." };
        }
        if (!result || result.ok !== true) {
          throw { bulkReason: (result && typeof result.detail === "string" && result.detail) || "Second Shift could not confirm the change." };
        }
        item.row.dataset.bulkPaused = how === "suspend" ? "true" : "false";
      }
      await send(verb, extra.reason);
      return {
        note: verb === "suspend" ? "paused" : "resumed",
        undo: function () {
          return verb === "suspend" ? send("resume") : send("suspend", "Undo of a resume made from the agent list");
        }
      };
    };
  }
  function refreshBulk() {
    if (!canOperate || typeof window.mvBulk !== "function") { return; }
    if (bulk) { bulk.refresh(); return; }
    if (!rows.querySelector("tr[data-bulk-id]")) { return; }
    bulk = window.mvBulk({
      list: rows, rows: "tr[data-bulk-id]", noun: "agent or person", nouns: "agents and people", filter: true,
      actions: [
        { label: "Pause", verb: "Pause", danger: true,
          ask: async function () {
            if (typeof window.mvForm !== "function") { return null; }
            var values = await window.mvForm("Pause the selected agents and people", [{
              key: "reason", label: "Reason", type: "text", required: true,
              placeholder: "Why is this needed?", help: "The reason is saved in each one's history."
            }], { okText: "Pause them" });
            var reason = values ? String(values.reason || "").trim().slice(0, 500) : "";
            return reason ? { reason: reason } : null;
          },
          run: bulkChange("suspend"), after: function () { refresh(); } },
        { label: "Resume", verb: "Resume", run: bulkChange("resume"), after: function () { refresh(); } }
      ]
    });
  }

  function renderRosterError(error) {
    var focus = currentRosterFocus();
    var message = boundedError(error);
    rows.textContent = "";
    var failed = document.createElement("tr");
    failed.appendChild(cell("Couldn't load the list. " + message));
    failed.firstChild.colSpan = 6;
    rows.appendChild(failed);
    rosterPage.textContent = "Couldn't load the list. Use Reload list to try again.";
    rosterPrevious.disabled = true;
    rosterNext.disabled = true;
    restoreRosterFocus(focus);
  }

  function haltPayloadComplete(payload) {
    return Boolean(payload && typeof payload.active === "boolean" &&
      payload.scope === haltScope &&
      (haltScope === "local" ||
        (haltScope === "cluster" && typeof payload.cluster_halt === "boolean")));
  }

  async function drainPlaneRefreshes() {
    while (planeApplied < planeRequested) {
      var ticket = planeRequested;
      var offset = desiredRosterOffset;
      var results = await Promise.allSettled([
        request("/snapshot?limit=" + rosterLimit + "&offset=" + offset),
        requestAt("/api/v1/halt", { cache: "no-store" })
      ]);
      if (ticket !== planeRequested) { continue; }
      var halt = results[1].status === "fulfilled" ? results[1].value : null;
      var haltError = results[1].status === "rejected" ? results[1].reason : null;
      var refreshResult = {
        planeOk: false,
        halt: halt,
        haltComplete: haltPayloadComplete(halt),
        planeError: null,
        haltError: haltError
      };
      var planeError = null;
      if (results[0].status === "fulfilled") {
        try {
          var validated = validatePlaneSnapshot(results[0].value);
          applyStatus(validated.status, halt, haltError);
          applyRoster(validated.agents);
          refreshResult.planeOk = true;
        } catch (invalidSnapshotError) {
          planeError = invalidSnapshotError;
        }
      } else {
        planeError = results[0].reason;
      }
      if (planeError) {
        refreshResult.planeError = planeError;
        controlPlaneReady = false;
        haltAuthorityReady = haltPayloadComplete(halt);
        updateRuntimeControls();
        setMark("failed", "Unavailable");
        document.getElementById("acp-health-title").textContent =
          "Couldn't check your agents";
        document.getElementById("acp-health-detail").textContent = boundedError(planeError);
        renderRosterError(planeError);
      }
      planeLastResult = refreshResult;
      planeApplied = ticket;
    }
    return planeLastResult;
  }

  function refreshPlane(offset) {
    if (Number.isInteger(offset) && offset >= 0) { desiredRosterOffset = offset; }
    controlPlaneReady = false;
    haltAuthorityReady = false;
    updateRuntimeControls();
    setMark("partial", "Checking");
    document.getElementById("acp-health-title").textContent =
      "Checking your agents…";
    document.getElementById("acp-health-detail").textContent =
      "Actions are unavailable until Second Shift has confirmed the current state. Refresh the page to see the latest.";
    planeRequested += 1;
    if (!planeRefreshPromise) {
      planeRefreshPromise = drainPlaneRefreshes().finally(function () {
        planeRefreshPromise = null;
      });
    }
    return planeRefreshPromise;
  }

  async function refreshStatus() {
    // Wait out any older snapshot before requesting a post-action read. An
    // already-finishing refresh must not satisfy this result with old data.
    if (planeRefreshPromise) { await planeRefreshPromise.catch(function () {}); }
    return refreshPlane(rosterOffset);
  }

  function refreshRoster(offset) {
    return refreshPlane(offset);
  }

  function refresh() {
    return refreshPlane(rosterOffset);
  }

  function observedHaltState(payload) {
    if (!haltPayloadComplete(payload)) { return "unknown"; }
    if (haltScope === "cluster" && payload.active !== payload.cluster_halt) {
      return "partial";
    }
    return payload.active ? "armed" : "clear";
  }

  async function changeHalt(expectedActive, reason, ticket) {
    if (!haltAuthorityReady) {
      throw fail("Second Shift could not confirm the emergency stop's current state, so nothing was sent. Refresh and try again.");
    }
    var requestConfirmed = false;
    var requestStatus = null;
    var needsFreshSignIn = false;
    var auditReceipt = "unknown";
    try {
      await requestAt("/api/v1/halt", expectedActive
        ? { method: "POST", body: JSON.stringify({ reason: reason }) }
        : { method: "DELETE" }, function (response) {
        requestStatus = response.status;
        needsFreshSignIn = requestStatus === 403 && Boolean(response.headers.get("X-Reauthenticate"));
        // An error can still carry the audit of a failed or partial attempt.
        // Capture only this response's receipt, even if its body is unreadable.
        var written = response.headers.get("X-Second-Shift-Audit-Written");
        if (written === "true") { auditReceipt = "written"; }
        else if (written === "false") { auditReceipt = "not_written"; }
      });
      requestConfirmed = true;
    } catch (_error) {
      // The request can change work even if its reply fails. Never resend it.
    }

    var current = "unknown";
    try {
      current = observedHaltState((await refreshStatus()).halt);
    } catch (_error) {
      // A failed status check does not discard any receipt we received.
    }
    var stateText = {
      armed: "The latest check shows the emergency stop is currently on.",
      clear: "The latest check shows the emergency stop is currently off.",
      partial: "The emergency stop is not confirmed everywhere.",
      unknown: "Second Shift could not check the current emergency stop state."
    }[current];
    var receiptText = {
      written: "Audit recorded the result of this request in the installation-wide trail.",
      not_written: "The installation-wide audit record was not written for this request.",
      unknown: "Second Shift could not confirm whether this request has an installation-wide audit record."
    }[auditReceipt];
    var expectedState = expectedActive ? "armed" : "clear";
    var message = stateText + " " + receiptText;
    if (needsFreshSignIn) {
      message += " Sign in again with your second factor before reviewing another change.";
    } else if (requestStatus === 401 || requestStatus === 403) {
      message += " Sign in again or check your permission before reviewing another change.";
    } else if (!requestConfirmed) {
      message += " The requested change was not confirmed. Check the current state before reviewing another change.";
    } else if (current !== expectedState || auditReceipt !== "written") {
      message += " Check the current state before reviewing another change.";
    }
    show(message, {current_stop_state: current, audit_receipt: auditReceipt, request_status: requestStatus}, ticket);
    return requestConfirmed && current === expectedState;
  }

  document.getElementById("acp-refresh").addEventListener("click", function (event) {
    runGuarded(event.currentTarget, false, function () {
      return withBusy(event.currentTarget, refresh);
    }, false);
  });

  document.getElementById("acp-load-roster").addEventListener("click", function (event) {
    runGuarded(event.currentTarget, false, function () {
      return withBusy(event.currentTarget, function () { return refreshRoster(rosterOffset); });
    }, false);
  });

  rosterPrevious.addEventListener("click", function (event) {
    runGuarded(event.currentTarget, false, function () {
      var previousOffset = Math.max(0, rosterOffset - rosterLimit);
      return withBusy(event.currentTarget, function () { return refreshRoster(previousOffset); });
    }, false);
  });

  rosterNext.addEventListener("click", function (event) {
    runGuarded(event.currentTarget, false, function () {
      if (rosterNextOffset === null) { return null; }
      return withBusy(event.currentTarget, function () { return refreshRoster(rosterNextOffset); });
    }, false);
  });

  if (fleetForm && fleetReview && fleetApply) {
    ["input", "change"].forEach(function (eventName) {
      fleetForm.addEventListener(eventName, function () {
        fleetFormVersion += 1;
        if (fleetSelection) {
          invalidateFleetSelection("Fleet inputs changed; review a new exact selection.");
        }
      });
    });
    if (typeof window.addEventListener === "function") {
      window.addEventListener("second-shift:context-changed", function () {
        fleetContextChanged = true;
        if (fleetVerb && isReviewedFleetVerb(fleetVerb.value)) {
          invalidateFleetSelection("Your access or workspace changed. Reopen Agent controls to review this group again.");
          showChangedFleetContext();
        }
        if (reviewedFleetDialog && reviewedFleetDialog.open) {
          reviewedFleetDialog.dispatchEvent(new Event("cancel", {cancelable: true}));
        }
      });
    }
    fleetReview.addEventListener("click", function (event) {
      var button = event.currentTarget;
      runGuarded(button, false, function (ticket) {
        return withBusy(button, function () { return reviewFleetSelection(ticket); });
      }, true);
    });
    fleetApply.addEventListener("click", function (event) {
      var button = event.currentTarget;
      runGuarded(button, true, function (ticket) {
        return withBusy(button, function () { return applyFleetAction(ticket); });
      }, true);
    });
  }

  if (canAudit && timeboxCheck && timeboxStatus && timeboxTable && timeboxRows) {
    updateTimeboxButtons();
    timeboxCheck.addEventListener("click", function () { return checkTimeboxSchedules(); });
    if (canAdmin && timeboxSweep) {
      timeboxSweep.addEventListener("click", function () { return runGuarded(timeboxSweep, true, runDueTimeboxes, false); });
    }
  }

  document.getElementById("acp-verb-form").addEventListener("submit", function (event) {
    event.preventDefault();
    var formElement = event.currentTarget;
    var submitter = event.submitter;
    var form = new FormData(formElement);
    var verb = String(form.get("verb") || "");
    runGuarded(formElement, verb !== "ledger", async function (ticket) {
      var principal = checkPrincipal(form.get("principal"));
      var reason = String(form.get("reason") || "").trim();
      if (verb === "ledger") {
        if (!canAudit) { throw fail("You need auditor access to see history."); }
        return withBusy(submitter, function () { return ledger(principal, ticket); });
      }
      var canApplyVerb =
        ((verb === "suspend" || verb === "resume") && canOperate) ||
        ((verb === "contain" || verb === "release") && canAdmin);
      if (!canApplyVerb) {
        throw fail("Your role cannot use this action.");
      }
      if (verb === "suspend" || verb === "contain") {
        if (!reason) { throw fail("Give a reason to " + VERB_LABELS[verb].toLowerCase() + "."); }
        if (reason.length > 500) { throw fail("Keep the reason under 500 characters."); }
      }
      if (requiresIsolationReview(verb, principal)) {
        return withBusy(submitter, function () { return reviewOutsideIsolation(verb, principal, reason, ticket); });
      }
      var target = isOutsideIsolation(verb, principal) ? outsideAgentName(principal) : nameOf(principal);
      if (!(await confirmAction(
        VERB_LABELS[verb] + " " + target + "?",
        VERB_LABELS[verb]
      ))) { return null; }
      return withBusy(submitter, function () {
        return mutatePrincipal(verb, principal,
          verb === "suspend" || verb === "contain" ? reason : undefined,
          ticket);
      });
    }, true);
  });

  verbSelect.addEventListener("change", updateVerbSubmit);
  verbPrincipal.addEventListener("change", updateVerbSubmit);

  document.getElementById("acp-attenuate-form").addEventListener("submit", function (event) {
    event.preventDefault();
    var formElement = event.currentTarget;
    var submitter = event.submitter;
    var form = new FormData(formElement);
    runGuarded(formElement, true, async function (ticket) {
      if (!canOperate) { throw fail("Your role cannot limit agents. Ask an operator or administrator."); }
      var principal = checkPrincipal(form.get("principal"));
      var body = { deny_tools: [] };
      if (denyTools) {
        Array.prototype.forEach.call(
          denyTools.querySelectorAll("input[type=checkbox]:checked"),
          function (box) { body.deny_tools.push(box.value); }
        );
      } else {
        String(form.get("deny_tools") || "").split(",").forEach(function (tool) {
          var name = tool.trim();
          if (name) { body.deny_tools.push(name); }
        });
      }
      if (body.deny_tools.length > 64) {
        throw fail("Block at most 64 tools at a time.");
      }
      if (body.deny_tools.some(function (name) { return !toolPattern.test(name); })) {
        throw fail("One of the chosen tools could not be used. Reload the list and choose again.");
      }
      var risk = String(form.get("max_risk") || "");
      if (risk) {
        if (!["low", "medium", "high"].includes(risk)) {
          throw fail("Choose Low, Medium or High for the risk limit.");
        }
        body.max_risk = risk;
      }
      var dollars = String(form.get("max_dollars") || "").trim();
      if (dollars) {
        body.max_dollars = Number(dollars);
        if (!Number.isFinite(body.max_dollars) || body.max_dollars <= 0 ||
            body.max_dollars > 1000000) {
          throw fail("Enter a spending limit between $0.01 and $1,000,000.");
        }
      }
      var wall = String(form.get("max_wall_seconds") || "").trim();
      if (wall) {
        body.max_wall_seconds = Number(wall);
        if (!Number.isFinite(body.max_wall_seconds) || body.max_wall_seconds <= 0 ||
            body.max_wall_seconds > 31536000) {
          throw fail("Choose a time limit from the list.");
        }
      }
      if (!body.deny_tools.length && body.max_risk === undefined &&
          body.max_dollars === undefined && body.max_wall_seconds === undefined) {
        throw fail("Choose at least one limit to apply.");
      }
      if (!(await confirmAction(
        "Apply these limits to " + nameOf(principal) + "? Limits can only be tightened here, never loosened.",
        "Apply limits"
      ))) { return null; }
      return withBusy(submitter, async function () {
        if (!controlPlaneReady) {
          throw fail("Second Shift has not confirmed the current state of your agents yet, so nothing was sent. Refresh and try again.");
        }
        var result = null;
        var requestError = null;
        try {
          body.principal = principal;
          result = await request("/principals/attenuate", {
            method: "POST", body: JSON.stringify(body)
          });
        } catch (error) {
          requestError = error;
        }
        var refreshed = await refresh();
        if (requestError) {
          showError(requestError, refreshed.planeOk
            ? "The limits did not go through. The list has been refreshed"
            : "The limits did not go through, and the list could not be refreshed", ticket);
          return null;
        }
        show((result.ok ? "Done: limits applied to " : "Not done: limits for ") + nameOf(principal) +
          (refreshed.planeOk ? "" : ". The list could not be refreshed, so check it before relying on this"), result, ticket);
        return result;
      });
    }, true);
  });

  document.getElementById("acp-halt-form").addEventListener("submit", function (event) {
    event.preventDefault();
    var formElement = event.currentTarget;
    var submitter = event.submitter;
    var form = new FormData(formElement);
    runGuarded(formElement, true, async function (ticket) {
      if (!canHalt) { throw fail("Your role cannot use the emergency stop."); }
      var reason = String(form.get("reason") || "").trim();
      if (!reason) { throw fail("Give a reason for stopping all agents."); }
      if (reason.length > 200) { throw fail("Keep the reason under 200 characters."); }
      if (!(await confirmAction(
        (haltScope === "cluster" ? "Stop every agent on every Second Shift server now?"
          : "Stop every agent on this Second Shift server now?") +
          " Work in progress stops before its next step.",
        "Stop all agents"
      ))) { return null; }
      return withBusy(submitter, function () { return changeHalt(true, reason, ticket); });
    }, true);
  });

  document.getElementById("acp-clear-halt").addEventListener("click", function (event) {
    var button = event.currentTarget;
    runGuarded(button, true, async function (ticket) {
      if (!canHalt) { throw fail("Your role cannot use the emergency stop."); }
      if (!(await confirmAction(
        "Turn off the emergency stop? Agents can start working again straight away.",
        "Resume all work"
      ))) { return null; }
      return withBusy(button, function () { return changeHalt(false, undefined, ticket); });
    }, true);
  });

  refresh().catch(function (error) {
    controlPlaneReady = false;
    haltAuthorityReady = false;
    updateRuntimeControls();
    setMark("failed", "Unavailable");
    document.getElementById("acp-health-title").textContent =
      "Couldn't check your agents";
    document.getElementById("acp-health-detail").textContent = boundedError(error);
  });
})();
