(function () {
  var status = document.getElementById("ap-status"), count = document.getElementById("ap-count");
  var confirmation = document.getElementById("mv-confirm"), detailForm = document.getElementById("mv-form");
  var activeDialog = null, contextLost = false;
  var checkCurrent = "Reopen Approvals to check the request.";
  function say(text) { if (status) status.textContent = text; }
  function left() { return document.querySelectorAll("[data-approval]:not([data-decided])").length; }

  function loseContext() {
    if (contextLost) return;
    contextLost = true;
    if (activeDialog && activeDialog.open) activeDialog.dispatchEvent(new Event("cancel", {cancelable: true}));
    document.querySelectorAll("[data-ap-decide]").forEach(function (button) { button.disabled = true; });
    say("Your access or workspace changed. " + checkCurrent);
  }
  document.addEventListener("second-shift:copilot-context-changed", loseContext);

  // A risky approval needs the person to say they have read it; the most
  // serious also asks them to type the word. The server requires both.
  async function acknowledge(label, risk, exactLabel, effect) {
    if (risk === "critical") {
      var typed = await window.mvForm("Approve a critical-risk action", [
        { key: "confirmation", label: "Type approve to confirm", type: "text", required: true,
          help: "You are approving: " + label + ". This is rated critical risk." },
      ], { okText: "Approve" });
      if (!typed) return null;
      return { acknowledged: true, confirmation: String(typed.confirmation || "").trim().toLowerCase() };
    }
    if (risk !== "high") {
      var accepted = await window.mvConfirm("Approve “" + exactLabel + "”?" +
        (effect ? " " + effect : "") + " This records your approval. The action can go ahead only after all required approvals.",
        {okText: "Approve"});
      return accepted === true ? {} : null;
    }
    var ok = await window.mvConfirm("Approve “" + label + "”? It is rated high risk. " +
      "Approving means you have read what it will do.", { okText: "Approve" });
    return ok ? { acknowledged: true } : null;
  }

  async function reason(label) {
    var answer = await window.mvForm("Reject “" + label + "”", [
      { key: "reason", label: "Reason (optional)", type: "textarea", maxlength: 2000, autocomplete: "off",
        help: "The reason is saved with your decision in the audit record." },
    ], { okText: "Reject", danger: true });
    if (!answer) return null;
    var text = String(answer.reason || "").trim();
    return text ? { reason: text } : {};
  }

  function visibleText(item, selector) {
    var node = item.querySelector(selector);
    return node ? node.textContent.trim() : "";
  }

  function showProgress(item, text) {
    var progress = item.querySelector("[data-ap-progress]");
    if (!progress) {
      progress = document.createElement("p"); progress.className = "muted";
      progress.setAttribute("data-ap-progress", "");
      item.querySelector("[data-ap-actions]").before(progress);
    }
    progress.textContent = text;
    say(text);
  }

  function readCount(headers) {
    if (headers.get("X-Second-Shift-Approval-State-Read") !== "current") return null;
    var count = headers.get("X-Second-Shift-Approval-Count"), required = headers.get("X-Second-Shift-Approval-Required");
    if (!/^\d+$/.test(count || "") || !/^\d+$/.test(required || "")) return null;
    var got = Number(count), need = Number(required);
    return Number.isSafeInteger(got) && Number.isSafeInteger(need) && need > 0 ? {got: got, need: need} : null;
  }

  function unknownOutcome(item) {
    var text = "Second Shift could not confirm this decision. Reopen Approvals and check the current request before trying again.";
    showProgress(item, text);
    window.mvToast(text, {error: true});
  }

  async function decide(button) {
    if (contextLost || activeDialog || (confirmation && confirmation.open) || (detailForm && detailForm.open)) return;
    var item = button.closest("[data-approval]"), action = button.getAttribute("data-ap-decide");
    if (!item || (action !== "approve" && action !== "deny")) return;
    var id = item.getAttribute("data-approval"), label = item.getAttribute("data-label") || "this request";
    var risk = item.getAttribute("data-risk"), binding = button.dataset.binding;
    var target = visibleText(item, "[data-ap-target]"), scope = visibleText(item, "[data-ap-scope]");
    var effect = visibleText(item, "[data-ap-effect]");
    var requestLabel = label + " (request #" + id + ")";
    var reviewed = requestLabel + (target ? " for " + target : "");
    var exact = requestLabel + ((target || scope) ? " for " + (target || scope) : "");
    if (effect === label || effect === target || effect === scope) effect = "";
    var usesForm = action === "deny" || risk === "critical";
    var dialog = usesForm ? detailForm : confirmation;
    if (!dialog || typeof dialog.showModal !== "function" ||
        typeof (usesForm ? window.mvForm : window.mvConfirm) !== "function") {
      say("The review could not be opened. " + checkCurrent);
      return;
    }
    var body;
    activeDialog = dialog;
    try {
      body = action === "approve" ? await acknowledge(reviewed, risk, exact, effect) : await reason(reviewed);
    } catch (_) {
      if (!contextLost) say("The review could not be opened. " + checkCurrent);
      return;
    } finally {
      activeDialog = null;
    }
    if (body === null || contextLost || !item.isConnected || button.disabled ||
        id !== item.getAttribute("data-approval") || action !== button.getAttribute("data-ap-decide") ||
        binding !== button.dataset.binding) return;
    var buttons = item.querySelectorAll("[data-ap-decide]");
    var was = Array.prototype.map.call(buttons, function (b) { return b.disabled; });
    buttons.forEach(function (b) { b.disabled = true; });
    say(action === "approve" ? "Approving…" : "Rejecting…");
    function restore() { buttons.forEach(function (b, i) { b.disabled = was[i]; }); }
    var headers = {};
    if (binding) headers["X-Second-Shift-Approval-Binding"] = binding;
    var actionLabel = action === "approve" ? "approve this request" : "reject this request";
    var response;
    try {
      response = await window.mvFetchJSON("/api/v1/approvals/" + encodeURIComponent(id) + "/" + action, {
        method: "POST", headers: headers, body: body, raw: true, timeout: 10000,
        accessStatuses: [401], onAccess: loseContext, onContextChange: loseContext
      }, actionLabel);
    } catch (error) {
      if (contextLost || !item.isConnected) return;
      if (!error.status || error.status >= 500) {
        unknownOutcome(item);
        return;
      }
      restore();
      say(window.mvErrorText(error, actionLabel));
      window.mvFail(error, actionLabel);
      return;
    }
    if (response.body) response.body.cancel().catch(function () {});
    if (contextLost || !item.isConnected) return;
    var expectedAudit = response.status === 202 ? "pending" : response.status === 204 ? "delivered" : "";
    if (!expectedAudit || response.headers.get("X-Second-Shift-Approval-Audit") !== expectedAudit ||
        !/^approval-v1-[0-9a-f]{64}$/.test(response.headers.get("X-Second-Shift-Decision-Id") || "")) {
      unknownOutcome(item);
      return;
    }
    if (response.status === 202) {
      showProgress(item, "Your decision was saved. It is not in effect while Audit records it. " + checkCurrent);
      return;
    }
    var state = response.headers.get("X-Second-Shift-Approval-State") || "";
    if (state === "pending") {
      if (action === "deny") {
        showProgress(item, "Your rejection is recorded. " + checkCurrent);
        return;
      }
      var tally = readCount(response.headers);
      if (!tally) {
        showProgress(item, "Your approval is recorded. The current approval count could not be read. " + checkCurrent);
        return;
      }
      buttons.forEach(function (b, i) { b.disabled = was[i] || b.getAttribute("data-ap-decide") === "approve"; });
      showProgress(item, "Your approval is recorded. " + tally.got + " of " + tally.need +
        " required approvals received. The action is not allowed yet.");
      return;
    }
    if (state !== "approved" && state !== "denied") {
      showProgress(item, "Your decision is recorded. The current request status could not be read. " + checkCurrent);
      return;
    }
    item.setAttribute("data-decided", state);
    buttons.forEach(function (b) { b.disabled = true; b.setAttribute("aria-disabled", "true"); });
    var outcome = item.querySelector("[data-ap-outcome]");
    var approved = state === "approved";
    if (outcome) {
      outcome.hidden = false; outcome.textContent = approved ? "Approved" : "Rejected";
      outcome.className = "badge " + (approved ? "active" : "failure");
    }
    if (count) { count.textContent = left() + " waiting"; count.className = "badge " + (left() ? "pending" : "active"); }
    say((approved ? "Approved: " : "Rejected: ") + label + ".");
    window.mvToast(approved ? "Approved." : "Rejected.", { quiet: true });
  }

  document.addEventListener("click", function (event) {
    var button = event.target.closest ? event.target.closest("[data-ap-decide]") : null;
    if (button && !button.disabled) decide(button);
  });
})();
