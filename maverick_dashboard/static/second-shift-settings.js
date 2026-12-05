(function () {
  "use strict";

  var workspace = document.querySelector("[data-settings-workspace]");
  if (!workspace) return;
  var panels = Array.from(workspace.querySelectorAll("[data-settings-panel]"));
  var links = Array.from(workspace.querySelectorAll("[data-settings-section]"));
  var sectionSelect = document.getElementById("settings-section-select");

  function showSection(id, moveFocus) {
    var chosen = panels.find(function (panel) { return panel.id === id; }) || panels[0];
    panels.forEach(function (panel) { panel.hidden = panel !== chosen; });
    links.forEach(function (link) {
      if (link.hash === "#" + chosen.id) link.setAttribute("aria-current", "location");
      else link.removeAttribute("aria-current");
    });
    sectionSelect.value = chosen.id;
    if (moveFocus) chosen.querySelector("h2").focus();
  }

  function navigate(id) {
    if (location.hash !== "#" + id) history.pushState(null, "", "#" + id);
    showSection(id, true);
  }

  function showLocation() {
    var id = location.hash.slice(1);
    var platformPanel = panels.find(function (panel) { return panel.id === "section-platform_checks"; });
    var heading = id.startsWith("platform-title-") && document.getElementById(id);
    if (heading && platformPanel && platformPanel.contains(heading) && heading.matches("[data-platform-card] h3")) {
      showSection(platformPanel.id, false);
      heading.focus();
    } else {
      showSection(id, panels.some(function (panel) { return panel.id === id; }));
    }
  }

  links.forEach(function (link) {
    link.addEventListener("click", function (event) {
      if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      navigate(link.hash.slice(1));
    });
  });
  sectionSelect.addEventListener("change", function () { navigate(sectionSelect.value); });
  window.addEventListener("hashchange", showLocation);
  workspace.classList.add("settings-workspace--interactive");
  showLocation();
  // On a direct fragment load the browser can reset focus after the deferred
  // script runs. Restore the heading after that native navigation settles.
  if (location.hash) window.addEventListener("load", function () {
    requestAnimationFrame(function () {
      if (document.activeElement === document.body) showLocation();
    });
  }, {once: true});

  var master = document.getElementById("platform-master");

  function showSchedule() {
    workspace.querySelectorAll("[data-platform-card]").forEach(function (card) {
      var enabled = card.querySelector('[name="enabled"]').defaultChecked;
      card.querySelector("[data-platform-schedule]").hidden =
        !enabled || (master.value === "true" && card.dataset.governance === "on");
    });
  }

  if (master) master.form.addEventListener("settings:saved", showSchedule);

  workspace.querySelectorAll("[data-platform-card]").forEach(function (card) {
    var form = card.querySelector("[data-platform-form]");
    var save = card.querySelector("[data-platform-save]");
    var test = card.querySelector("[data-platform-test]");
    var result = card.querySelector("[data-platform-result]");
    var fields = Array.from(form.querySelectorAll("input"));
    var identity = form.elements.use_managed_identity;
    var pending = false;

    function changed(field) {
      return field.type === "checkbox" ? field.checked !== field.defaultChecked : field.value !== field.defaultValue;
    }

    function editable(field) {
      return !field.disabled && !(identity && identity.checked && field.hasAttribute("data-platform-credential"));
    }

    function changedFields() {
      return fields.filter(function (field) { return editable(field) && changed(field); });
    }

    function updateButtons() {
      fields.forEach(function (field) {
        if (!field.hasAttribute("data-platform-credential") || field.dataset.locked === "true") return;
        field.disabled = !!(identity && identity.checked);
      });
      save.disabled = pending || changedFields().length === 0;
    }

    function showResult(message, isError) {
      result.textContent = message;
      result.hidden = false;
      result.classList.toggle("danger-text", isError);
    }

    function showHealth(view) {
      var badge = card.querySelector("[data-platform-status]");
      var health = card.querySelector("[data-platform-health]");
      badge.textContent = view.status;
      badge.classList.toggle("active", view.status === "Working");
      badge.classList.toggle("pending", view.status === "Missing something");
      var count = view.agent_count;
      var history = view.last_check ?
        "Last checked " + view.last_check + ". Found " + count + (count === 1 ? " agent. " : " agents. ") : "";
      health.textContent = history + view.reason;
    }

    fields.forEach(function (field) { field.dataset.locked = field.disabled ? "true" : "false"; });
    form.addEventListener("input", updateButtons);
    updateButtons();

    form.addEventListener("submit", async function (event) {
      event.preventDefault();
      var dirty = changedFields();
      if (pending || !dirty.length) return;
      var body = { confirmed: true, credentials: {} };
      dirty.forEach(function (field) {
        if (field.type === "checkbox") body[field.name] = field.checked;
        else body.credentials[field.name] = field.value;
      });
      pending = true;
      updateButtons();
      var title = card.querySelector("h3").textContent;
      var question = "Save these platform settings for " + title + "? This is recorded in the audit log.";
      if (body.allow_switch_off === true) question += " Administrators will be able to request that Entra switch an agent off.";
      try {
        if (!(await window.mvConfirm(question, { okText: "Save" }))) return;
        var saved = await window.mvFetchJSON("/api/v1/settings/platform-checks/" + card.dataset.platformCard,
          { method: "POST", body: body, serverDetail: "The platform settings were not saved." }, "save these settings");
        dirty.forEach(function (field) {
          if (field.type === "checkbox") field.defaultChecked = body[field.name];
          else field.defaultValue = body.credentials[field.name];
        });
        master.value = saved.checks_enabled ? "true" : "false";
        showSchedule();
        showHealth(saved);
        showResult("Platform settings saved.", false);
      } catch (error) {
        showResult(error.message || "The platform settings were not saved.", true);
      } finally {
        pending = false;
        updateButtons();
      }
    });

    test.addEventListener("click", async function () {
      if (changedFields().length) {
        showResult("Save your changes before testing this connection.", true);
        return;
      }
      test.disabled = true;
      showResult("Testing connection…", false);
      try {
        var answer = await window.mvFetchJSON("/api/v1/agent-watch/" + card.dataset.platformCard + "/test",
          { method: "POST", body: {}, timeout: 25000, serverDetail: "The connection test did not finish." },
          "test this connection");
        showResult(answer.message, !answer.ok);
      } catch (error) {
        showResult(error.message || "The connection test did not finish.", true);
      } finally {
        test.disabled = false;
      }
    });
  });
})();
