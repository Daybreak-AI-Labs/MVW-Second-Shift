/* One reviewed, deployment-wide warning setting shared by Settings and Copilot.
   Loaded only when an administrator initiates this action. */
const key = "agent_keys.expiry_warning_days";
const label = "Warn before an access key ends";
const endpoint = "/api/v1/settings/" + key;
const sourceText = new Map([
  ["default", "Built-in default."],
  ["earlier", "From the dashboard's earlier settings."],
  ["deployment", "From the deployment's settings file."],
  ["settings", "Changed here."],
]);

function validDays(value) {
  return Number.isInteger(value) && value >= 0 && value <= 365;
}

function daysText(value) {
  return value === 0 ? "0 days (no warning)" : value + (value === 1 ? " day" : " days");
}

function knownValue(row) {
  return row && validDays(row.value) && sourceText.has(row.source) && typeof row.source_text === "string";
}

function result(row, changed) {
  return {
    row: {value: row.value, source: row.source, source_text: sourceText.get(row.source)},
    changed,
    message: changed ? "Warning days saved and recorded in the Audit trail."
      : "Warning days are already set to " + daysText(row.value) + ". Nothing was changed.",
  };
}

export async function reviewWarningDays(value, {active, status, accessChanged, dialog, onApply}) {
  if (!validDays(value)) return {message: "Enter a whole number from 0 to 365 days.", error: true};
  if (!active()) return null;
  let applying = false;
  const options = {method: "POST", cache: "no-store", timeout: 8000,
    onAccess: accessChanged, onContextChange: accessChanged};
  try {
    status("Checking the current warning days…");
    const review = await window.mvFetchJSON(endpoint + "/review", {...options, body: {value}}, "review warning days");
    if (!active()) return null;
    if (!review || review.key !== key || review.label !== label || !knownValue(review.before) ||
        !review.after || review.after.value !== value || typeof review.review_revision !== "string" ||
        !/^[0-9a-f]{64}$/.test(review.review_revision)) {
      throw new Error("The warning-days review could not be read.");
    }
    if (review.before.value === value) return result(review.before, false);

    const confirmation = document.getElementById("mv-confirm");
    if (!confirmation || confirmation.open || typeof confirmation.showModal !== "function" ||
        typeof window.mvConfirm !== "function") {
      throw new Error("The warning-days confirmation could not be opened.");
    }
    dialog(confirmation);
    const confirmed = await window.mvConfirm(
      "Change “" + label + "” from " + daysText(review.before.value) + " to " + daysText(value) +
      "? This changes the deployment-wide default. Workspace overrides, key expiry and rotation are unchanged.",
      {okText: "Save warning days"},
    );
    dialog(null);
    if (!active()) return null;
    if (confirmed !== true) return {message: "No warning days were changed."};

    applying = true;
    onApply();
    status("Saving warning days…");
    const saved = await window.mvFetchJSON(endpoint + "/apply", {
      ...options, timeout: 10000, body: {value, review_revision: review.review_revision, confirmed: true},
    }, "save warning days");
    if (!active()) return null;
    if (!saved || saved.key !== key || saved.label !== label || !knownValue(saved) || saved.value !== value ||
        saved.changed !== true || saved.source !== "settings") {
      throw new Error("The warning-days result could not be confirmed.");
    }
    return result(saved, true);
  } catch (error) {
    if (!active()) return null;
    if (error.status === 409) {
      return {message: "The warning setting changed or is locked. Check Access keys and review the current setting again.", error: true};
    }
    return {
      message: applying ? "Second Shift could not confirm the change. Check Access keys and the Audit trail before reviewing again."
        : "Second Shift could not review the warning days. Check Access keys and try again.",
      error: true,
    };
  } finally {
    dialog(null);
  }
}
