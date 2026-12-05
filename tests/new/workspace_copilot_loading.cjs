/* Run with Node's built-in test runner. No DOM packages or network access. */
'use strict';

const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const file = path.join(__dirname, '../../maverick_dashboard/static/second-shift-ui.js');
const marker = '// Workspace Copilot demand loader';
const source = '/static/second-shift-workspace-copilot.js?v=0123abcd';
const changed = 'second-shift:copilot-context-changed';

class Target {
  constructor() { this.listeners = new Map(); }
  addEventListener(name, callback) {
    if (!this.listeners.has(name)) this.listeners.set(name, new Set());
    this.listeners.get(name).add(callback);
  }
  removeEventListener(name, callback) { this.listeners.get(name)?.delete(callback); }
  emit(name, details = {}) {
    const event = {
      type: name, target: this, currentTarget: this, isTrusted: true, ...details,
      preventDefault() {}, stopImmediatePropagation() { this.stopped = true; }, stopPropagation() {},
    };
    for (const callback of [...(this.listeners.get(name) || [])]) {
      callback.call(this, event);
      if (event.stopped) return;
    }
    this[`on${name}`]?.(event);
  }
}

function fixture(url = source, {eligible = true} = {}) {
  const document = new Target();
  const window = new Target();
  const scripts = [];
  const timers = new Map();
  const notices = [];
  const requests = [];
  let timerId = 0;
  let opens = 0;
  class Element extends Target {
    constructor() {
      super();
      this.dataset = {};
      this.attributes = new Map();
      this.isConnected = true;
    }
    setAttribute(name, value) { this.attributes.set(name, String(value)); }
    getAttribute(name) { return this.attributes.get(name) ?? null; }
    hasAttribute(name) { return this.attributes.has(name); }
    removeAttribute(name) { this.attributes.delete(name); }
    focus() { document.activeElement = this; }
    remove() { this.isConnected = false; }
  }
  const launcher = new Element();
  const label = new Element();
  label.textContent = 'Copilot';
  const icon = new Element();
  icon.setAttribute('href', '#i-chat');
  launcher.querySelector = (selector) => selector === 'use' ? icon : label;
  launcher.dataset.workspaceCopilotSrc = url;
  launcher.setAttribute('data-workspace-copilot-src', url);
  const panel = new Element();
  panel.hidden = true;
  document.activeElement = launcher;
  document.getElementById = (id) => ({
    'workspace-copilot-launch': eligible ? launcher : null, 'workspace-copilot-panel': panel,
  }[id] || null);
  document.querySelector = (selector) => document.getElementById(selector.slice(1));
  document.createElement = (tag) => {
    assert.equal(tag, 'script');
    return new Element();
  };
  document.head = {appendChild(script) { scripts.push(script); return script; }};
  window.location = new URL('http://127.0.0.1:3000/approvals');
  window.mvToast = (text) => notices.push(text);
  window.fetch = (...args) => { requests.push(args); throw new Error('Opening must not fetch a record'); };
  const setTimeout = (callback) => { timers.set(++timerId, callback); return timerId; };
  const clearTimeout = (id) => timers.delete(id);
  Object.assign(window, {document, setTimeout, clearTimeout});
  const shell = fs.readFileSync(file, 'utf8');
  assert.ok(shell.includes(marker), 'Shared shell must install the demand loader');
  vm.runInNewContext(shell.slice(shell.indexOf(marker)), {window, document, URL, Element, setTimeout, clearTimeout});

  return {
    document, launcher, panel, label, icon, notices, scripts, requests, get opens() { return opens; },
    click() { launcher.emit('click'); },
    invalidate() { document.emit(changed); },
    timeout() { for (const callback of [...timers.values()]) callback(); },
    deliver(script) {
      script.registerWorkspaceCopilot?.(() => {
        opens++;
        panel.hidden = !panel.hidden;
        launcher.setAttribute('aria-expanded', String(!panel.hidden));
      });
      script.emit('load');
    },
  };
}

test('idle does not load, repeated intent coalesces, and load opens exactly once', () => {
  const view = fixture();
  assert.equal(view.scripts.length, 0);
  assert.equal(view.panel.hidden, true);
  view.click();
  view.click();
  assert.equal(view.scripts.length, 1);
  assert.ok(view.scripts[0].src.endsWith(source));
  assert.equal(view.launcher.getAttribute('aria-busy'), 'true');
  assert.equal(view.icon.getAttribute('href'), '#i-clock');
  assert.equal(view.label.textContent, 'Opening…');
  assert.equal(view.opens, 0);
  view.deliver(view.scripts[0]);
  assert.equal(view.panel.hidden, false);
  assert.equal(view.launcher.hasAttribute('aria-busy'), false);
  assert.equal(view.icon.getAttribute('href'), '#i-chat');
  assert.equal(view.label.textContent, 'Copilot');
  assert.equal(view.opens, 1);
  assert.deepEqual(view.requests, []);
});

for (const outcome of ['error', 'load-without-controller', 'timeout']) {
  test(`${outcome} only retries on a new intent, without accepting late registration`, () => {
    const view = fixture();
    view.click();
    const first = view.scripts[0];
    const stale = first.registerWorkspaceCopilot;
    if (outcome === 'timeout') view.timeout();
    else first.emit(outcome === 'error' ? 'error' : 'load');
    assert.equal(view.scripts.length, 1);
    assert.equal(view.opens, 0);
    assert.equal(view.panel.hidden, true);
    assert.equal(view.launcher.hasAttribute('aria-busy'), false);
    assert.ok(view.notices.length > 0);
    view.click();
    assert.equal(view.scripts.length, 2);
    stale?.(() => assert.fail('An inactive script registered the first intent'));
    first.emit('load');
    assert.equal(view.opens, 0);
    view.deliver(view.scripts[1]);
    assert.equal(view.opens, 1);
    assert.deepEqual(view.requests, []);
  });
}

test('early or in-flight context change discards open intent and prevents more loads', () => {
  const early = fixture();
  early.invalidate();
  early.click();
  assert.equal(early.scripts.length, 0);
  const late = fixture();
  late.click();
  const stale = late.scripts[0].registerWorkspaceCopilot;
  late.invalidate();
  stale?.(() => assert.fail('The prior workspace must never reopen Copilot'));
  late.scripts[0].emit('load');
  late.click();
  assert.equal(late.scripts.length, 1);
  assert.equal(late.panel.hidden, true);
  assert.equal(late.launcher.hasAttribute('aria-busy'), false);
  assert.deepEqual(late.requests, []);
});

test('without an eligible launcher, or with an unexpected asset URL, nothing loads', () => {
  const hidden = fixture(source, {eligible: false});
  hidden.click();
  assert.equal(hidden.scripts.length, 0);
  for (const url of ['https://not-the-local-fixture.invalid/controller.js', '/static/second-shift-ui.js']) {
    const unexpected = fixture(url);
    unexpected.click();
    assert.equal(unexpected.scripts.length, 0);
    assert.deepEqual(unexpected.requests, []);
  }
});

function sessionFixture(refusal) {
  const events = [];
  const document = new Target();
  document.forms = [];
  class Notice extends Target {
    constructor(tag) { super(); this.tagName = tag.toUpperCase(); this.children = []; }
    set textContent(value) { this.text = value; this.children = []; }
    appendChild(child) { this.children.push(child); }
    insertBefore(child) { this.children.unshift(child); }
    setAttribute() {}
    querySelector(tag) { return this.children.find((child) => child.tagName === tag.toUpperCase()); }
    focus() { document.activeElement = this; }
  }
  const now = Math.floor(Date.now() / 1000);
  document.body = new Notice('body');
  document.createElement = (tag) => new Notice(tag);
  document.dispatchEvent = (event) => { events.push(event.type); };
  document.querySelector = (selector) => {
    if (selector === 'main') return document.body;
    if (selector.includes('second-shift-session-expires')) return {getAttribute: () => String(now + 3600)};
    if (selector.includes('second-shift-session-now')) return {getAttribute: () => String(now)};
    return null;
  };
  const window = {
    location: new URL('http://127.0.0.1:3000/approvals'),
    async mvFetchJSON(url, options) {
      assert.equal(url, '/auth/session/status');
      // Match the access callback in the shared fetch helper, including a
      // sign-in redirect that arrives with a successful HTTP status.
      const denied = refusal === 401 || refusal === 403 || refusal === 'redirect';
      const error = Object.assign(new Error('Synthetic session check'), {status: refusal});
      if (denied && options.onAccess) options.onAccess(error);
      throw error;
    },
  };
  const script = fs.readFileSync(path.join(path.dirname(file), 'second-shift-session.js'), 'utf8');
  const ignore = () => {};
  vm.runInNewContext(script, {
    window, document, Event, sessionStorage: {getItem: () => null, removeItem: ignore},
    setTimeout: ignore, clearTimeout: ignore, setInterval: ignore, clearInterval: ignore,
  });
  return {timer: window.SecondShiftSession, events, notices: document.body.children};
}

test('confirmed sign-in refusals announce expiry and invalidate any pending Copilot open once', async () => {
  for (const refusal of [401, 403, 'redirect']) {
    const view = sessionFixture(refusal);
    await view.timer.check();
    await view.timer.check();
    assert.deepEqual(view.events, [changed]);
    assert.match(view.notices[0].children[0].text, /sign-in has ended/);
  }
});

test('transport loss does not page someone out of an otherwise active session', async () => {
  const view = sessionFixture(0);
  await view.timer.check();
  assert.deepEqual(view.events, []);
  assert.deepEqual(view.notices, []);
});
