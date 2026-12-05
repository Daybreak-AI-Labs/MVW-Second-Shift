(function () {
  function slug(text) {
    return String(text || "").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 64);
  }
  var nameIn = document.getElementById("xa-name"), idIn = document.getElementById("xa-id");
  // Re-adding an agent that already exists keeps its spending period unless
  // the person picks one; a new agent starts per month.
  var periodIn = document.getElementById("xa-budget-period"), periodPicked = false;
  if (periodIn) periodIn.addEventListener("change", function () { periodPicked = true; });
  function existingAgent(id) {
    return setup.ids.includes(id);
  }
  function availableId(label, used) {
    var base = slug(label) || "agent";
    var id = base;
    for (var number = 2; used.has(id); number++) {
      var suffix = "-" + number;
      id = base.slice(0, 64 - suffix.length).replace(/-+$/, "") + suffix;
    }
    return id;
  }
  if (nameIn) nameIn.addEventListener("input", function () {
    idIn.value = chosen ? availableId(nameIn.value, new Set(setup.ids)) : slug(nameIn.value);
    if (!periodIn || periodPicked) return;
    var keep = existingAgent(idIn.value);
    periodIn.options[0].hidden = !keep;
    periodIn.value = keep ? "" : "monthly";
  });
  // Allowed actions: one row per action with your risk rating.
  var rows = document.getElementById("xa-tools"), n = 0;
  function addRow() {
    var i = ++n, row = document.createElement("div");
    row.className = "xa-tool-row"; row.style.cssText = "display:flex; gap: var(--space-2); margin-bottom: var(--space-2); flex-wrap: wrap;";
    var toolSel = document.createElement("input"); toolSel.className = "input"; toolSel.setAttribute("aria-label", "Action " + i);
    toolSel.dataset.role = "tool"; toolSel.maxLength = 128; toolSel.placeholder = "The action’s name on its platform";
    toolSel.style.cssText = "flex: 2 1 16rem; width: auto;";
    var riskSel = document.createElement("select"); riskSel.className = "select"; riskSel.setAttribute("aria-label", "Your risk rating for action " + i);
    riskSel.dataset.role = "risk"; riskSel.style.cssText = "flex: 1 1 12rem; width: auto;";
    [["", "Use the agent’s own rating"], ["low", "Low risk"], ["medium", "Medium risk"], ["high", "High risk"]].forEach(function (x) {
      var o = document.createElement("option"); o.value = x[0]; o.textContent = x[1]; riskSel.appendChild(o);
    });
    var rm = document.createElement("button"); rm.type = "button"; rm.className = "btn btn--ghost"; rm.textContent = "Remove";
    rm.setAttribute("aria-label", "Remove action " + i);
    rm.addEventListener("click", function () { row.remove(); });
    row.appendChild(toolSel); row.appendChild(riskSel); row.appendChild(rm); rows.appendChild(row);
  }
  var addTool = document.getElementById("xa-tools-add");
  if (addTool) addTool.addEventListener("click", addRow);
  function fields(form) {
    var f = new FormData(form);
    var num = function (k) { var v = String(f.get(k) || "").trim(); return v === "" ? null : Number(v); };
    var allow = [];
    (rows ? rows.querySelectorAll(".xa-tool-row") : []).forEach(function (row) {
      var t = row.querySelector('[data-role="tool"]').value.trim(), risk = row.querySelector('[data-role="risk"]').value;
      if (t) allow.push(risk ? t + ":" + risk : t);
    });
    var body = {
      id: String(f.get("id") || "").trim().toLowerCase() || slug(f.get("display_name")),
      platform: String(f.get("platform") || "custom"),
      description: String(f.get("description") || "").trim() || String(f.get("display_name") || "").trim(),
      owner: String(f.get("owner") || "").trim(),
      owner_object_id: String(f.get("owner_object_id") || ""),
      department: String(f.get("department") || "").trim(),
      max_risk: String(f.get("max_risk") || "") || null,
      approval_at: String(f.get("approval_at") ?? ""),
      allow_tools: allow,
      external_ref: String(f.get("external_ref") || "").trim() || null,
      max_dollars: num("max_dollars"),
      expires_days: num("expires_days"),
      budget_period: String(f.get("budget_period") || "") || null,
    };
    if (chosen) {
      body.platform = chosen.platform;
      body.external_ref = chosen.external_ref;
      body.discovery_revision = chosen.discovery_revision;
    }
    return body;
  }
  var form = document.getElementById("xa-add");
  // Owner picker: only on the page when the Entra directory is on. Typing an email still works.
  var ownerIn = document.getElementById("xa-owner"), ownerList = document.getElementById("xa-owner-list");
  var ownerOid = document.getElementById("xa-owner-oid"), ownerNote = document.getElementById("xa-owner-note");
  var resetOwnerResults = function () {};
  if (ownerIn && ownerList && ownerOid) {
    var ownerTimer = null, ownerSeq = 0;
    var closeList = function () { ownerList.hidden = true; ownerList.textContent = ""; ownerIn.setAttribute("aria-expanded", "false"); };
    var say = function (text) { if (ownerNote) ownerNote.textContent = text; };
    resetOwnerResults = function () { clearTimeout(ownerTimer); ++ownerSeq; closeList(); };
    ownerList.addEventListener("keydown", function (event) {
      var options = Array.from(ownerList.querySelectorAll("button"));
      if (event.key === "Escape") { closeList(); ownerIn.focus(); }
      if (event.key === "ArrowDown" || event.key === "ArrowUp") {
        event.preventDefault();
        var offset = event.key === "ArrowDown" ? 1 : -1;
        options[(options.indexOf(document.activeElement) + offset + options.length) % options.length]?.focus();
      }
    });
    ownerIn.addEventListener("keydown", function (event) {
      if (event.key === "Escape") { clearTimeout(ownerTimer); ++ownerSeq; closeList(); }
      if (event.key === "ArrowDown" && !ownerList.hidden) {
        event.preventDefault(); ownerList.querySelector("button")?.focus();
      }
    });
    ownerIn.addEventListener("input", function () {
      ownerOid.value = "";  // typing again drops a person chosen before
      clearTimeout(ownerTimer);
      var mine = ++ownerSeq;
      var text = ownerIn.value.trim();
      if (text.length < 2) { closeList(); return; }
      ownerTimer = setTimeout(async function () {
        try {
          var out = await window.mvFetchJSON("/api/v1/directory/people?q=" + encodeURIComponent(text), {}, "search your directory");
          if (mine !== ownerSeq) return;
          ownerList.textContent = "";
          (out.people || []).forEach(function (p) {
            var li = document.createElement("li"), b = document.createElement("button");
            b.type = "button"; b.className = "btn btn--ghost"; b.setAttribute("role", "option");
            b.textContent = p.display_name + " (" + p.email + ")" + (p.job_title ? ", " + p.job_title : "");
            b.addEventListener("click", function () {
              ownerIn.value = p.email; ownerOid.value = p.object_id; closeList();
              say("Owner chosen: " + p.display_name + ".");
            });
            li.appendChild(b); ownerList.appendChild(li);
          });
          ownerList.hidden = !ownerList.children.length;
          ownerIn.setAttribute("aria-expanded", ownerList.hidden ? "false" : "true");
          say(ownerList.children.length ? "Choose a person from the list, or keep typing." : "Nobody found. You can type an email instead.");
        } catch (e) {
          if (mine !== ownerSeq) return;
          closeList(); say("The people search is not available right now. Type the owner's email instead.");
        }
      }, 300);
    });
  }
  document.addEventListener("change", function (event) {
    if (event.target.matches("#xa-filters select")) event.target.form.submit();
  });
  if (!form) return;

  function byId(id) { return document.getElementById(id); }
  function discoveryRevision(value) { return typeof value === "string" && /^[0-9a-f]{64}$/.test(value); }
  var setup = JSON.parse(byId("xa-enrollment-data").textContent);
  setup.found = setup.found.filter(function (entry) {
    return discoveryRevision(entry.discovery_revision);
  });
  var starters = JSON.parse(byId("xa-starters").textContent);
  var starterIn = byId("xa-starter");
  var f = form.elements, heading = byId("xa-step-heading"), status = byId("xa-enrollment-status");
  var back = byId("xa-back"), next = byId("xa-next"), submit = byId("xa-submit");
  var result = byId("xa-enrollment-result"), controls = byId("xa-add-controls");
  var search = byId("xa-found-search"), foundList = byId("xa-found-list");
  var bulkRules = byId("xa-bulk-rules"), bulkList = byId("xa-bulk-list");
  var recovery = byId("xa-enrollment-recovery"), recoveryStatus = byId("xa-enrollment-recovery-status");
  var checkEnrollment = byId("xa-enrollment-check"), refreshEnrollment = byId("xa-enrollment-refresh");
  var recoveryChoice = byId("xa-enrollment-recovery-choice"), recoverySelect = byId("xa-enrollment-recovery-select");
  var headings = {
    platform: "Where does it run?", agent: "Which agent?", rules: "How careful should Second Shift be?",
    owner: "Who answers for it?", advanced: "Set the limits", review: "Check and add", bulk: "Add all found agents",
  };
  var steps = ["platform", "agent", "rules", "owner", "review"];
  var step = "platform", chosen = null, manual = false, advanced = false, busy = false;
  var reviewed = null, bulkPlan = [], discoveryNeedsReload = false, manualNeedsReload = false;
  var editNeedsReload = false;
  var invalidated = false;
  var pendingMessage = "The enrollment is still waiting for its records to save. Check again before adding it.";
  var receiptKey = typeof setup.receipt_scope === "string" && setup.receipt_scope
    ? "second-shift.enrollment-receipt:" + setup.receipt_scope : "";
  var savedEnrollments = Array.isArray(setup.pending_enrollments)
    ? setup.pending_enrollments.filter(function (entry) { return validReceiptReference(entry) && entry.status === "pending"; })
    : [];
  var pendingEnrollment = restorePendingEnrollment();

  function validReceiptReference(value, stored = false) {
    return value && typeof value.id === "string" && /^[a-z0-9][a-z0-9._-]{0,63}$/.test(value.id) &&
      Array.from(f.platform.options).some(function (choice) { return choice.value === value.platform; }) &&
      ["manual", "discovery"].includes(receiptMode(value)) &&
      (validExternalRef(value.external_ref) || (receiptMode(value) === "manual" &&
        (value.external_ref === "" || (stored && value.external_ref === undefined)))) &&
      typeof value.enrollment_id === "string" && /^[0-9a-f]{32}$/.test(value.enrollment_id);
  }

  function receiptMode(value) { return value.enrollment_mode === undefined ? "discovery" : value.enrollment_mode; }

  function validExternalRef(value) {
    return typeof value === "string" && /^[a-z][a-z0-9_]{0,39}:[^\p{White_Space}\x00-\x1f\x7f]{1,250}$/u.test(value);
  }

  function readPendingEnrollment() {
    if (!receiptKey) return null;
    try {
      var saved = sessionStorage.getItem(receiptKey);
      var reference = saved && saved.length <= 1024 ? JSON.parse(saved) : null;
      return validReceiptReference(reference, true) ? reference : null;
    } catch (_) { return null; }
  }

  function restorePendingEnrollment(current = null) {
    var stored = readPendingEnrollment();
    if (!stored || sameReceiptIdentity(current, stored)) return current;
    if (stored.external_ref !== undefined) return stored;
    return savedEnrollments.find(function (entry) { return sameReceiptIdentity(entry, stored); }) || stored;
  }

  function rememberEnrollment(reference) {
    pendingEnrollment = reference;
    if (!receiptKey) return;
    try {
      var saved = {
        id: reference.id, platform: reference.platform,
        enrollment_id: reference.enrollment_id, enrollment_mode: reference.enrollment_mode,
      };
      // A manually entered link has not passed the server's secret screening.
      if (receiptMode(reference) !== "manual") saved.external_ref = reference.external_ref;
      sessionStorage.setItem(receiptKey, JSON.stringify(saved));
    } catch (_) { /* The reference is still available on this page. */ }
  }

  function removePendingEnrollment(reference) {
    pendingEnrollment = null;
    try {
      var saved = readPendingEnrollment();
      if (saved && saved.enrollment_id === reference.enrollment_id) sessionStorage.removeItem(receiptKey);
    } catch (_) { /* Storage may have become unavailable. */ }
    savedEnrollments = savedEnrollments.filter(function (saved) {
      return saved.enrollment_id !== reference.enrollment_id;
    });
  }

  function receiptLabel(reference) {
    var platform = Array.from(f.platform.options).find(function (choice) { return choice.value === reference.platform; });
    return reference.id + " · " + (reference.external_ref || platform.textContent);
  }

  function syncRecovery() {
    var canChoose = !pendingEnrollment && !!savedEnrollments.length;
    controls.disabled = busy || invalidated || !!pendingEnrollment || canChoose;
    recovery.hidden = invalidated || !(pendingEnrollment || canChoose || !refreshEnrollment.hidden);
    recoveryChoice.hidden = !canChoose;
    checkEnrollment.hidden = !(pendingEnrollment || canChoose);
    checkEnrollment.disabled = busy || (!pendingEnrollment && !recoverySelect.value);
    recoverySelect.disabled = busy;
  }

  function showSavedEnrollments() {
    recoverySelect.replaceChildren(new Option("Choose a saved enrollment", ""));
    savedEnrollments.forEach(function (entry) {
      recoverySelect.add(new Option(receiptLabel(entry), entry.enrollment_id));
    });
    if (savedEnrollments.length === 1) recoverySelect.value = savedEnrollments[0].enrollment_id;
    if (pendingEnrollment) {
      recoveryStatus.textContent = receiptLabel(pendingEnrollment) + ". Check the result of the previous enrollment.";
    } else if (savedEnrollments.length) {
      recoveryStatus.textContent = "One or more enrollments are waiting for a check.";
    }
    syncRecovery();
  }

  function invalidate() {
    invalidated = true;
    if (reviewed && reviewed.edit) byId("xa-review").replaceChildren();
    reviewed = null;
    result.replaceChildren();
    result.hidden = true;
    recoveryStatus.textContent = "";
    recoverySelect.replaceChildren();
    status.textContent = "Your access or workspace changed. Reopen Outside agents to continue.";
    syncRecovery();
  }

  document.addEventListener("second-shift:authority-changed", invalidate);
  recoverySelect.addEventListener("change", syncRecovery);
  refreshEnrollment.addEventListener("click", function () { window.location.reload(); });
  window.addEventListener("pageshow", function (event) {
    if (!event.persisted || invalidated || busy) return;
    pendingEnrollment = restorePendingEnrollment(pendingEnrollment);
    showSavedEnrollments();
  });

  function show(to, focus = true) {
    step = to;
    reviewed = null;
    form.querySelectorAll("[data-xa-stage]").forEach(function (stage) { stage.hidden = stage.dataset.xaStage !== to; });
    form.querySelector('[data-xa-fields="agent"]').hidden = to !== "advanced" && !(to === "agent" && (manual || chosen));
    form.querySelector('[data-xa-fields="owner"]').hidden = !["owner", "advanced"].includes(to);
    form.querySelector('[data-xa-fields="limits"]').hidden = to !== "advanced";
    form.querySelector("[data-xa-advanced-platform]").hidden = to !== "advanced";
    heading.textContent = headings[to];
    var index = to === "advanced" ? 2 : steps.indexOf(to);
    byId("xa-step-number").textContent = index < 0 ? "" : "Step " + (index + 1) + " of " + steps.length;
    back.hidden = to === "platform";
    next.hidden = !["agent", "owner", "advanced"].includes(to) || (to === "agent" && !manual && !chosen);
    submit.hidden = !["review", "bulk"].includes(to);
    submit.textContent = to === "bulk" ? "Add all found agents" : "Add agent";
    submit.disabled = to === "bulk" && (discoveryNeedsReload || !bulkRules.value || !bulkPlan.length);
    var bulkStart = form.querySelector("[data-xa-start-bulk]");
    if (bulkStart) bulkStart.hidden = !setup.found.length;
    status.textContent = "";
    if (to === "review") review();
    if (focus) heading.focus();
  }

  function choose(entry) {
    resetOwnerResults();
    chosen = entry;
    manual = !entry;
    f.display_name.value = entry ? entry.name : "";
    f.id.value = entry ? availableId(entry.name, new Set(setup.ids)) : "";
    f.platform.disabled = !!entry;
    f.description.value = entry ? entry.description : "";
    f.external_ref.value = entry ? entry.external_ref : "";
    f.external_ref.readOnly = !!entry;
    f.owner.value = entry ? entry.owner : "";
    f.owner_object_id.value = "";
    f.department.value = "";
  }

  function foundAgents() {
    return setup.found.filter(function (item) { return item.platform === f.platform.value; });
  }

  function listFound() {
    var available = foundAgents();
    var query = search.value.trim().toLowerCase();
    byId("xa-found").hidden = !available.length;
    byId("xa-check-hint").hidden = available.length > 0 || setup.checks.includes(f.platform.value) ||
      !["foundry", "copilot", "servicenow", "workday"].includes(f.platform.value);
    foundList.replaceChildren();
    var matches = available.filter(function (agent) {
      return (agent.name + " " + agent.external_ref + " " + agent.description).toLowerCase().includes(query);
    });
    matches.forEach(function (agent) {
      var li = document.createElement("li"), button = document.createElement("button");
      button.type = "button";
      button.className = "btn xa-enrollment__choice";
      button.textContent = agent.name;
      if (available.some(function (other) { return other !== agent && other.name === agent.name; })) {
        button.textContent += " · " + agent.external_ref;
      }
      button.setAttribute("aria-pressed", String(chosen === agent));
      button.addEventListener("click", function () {
        choose(agent); show("agent", false); listFound(); f.display_name.focus();
      });
      li.append(button);
      foundList.append(li);
    });
    byId("xa-found-status").textContent = matches.length ? matches.length + " found." : "No agents match your search.";
  }

  function platform(value, entry = null) {
    if (entry || value !== f.platform.value || (!chosen && !manual)) {
      f.platform.value = value;
      choose(entry);
      manual = !entry && !foundAgents().length;
    }
    search.value = "";
    listFound();
    show("agent");
  }

  function applyStarter() {
    var starter = starters[starterIn.value];
    if (!starter) return;
    var values = starter.values;
    f.max_risk.value = values.max_risk || "";
    f.approval_at.value = values.approval_at || "";
    f.max_dollars.value = values.max_dollars ?? "";
    f.budget_period.value = values.budget_period || "monthly";
    periodPicked = true;
    f.expires_days.value = values.expires_days ?? "";
    byId("xa-starter-note").textContent = starter.summary;
  }

  function agentValid() {
    f.display_name.setCustomValidity(chosen || slug(f.display_name.value) ? "" : "Enter a name with a letter or number from A to Z or 0 to 9.");
    return f.display_name.reportValidity();
  }

  function ownerValid() {
    var email = f.owner.value.trim();
    f.owner.setCustomValidity(!email || /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email) ? "" : "Enter the owner's email address.");
    return f.owner.reportValidity();
  }

  function addDetail(list, name, value) {
    var label = document.createElement("dt"), detail = document.createElement("dd");
    label.textContent = name; detail.textContent = value;
    list.append(label, detail);
  }

  function review() {
    var body = fields(form);
    var label = f.display_name.value.trim();
    var exists = existingAgent(body.id);
    var edit = exists && !body.discovery_revision;
    body.starter = starterIn.value || null;
    if (!body.discovery_revision && !exists) {
      body.enrollment_mode = "manual";
      body.external_ref = body.external_ref || "";
    }
    reviewed = {body: body, label: label, edit: edit, platform: f.platform.selectedOptions[0].textContent};
    renderReview(reviewed);
    if (edit) {
      submit.disabled = true;
      submit.textContent = "Update agent";
      heading.textContent = "Review changes";
      if (editNeedsReload) status.textContent = "Refresh Outside agents and review this agent again.";
      else return reviewEnrollmentEdit(reviewed);
    } else if (body.discovery_revision && (!receiptKey || discoveryNeedsReload || exists)) {
      submit.disabled = true;
      status.textContent = "Refresh Outside agents to review this discovery and choose an available agent ID.";
    } else if (body.enrollment_mode === "manual") {
      if (!receiptKey || manualNeedsReload) {
        submit.disabled = true;
        status.textContent = "Refresh Outside agents before reviewing this agent again.";
      } else if (body.external_ref && !validExternalRef(body.external_ref)) {
        submit.disabled = true;
        status.textContent = "Enter a platform reference like foundry:quote-agent, or leave it blank.";
      }
    }
  }

  function renderReview(value, current) {
    var body = value.body, list = byId("xa-review");
    list.replaceChildren();
    addDetail(list, "Name", value.label);
    addDetail(list, "Agent ID", body.id);
    if (current) addDetail(list, "Current platform", current.platform);
    addDetail(list, value.edit ? "Proposed platform" : "Platform", value.platform);
    if (value.edit) {
      if (current) {
        addDetail(list, "Current platform record", current.external_ref || "No platform record");
        addDetail(list, "Proposed platform record", value.expectedRef || "No platform record");
      } else if (body.external_ref) addDetail(list, "Proposed platform record", body.external_ref);
    }
    addDetail(list, "What it does", body.description);
    addDetail(list, "Owner", body.owner || "No owner entered");
    addDetail(list, "Department", body.department || "No department entered");
    if (!value.edit && body.external_ref) addDetail(list, "Platform record", body.external_ref);
    addDetail(list, "Riskiest action", body.max_risk || "No limit set here");
    addDetail(list, "Approval", body.approval_at ? body.approval_at + " risk or higher" : "As your organisation decides");
    addDetail(list, "Spending limit", body.max_dollars == null ? "No limit set here" :
      "$" + body.max_dollars.toFixed(2) + (body.budget_period === "total" ? " total" : " per month"));
    addDetail(list, "Access keys expire", body.expires_days == null ? "No expiry set here" : "After " + body.expires_days + " days");
    if (body.allow_tools.length) addDetail(list, "Allowed actions", body.allow_tools.join(", "));
  }

  function editRevision(value) { return typeof value === "string" && /^[0-9a-f]{64}$/.test(value); }

  async function reviewEnrollmentEdit(value) {
    function currentReview() { return !invalidated && step === "review" && reviewed === value; }
    function invalidateReview() { if (currentReview()) invalidate(); }
    status.textContent = "Checking the current enrollment…";
    try {
      var answer = await window.mvFetchJSON("/api/v1/external-agents/" + encodeURIComponent(value.body.id) + "/enrollment-edit",
        {cache: "no-store", timeout: 10000, onAccess: invalidateReview, onContextChange: invalidateReview},
        "check the current enrollment");
      if (!currentReview()) return;
      var platform = answer && Array.from(f.platform.options).find(function (choice) { return choice.value === answer.platform; });
      if (!answer || answer.id !== value.body.id || !platform || !editRevision(answer.enrollment_edit_revision) ||
          (answer.external_ref !== "" && !validExternalRef(answer.external_ref))) {
        throw new Error("Unverified enrollment edit");
      }
      value.expectedRef = value.body.external_ref ?? answer.external_ref;
      renderReview(value, {platform: platform.textContent, external_ref: answer.external_ref});
      value.body.enrollment_edit_revision = answer.enrollment_edit_revision;
      submit.disabled = false;
      status.textContent = "";
    } catch (error) {
      if (!currentReview()) return;
      if (error.status === 404 || error.status === 409) editFailure(error);
      else status.textContent = "Second Shift could not check the current enrollment. Go back and review this agent again.";
    }
  }

  function editFailure(error) {
    submit.disabled = true;
    if ([400, 422].includes(error.status) && knownRefusal(error)) {
      status.textContent = "Check the agent details and review the changes again.";
      return;
    }
    editNeedsReload = true;
    refreshEnrollment.hidden = false;
    status.textContent = error.status === 404 || error.status === 409
      ? "This enrollment changed. Refresh Outside agents and review it again."
      : "Second Shift could not confirm the update. Refresh Outside agents and review it again.";
    syncRecovery();
  }

  async function enroll(body, expectedEditRef) {
    var manualEnrollment = body.enrollment_mode === "manual";
    if (!manualEnrollment && !Object.prototype.hasOwnProperty.call(body, "discovery_revision")) {
      if (!editRevision(body.enrollment_edit_revision) || typeof expectedEditRef !== "string") {
        throw new Error("Unverified enrollment edit");
      }
      var saved = await window.mvFetchJSON("/api/v1/external-agents", postOptions(body), "update the agent");
      if (invalidated) return null;
      if (!saved || saved.id !== body.id || saved.platform !== body.platform || saved.external_ref !== expectedEditRef) {
        throw new Error("Unverified enrollment update");
      }
      return saved;
    }
    if (!receiptKey || (!manualEnrollment && !discoveryRevision(body.discovery_revision))) {
      throw new Error("Unverified enrollment review");
    }
    var bytes = window.crypto.getRandomValues(new Uint8Array(16));
    var id = Array.from(bytes, function (byte) { return byte.toString(16).padStart(2, "0"); }).join("");
    var reference = {
      id: body.id, platform: body.platform, external_ref: body.external_ref,
      enrollment_id: id, enrollment_mode: body.enrollment_mode,
    };
    if (!validReceiptReference(reference)) throw new Error("Unverified enrollment review");
    rememberEnrollment(reference);
    refreshEnrollment.hidden = true;
    receiptStatus(reference, "Saving the enrollment…");
    try {
      var agent = await window.mvFetchJSON("/api/v1/external-agents",
        postOptions(Object.assign({}, body, {enrollment_id: id})),
        manualEnrollment ? "add the agent" : "add the discovered agent");
      if (invalidated) return null;
      if (!matchesReceipt(agent, reference)) throw new Error("Unverified enrollment result");
      if (agent.status === "pending") {
        receiptStatus(reference, pendingMessage);
        return null;
      }
      removePendingEnrollment(reference);
      showSavedEnrollments();
      return agent;
    } catch (error) {
      if (invalidated) return null;
      if (knownRefusal(error) && [400, 404, 409, 422].includes(error.status)) {
        removePendingEnrollment(reference);
        showSavedEnrollments();
        throw error;
      }
      receiptStatus(reference, "Second Shift could not confirm this enrollment. Check it before trying again.");
      return null;
    }
  }

  function postOptions(body) {
    return {method: "POST", body: body, cache: "no-store", timeout: 10000,
      messages: {unreadable: "Second Shift could not read the enrollment reply."},
      onAccess: invalidate, onContextChange: invalidate};
  }

  function knownRefusal(error) {
    return typeof error.detail === "string" || (error.status === 422 && Array.isArray(error.detail));
  }

  function sameReceiptIdentity(out, reference) {
    return out && out.id === reference.id && out.platform === reference.platform &&
      out.enrollment_id === reference.enrollment_id && receiptMode(out) === receiptMode(reference);
  }

  function matchesReceipt(out, reference) {
    if (!sameReceiptIdentity(out, reference) || !["complete", "pending"].includes(out.status)) return false;
    if (receiptMode(reference) === "manual" && reference.external_ref === undefined) {
      return out.external_ref === "" || validExternalRef(out.external_ref);
    }
    return out.external_ref === reference.external_ref;
  }

  function receiptStatus(reference, message) {
    recoveryStatus.textContent = receiptLabel(reference) + ". " + message;
    syncRecovery();
  }

  async function refreshRoster() {
    try {
      var page = new URL(location.href);
      page.searchParams.delete("add");
      page.searchParams.delete("connect");
      var response = await fetch(page.pathname + page.search, {cache: "no-store"});
      if (!response.ok) return;
      var roster = new DOMParser().parseFromString(await response.text(), "text/html").getElementById("xa-roster");
      if (invalidated || !roster) return;
      byId("xa-roster").replaceWith(roster);
      window.xaBindActions(roster);
    } catch (error) {
      // Enrollment has already been confirmed. Keep its result visible.
    }
  }

  function connectButton(agent, label, fromReceipt) {
    if (fromReceipt) {
      var link = document.createElement("a");
      link.className = "btn btn--ghost";
      link.textContent = "Connect " + label;
      link.href = "/external-agents?connect=" + encodeURIComponent(agent.id);
      return link;
    }
    var button = document.createElement("button");
    button.type = "button";
    button.className = "btn btn--ghost";
    button.textContent = "Connect " + label;
    button.addEventListener("click", function () {
      window.xaOpenConnect(agent.id, label, agent.platform, agent.connection_gate, true);
    });
    return button;
  }

  function added(agent, label, fromReceipt) {
    if (!existingAgent(agent.id)) setup.ids.push(agent.id);
    result.hidden = false;
    result.append(connectButton(agent, label, fromReceipt));
  }

  checkEnrollment.addEventListener("click", async function () {
    if (invalidated || busy) return;
    var reference = pendingEnrollment || savedEnrollments.find(function (entry) {
      return entry.enrollment_id === recoverySelect.value;
    });
    if (!reference) return;
    busy = true;
    rememberEnrollment(reference);
    refreshEnrollment.hidden = true;
    receiptStatus(reference, "Checking enrollment…");
    try {
      var out = await window.mvFetchJSON("/api/v1/external-agents/" + encodeURIComponent(reference.id) + "/enrollment/recover",
        postOptions({enrollment_id: reference.enrollment_id}), "check the enrollment");
      if (invalidated) return;
      if (!matchesReceipt(out, reference)) throw new Error("Unverified enrollment receipt");
      if (out.status === "pending") {
        pendingEnrollment = out;
        receiptStatus(pendingEnrollment, pendingMessage);
        return;
      }
      removePendingEnrollment(reference);
      showSavedEnrollments();
      setup.found = setup.found.filter(function (entry) { return entry.external_ref !== out.external_ref; });
      added(out, out.id, true);
      if (step === "bulk") {
        bulkPlan = bulkPlan.filter(function (planned) { return planned.entry.external_ref !== out.external_ref; });
        bulkReview();
      } else {
        choose(null);
        advanced = false;
        show("platform", false);
      }
      status.textContent = "Enrollment confirmed for " + out.id + "." +
        (step === "bulk" && bulkPlan.length ? " Review the remaining agents before adding them." : "");
      await refreshRoster();
    } catch (error) {
      if (invalidated) return;
      if (error.status === 404 && knownRefusal(error)) {
        removePendingEnrollment(reference);
        showSavedEnrollments();
        refreshEnrollment.hidden = false;
        if (receiptMode(reference) === "manual") {
          recoveryStatus.textContent = "No matching enrollment was found. Refresh Outside agents and review the agent again before adding it.";
          manualNeedsReload = true;
        } else {
          recoveryStatus.textContent = "No matching enrollment was found. Refresh Outside agents and review the platform record again before adding it.";
          discoveryNeedsReload = true;
        }
        submit.disabled = true;
      } else if (error.status === 409 && knownRefusal(error)) {
        refreshEnrollment.hidden = false;
        receiptStatus(reference, "The enrollment no longer matches the saved records. Refresh Outside agents before continuing.");
      } else {
        receiptStatus(reference, "Second Shift could not check this enrollment. Check again before trying another enrollment.");
      }
    } finally {
      busy = false;
      syncRecovery();
      if (!invalidated && document.activeElement === document.body) {
        if (!recovery.hidden && !checkEnrollment.hidden && !checkEnrollment.disabled) checkEnrollment.focus();
        else if (!refreshEnrollment.hidden) refreshEnrollment.focus();
        else if (!recoveryChoice.hidden) recoverySelect.focus();
        else heading.focus();
      }
    }
  });

  function startBulkReview() {
    var used = new Set(setup.ids);
    bulkPlan = setup.found.map(function (entry) {
      var id = availableId(entry.name, used);
      used.add(id);
      return {entry: entry, id: id};
    });
    show("bulk");
    bulkReview();
    if (!receiptKey || discoveryNeedsReload) status.textContent = "Refresh Outside agents before reviewing these discoveries again.";
  }

  function bulkReview() {
    bulkList.replaceChildren();
    bulkPlan.forEach(function (planned) {
      var entry = planned.entry;
      var item = document.createElement("li");
      item.textContent = entry.name + " · " + planned.id + " · " + entry.external_ref + (entry.owner ? " · " + entry.owner : "");
      bulkList.append(item);
    });
    submit.disabled = !receiptKey || discoveryNeedsReload || !bulkRules.value || !bulkPlan.length;
  }

  function discoveryFailure(error) {
    discoveryNeedsReload = true;
    submit.disabled = true;
    return error.status === 409
      ? "The platform record or agent ID changed. Refresh Outside agents and review it again."
      : "Second Shift could not confirm this enrollment. Refresh Outside agents and check the record before trying again.";
  }

  function manualFailure(error) {
    if (error.status === 409) {
      manualNeedsReload = true;
      submit.disabled = true;
      refreshEnrollment.hidden = false;
      recoveryStatus.textContent = "The agent ID or platform link changed. Refresh Outside agents and review the agent again.";
      return "";
    }
    return "The agent could not be added. Check its details and review it again.";
  }

  async function submitBatch() {
    var total = bulkPlan.length, saved = 0, failure = "";
    var starter = bulkRules.value;
    for (var planned of [...bulkPlan]) {
      var entry = planned.entry, agent;
      try {
        agent = await enroll({
          id: planned.id, platform: entry.platform, external_ref: entry.external_ref,
          discovery_revision: entry.discovery_revision, description: entry.description || entry.name,
          owner: entry.owner, starter: starter,
        });
      } catch (error) {
        failure = discoveryFailure(error);
        break;
      }
      if (!agent || invalidated) break;
      bulkPlan.shift();
      setup.found = setup.found.filter(function (candidate) { return candidate !== entry; });
      added(agent, entry.name);
      status.textContent = "Added " + (++saved) + " of " + total + " agents.";
    }
    bulkReview();
    if (invalidated) return;
    status.textContent = "Added " + saved + " of " + total + " agents." + (failure ? " " + failure : "");
    if (saved) await refreshRoster();
  }

  form.addEventListener("click", function (event) {
    var tile = event.target.closest("[data-xa-platform-choice]"), rule = event.target.closest("[data-xa-rule]");
    if (tile) platform(tile.dataset.xaPlatformChoice);
    if (rule) {
      starterIn.value = rule.dataset.xaRule;
      advanced = !starterIn.value;
      if (advanced) show("advanced");
      else { applyStarter(); show("owner"); }
    }
    if (event.target.closest("[data-xa-start-bulk]")) startBulkReview();
  });
  starterIn.addEventListener("change", applyStarter);
  f.platform.addEventListener("change", function () {
    if (chosen && chosen.platform !== f.platform.value) f.platform.value = chosen.platform;
  });
  search.addEventListener("input", listFound);
  byId("xa-enter-manually").addEventListener("click", function () {
    choose(null); show("agent", false); listFound(); f.display_name.focus();
  });
  if (bulkRules) bulkRules.addEventListener("change", function () {
    byId("xa-bulk-rule-summary").textContent = starters[bulkRules.value]?.summary || "";
    bulkReview();
  });
  next.addEventListener("click", function () {
    if (step === "agent" && agentValid()) show("rules");
    if (step === "owner" && ownerValid()) show("review");
    if (step === "advanced" && agentValid() && ownerValid() && f.max_dollars.reportValidity()) show("review");
  });
  back.addEventListener("click", function () {
    show({agent: "platform", rules: "agent", advanced: "rules", owner: "rules",
          review: advanced ? "advanced" : "owner", bulk: "platform"}[step]);
  });
  form.addEventListener("submit", async function (event) {
    event.preventDefault();
    if (busy || invalidated || pendingEnrollment || savedEnrollments.length ||
        !["review", "bulk"].includes(step) || submit.disabled) return;
    if (step === "review" && !reviewed) return;
    busy = true;
    syncRecovery();
    try {
      if (step === "bulk") {
        await submitBatch();
        return;
      }
      var value = reviewed, body = value.body, label = value.label, agent;
      try { agent = await enroll(body, value.expectedRef); }
      catch (error) {
        if (!invalidated) {
          if (value.edit) {
            if (reviewed === value) editFailure(error);
          } else status.textContent = body.enrollment_mode === "manual" ? manualFailure(error) : discoveryFailure(error);
        }
        return;
      }
      if (invalidated || pendingEnrollment || (value.edit && reviewed !== value)) return;
      if (!agent || !agent.id) { status.textContent = "The agent could not be added. Check the message and try again."; return; }
      setup.found = setup.found.filter(function (entry) { return entry.external_ref !== body.external_ref; });
      added(agent, label);
      choose(null); advanced = false;
      show("platform", false);
      window.xaOpenConnect(agent.id, label, agent.platform, agent.connection_gate, true);
      await refreshRoster();
    } finally {
      busy = false;
      syncRecovery();
      if (!invalidated && pendingEnrollment &&
          (document.activeElement === document.body || controls.contains(document.activeElement))) {
        checkEnrollment.focus();
      }
    }
  });

  document.addEventListener("click", function (event) {
    var link = event.target.closest("[data-pc-add]");
    if (!link) return;
    if (invalidated || busy || pendingEnrollment || savedEnrollments.length) {
      event.preventDefault();
      if (!checkEnrollment.hidden && !checkEnrollment.disabled) checkEnrollment.focus();
      else if (!recoveryChoice.hidden) recoverySelect.focus();
      return;
    }
    var entry = setup.found.find(function (item) { return item.external_ref === link.dataset.ref; });
    if (!entry) return;
    event.preventDefault();
    platform(entry.platform, entry);
  });
  var prefill = setup.found.find(function (entry) { return entry.external_ref === setup.prefill; });
  if (prefill) platform(prefill.platform, prefill);
  else {
    show("platform", location.hash === "#xa-add");
    if (new URLSearchParams(location.search).has("add")) {
      status.textContent = "That platform record is no longer available to add. Review the current list of watched agents.";
    }
  }
  showSavedEnrollments();
})();
