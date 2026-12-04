/* Review and issue an outside agent's REST access key on the native pages. */
(function () {
  "use strict";

  var surface = "rest";
  var controls = new WeakMap();
  var scopes = new Map();
  var invalidated = false;
  var reviewOpen = false;
  var visit = 0;
  var buttons = "[data-xa-mint], [data-xa-guide-key]";
  var workspaceMeta = document.querySelector('meta[name="second-shift-workspace-tenant"]');
  var workspace = workspaceMeta ? workspaceMeta.content : "";

  function approvalId(value) {
    return Number.isSafeInteger(value) && value > 0 && value <= 2147483647;
  }

  function scopeOf(view) {
    var agent = view.target();
    if (!agent || typeof agent.id !== "string" || !/^[a-z0-9][a-z0-9._-]{0,63}$/.test(agent.id) || view.disabled) return null;
    return agent;
  }

  function pendingKey(agent) {
    return "second-shift.access-key-approval:" + encodeURIComponent(workspace) + ":" + agent.id + ":" + surface;
  }

  function stateFor(agent) {
    var key = pendingKey(agent);
    if (scopes.has(key)) return scopes.get(key);
    var id = 0;
    try {
      var saved = sessionStorage.getItem(key);
      if (/^[1-9][0-9]{0,9}$/.test(saved || "") && approvalId(Number(saved))) id = Number(saved);
    } catch (_) { /* Browser storage may be unavailable. */ }
    var state = {id: id, status: "", visible: false, busy: false, message: ""};
    scopes.set(key, state);
    return state;
  }

  function retain(agent, state, id) {
    state.id = id;
    try {
      if (id) sessionStorage.setItem(pendingKey(agent), String(id));
      else sessionStorage.removeItem(pendingKey(agent));
    } catch (_) { /* This page can still check the approval. */ }
  }

  function name(agent) {
    return agent.label && agent.label !== agent.id ? agent.label + " (" + agent.id + ")" : agent.id;
  }

  function render(view) {
    var agent = scopeOf(view);
    if (!agent || invalidated) {
      if (invalidated) view.button.disabled = true;
      view.info.hidden = true;
      view.text.textContent = "";
      view.link.removeAttribute("href");
      view.link.textContent = "";
      return;
    }
    var state = stateFor(agent);
    view.button.hidden = !!state.id && state.status !== "approved";
    view.button.disabled = state.busy;
    view.button.textContent = state.id ? "Create approved access key" : "Create access key";
    view.info.hidden = !(state.id || state.message);
    view.text.textContent = name(agent) + " · REST access key. " +
      (state.message || (state.busy ? "Checking the approval…" : "Check the approval before creating a key."));
    view.check.hidden = !state.id || state.status === "approved";
    view.check.disabled = state.busy;
    view.link.hidden = !state.id || !state.visible || state.status === "approved";
    if (!view.link.hidden) {
      view.link.href = "/approvals#approval-" + state.id;
      view.link.textContent = "Open approval #" + state.id;
    } else {
      view.link.removeAttribute("href");
      view.link.textContent = "";
    }
  }

  function sync() {
    document.querySelectorAll(buttons).forEach(function (button) {
      var view = controls.get(button);
      if (view) render(view);
    });
  }

  function clearKeys() {
    var panel = document.getElementById("xa-token-panel");
    if (panel) {
      panel.hidden = true;
      document.getElementById("xa-token").textContent = "";
      document.getElementById("xa-token-target").textContent = "";
    }
    document.querySelectorAll("[data-xa-guide-keybox]").forEach(function (box) {
      box.hidden = true;
      box.querySelector("[data-xa-guide-token]").textContent = "";
    });
  }

  function cancelReview() {
    var dialog = document.getElementById("mv-confirm");
    if (reviewOpen && dialog && dialog.open) dialog.dispatchEvent(new Event("cancel", {cancelable: true}));
  }

  function invalidate() {
    invalidated = true;
    cancelReview();
    clearKeys();
    sync();
  }

  function pathFor(agent) {
    return "/api/v1/external-agents/" + encodeURIComponent(agent.id) + "/credentials";
  }

  async function check(agent, state, opener) {
    if (invalidated || !state.id || state.busy || typeof window.mvFetchJSON !== "function") return;
    var id = state.id;
    var requestedAt = visit;
    state.busy = true;
    state.status = "";
    state.message = "";
    sync();
    try {
      var query = new URLSearchParams({surface: surface, approval_id: id});
      var out = await window.mvFetchJSON(pathFor(agent) + "/approval?" + query, {
        cache: "no-store", timeout: 8000, onAccess: invalidate, onContextChange: invalidate
      }, "check the access key approval");
      if (invalidated || requestedAt !== visit) return;
      if (!out || out.id !== agent.id || out.surface !== surface || out.approval_id !== id ||
          !["pending", "approved", "denied"].includes(out.status)) {
        throw new Error("Unverified approval status");
      }
      state.status = out.status;
      state.visible = true;
      if (out.status === "approved") {
        state.message = "Approval #" + id + " is ready. You can confirm creating the key.";
      } else if (out.status === "denied") {
        retain(agent, state, 0);
        state.message = "Approval #" + id + " was rejected.";
      } else {
        state.message = "Approval #" + id + " is waiting for a decision.";
      }
    } catch (error) {
      if (invalidated || requestedAt !== visit) return;
      if (error.status === 404 || error.status === 409) {
        retain(agent, state, 0);
        state.visible = false;
        state.message = "This approval is no longer available for this agent's key. Review the agent before requesting a new key.";
      } else {
        state.message = "Second Shift could not check the approval. Check again before creating a key.";
      }
    } finally {
      state.busy = false;
      sync();
      var current = opener && scopeOf(opener);
      if (!invalidated && requestedAt === visit && current && current.id === agent.id &&
          opener.button.isConnected && document.activeElement === document.body) {
        (opener.button.hidden ? opener.check : opener.button).focus();
      }
    }
  }

  async function mint(view) {
    var agent = scopeOf(view);
    if (!agent || invalidated || typeof window.mvConfirm !== "function") return;
    var state = stateFor(agent);
    var id = state.id;
    var reviewedAt = visit;
    if (state.busy || (id && state.status !== "approved")) return;
    state.busy = true;
    try {
      var dialog = document.getElementById("mv-confirm");
      reviewOpen = !!dialog && !dialog.open;
      var ask = id
        ? "Use approval #" + id + " to create a REST access key for " + name(agent) + "?"
        : "Create a REST access key for " + name(agent) + "? You may need approval first.";
      var confirmed = await window.mvConfirm(
        ask + " When a new key is created, any older REST key stops working straight away.",
        {okText: "Create key"}
      );
      reviewOpen = false;
      var stillHere = scopeOf(view);
      if (!confirmed || invalidated || reviewedAt !== visit || !stillHere ||
          stillHere.id !== agent.id || !view.button.isConnected) return;
      state.message = "";
      sync();
      var body = {surface: surface};
      if (id) body.approval_id = id;
      var out;
      try {
        out = await window.mvFetchJSON(pathFor(agent), {
          method: "POST", body: body, cache: "no-store", timeout: 10000,
          onAccess: invalidate, onContextChange: invalidate
        }, "create the access key");
        if (invalidated) return;
        if (!out || out.ok !== true || out.id !== agent.id || out.surface !== surface ||
            typeof out.token !== "string" || !out.token.startsWith("ss-rest-")) {
          throw new Error("Unverified key response");
        }
      } catch (error) {
        if (invalidated) return;
        var pending = error.payload;
        if (!id && error.status === 409 && pending && pending.status === "approval_required" &&
            approvalId(pending.approval_id)) {
          retain(agent, state, pending.approval_id);
          state.status = "pending";
          state.visible = true;
          state.message = "Approval #" + state.id + " is waiting for a decision.";
        } else if (id) {
          state.status = "";
          state.message = "Second Shift could not confirm whether the key was created. Check the approval before trying again.";
        } else {
          state.message = "Second Shift could not confirm whether the key was created. Check the agent before requesting another key.";
        }
        return;
      }
      retain(agent, state, 0);
      state.status = "";
      state.visible = false;
      clearKeys();
      stillHere = scopeOf(view);
      if (reviewedAt === visit && stillHere && stillHere.id === agent.id && view.button.isConnected) {
        view.showToken(out.token, name(agent));
        window.mvToast("Access key created. Copy it now; it is not shown again.");
      } else {
        state.message = "The key was created. It is only shown immediately after creation.";
      }
    } catch (_) {
      window.mvToast("The confirmation could not be opened. Try again.", {error: true});
    } finally {
      reviewOpen = false;
      state.busy = false;
      sync();
      var current = scopeOf(view);
      if (!invalidated && current && current.id === agent.id &&
          view.button.hidden && !view.check.hidden && document.activeElement === document.body) {
        view.check.focus();
      }
    }
  }

  function refresh(view) {
    render(view);
    var agent = scopeOf(view);
    if (!agent) return;
    var state = stateFor(agent);
    if (state.id && !state.status && !state.message) {
      if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", function () { refresh(view); }, {once: true});
      } else {
        check(agent, state);
      }
    }
  }

  window.xaBindAccessKey = function (button, target, showToken) {
    var view = controls.get(button);
    if (!view) {
      var info = document.createElement("div");
      info.hidden = true;
      var text = document.createElement("p");
      text.className = "muted";
      text.setAttribute("role", "status");
      text.setAttribute("data-user-content", "");
      var link = document.createElement("a");
      link.className = "btn btn--ghost";
      var retry = document.createElement("button");
      retry.type = "button";
      retry.className = "btn btn--ghost";
      retry.textContent = "Check approval";
      info.append(text, link, retry);
      button.insertAdjacentElement("afterend", info);
      view = {button: button, disabled: button.disabled, target: target, showToken: showToken,
        info: info, text: text, link: link, check: retry};
      controls.set(button, view);
      button.addEventListener("click", function () { mint(view); });
      retry.addEventListener("click", function () {
        var agent = scopeOf(view);
        if (agent) check(agent, stateFor(agent), view);
      });
    }
    refresh(view);
  };

  document.addEventListener("second-shift:authority-changed", invalidate);
  window.addEventListener("pagehide", function () {
    visit += 1;
    cancelReview();
    clearKeys();
  });
  window.addEventListener("pageshow", function (event) {
    if (!event.persisted || invalidated) return;
    scopes.forEach(function (state) {
      if (state.id) { state.status = ""; state.message = ""; state.visible = false; }
    });
    document.querySelectorAll(buttons).forEach(function (button) {
      var view = controls.get(button);
      if (view) refresh(view);
    });
  });
})();
