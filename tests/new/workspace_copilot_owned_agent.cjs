/* Test the actual Copilot controller with no app, browser, or network. */
'use strict';

const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const source = fs.readFileSync(path.join(__dirname, '../../maverick_dashboard/static/second-shift-workspace-copilot.js'), 'utf8');
const id = 'agent.own_7';
const fragment = '#agent-' + id;
const href = '/my-agents' + fragment;
const endpoint = '/api/v1/workspace-copilot/owned-agent?agent_id=';
const reply = () => ({id, label: 'My support agent', href});

function makeElement() {
  const listeners = new Map(), attributes = new Map();
  return {
    dataset: {}, hidden: false, classList: {toggle() {}}, value: '', textContent: '',
    addEventListener(type, listener) { listeners.set(type, listener); },
    setAttribute(key, value) { attributes.set(key, value); },
    getAttribute(key) { return attributes.get(key) ?? null; },
    hasAttribute(key) { return attributes.has(key); },
    removeAttribute(key) { attributes.delete(key); },
    get href() { return this.getAttribute('href'); },
    set href(value) { this.setAttribute('href', value); },
    get hash() { return this.href ? new URL(this.href, 'http://127.0.0.1').hash : ''; },
    get target() { return this.getAttribute('target') || ''; },
    focus() {},
    dispatch(type, event = {}) {
      return listeners.get(type)({button: 0, preventDefault() { this.defaultPrevented = true; }, ...event});
    },
  };
}

function fixture(answer = reply, {pathname = '/', hash = '', search = ''} = {}) {
  const elements = new Map(), pageEvents = new Map(), windowEvents = new Map(), calls = [], navigation = [];
  function get(name) {
    if (!elements.has(name)) elements.set(name, makeElement());
    return elements.get(name);
  }
  for (const control of ['record', 'controls', 'pause', 'resume', 'connect', 'limit', 'isolation', 'approve', 'reject', 'check-decision']) {
    get(control).hidden = true;
  }
  get('kind').value = 'agent';
  get('find').dataset.defaultKind = 'agent';
  get('find').querySelector = () => get('submit');
  const location = {
    origin: 'http://127.0.0.1', pathname, hash, search,
    reload() { navigation.push({event: 'reload', hash: this.hash, search: this.search, panelClosed: get('panel').hidden}); },
  };
  vm.runInNewContext(source, {
    URL, URLSearchParams,
    document: {
      getElementById(name) {
        if (['workspace-copilot-setting', 'workspace-copilot-warning-days'].includes(name)) return null;
        return get(name.replace(/^workspace-copilot-/, ''));
      },
      addEventListener(name, listener) { pageEvents.set(name, listener); },
    },
    window: {
      addEventListener(name, listener) { windowEvents.set(name, listener); },
      location,
      history: {
        state: {entry: "current"},
        replaceState(state, _title, target) {
          assert.equal(state, this.state);
          const next = new URL(target, location.origin);
          assert.equal(next.origin, location.origin);
          navigation.push({event: 'replace', target});
          Object.assign(location, {hash: next.hash, search: next.search, pathname: next.pathname});
        },
      },
      async mvFetchJSON(url, options) {
        calls.push({url, method: options.method || 'GET', body: options.body, cache: options.cache,
                    onAccess: typeof options.onAccess, timeout: options.timeout});
        return answer(url, options);
      },
    },
  });
  return {
    get, calls, navigation,
    select(kind) {
      get('kind').value = kind;
      get('kind').dispatch('change');
    },
    input(value) {
      get('id').value = value;
      get('id').dispatch('input');
    },
    lookup(value = id) {
      get('id').value = value;
      return get('find').dispatch('submit');
    },
    invalidate() { pageEvents.get('second-shift:copilot-context-changed')(); },
    restore(persisted = true) { windowEvents.get('pageshow')({persisted}); },
    click(options) {
      let prevented = false;
      get('open').dispatch('click', {preventDefault() { prevented = true; }, ...options});
      return prevented;
    },
  };
}

function controlled() {
  let resolve, reject;
  const promised = new Promise((yes, no) => { resolve = yes; reject = no; });
  return {promised, resolve, reject};
}

function assertNoResult(ui) {
  assert.equal(ui.get('record').hidden, true);
  assert.equal(ui.get('open').href, null);
  for (const name of ['controls', 'pause', 'resume', 'connect', 'limit', 'isolation', 'approve', 'reject', 'check-decision']) {
    assert.equal(ui.get(name).hidden, true, name);
  }
}

test('the owned lookup uses the native ID and shows only the exact navigation link', async () => {
  const ui = fixture();
  ui.select('owned-agent');
  assert.equal(ui.get('submit').textContent, 'Find my agent');
  assert.equal(ui.get('id-label').textContent, 'Agent ID');
  assert.equal(ui.get('id').maxLength, 64);
  assert.equal(ui.get('owned-agent-help').hidden, false);
  assert.equal(ui.get('agent-help').hidden, true);
  await ui.lookup();
  assert.equal(ui.get('record').hidden, false);
  assert.equal(ui.get('identity').textContent, id);
  assert.equal(ui.get('name').textContent, reply().label);
  assert.equal(ui.get('open').href, href);
  assert.equal(ui.get('open').textContent, 'Open in My agents');
  for (const name of ['controls', 'pause', 'resume', 'connect', 'limit', 'isolation', 'approve', 'reject', 'check-decision']) {
    assert.equal(ui.get(name).hidden, true, name);
  }
  assert.deepEqual(ui.calls, [{url: endpoint + id, method: 'GET', body: undefined,
    cache: 'no-store', onAccess: 'function', timeout: 8000}]);
  ui.select('agent');
  assert.equal(ui.get('owned-agent-help').hidden, true);
  assert.equal(ui.get('agent-help').hidden, false);
  assertNoResult(ui);
});

test('invalid input, uncertain responses and extra capability fields never leave a link', async () => {
  const ui = fixture();
  ui.select('owned-agent');
  for (const entry of ['A' + id, '#agent-' + id, 'path/' + id, 'a'.repeat(65)]) {
    await ui.lookup(entry);
    assertNoResult(ui);
  }
  assert.equal(ui.calls.length, 0);
  for (const body of [null, {...reply(), id: 'different'}, {...reply(), label: ''},
    {...reply(), label: 'a'.repeat(81)}, {...reply(), label: 'Unsafe\u202e label'},
    {...reply(), label: 'Split\n label'}, {...reply(), href: '/my-agents#agent-other'},
    {...reply(), href: 'http://127.0.0.1' + href}, {...reply(), href: '/my-agents?other=1' + fragment},
    {...reply(), control: {can_pause: true}}]) {
    const failed = fixture(() => body);
    failed.select('owned-agent');
    await failed.lookup();
    assertNoResult(failed);
    assert.notEqual(failed.get('status').textContent, 'Agent found.');
    assert.equal(failed.calls.length, 1);
  }
  let error = false;
  const fresh = fixture(() => {
    if (error) throw new Error('No agent you own has that exact ID. Check My agents and try again.');
    return {...reply(), label: '𐐷'.repeat(79) + ' '};
  });
  fresh.select('owned-agent');
  await fresh.lookup();
  assert.equal(fresh.get('open').href, href);
  error = true;
  await fresh.lookup();
  assertNoResult(fresh);
  assert.match(fresh.get('status').textContent, /No agent you own/);
});

test('stale value or kind and a changed access context cannot repopulate a result', async () => {
  const value = controlled();
  let answer = () => value.promised;
  const changed = fixture(() => answer());
  changed.select('owned-agent');
  const inFlight = changed.lookup();
  changed.input('a-different-id');
  changed.input(id);
  value.resolve(reply());
  await inFlight;
  assertNoResult(changed);
  assert.equal(changed.get('status').textContent, '');
  answer = reply;
  await changed.lookup();
  assert.equal(changed.get('open').href, href);
  assert.equal(changed.calls.length, 2);

  const silent = controlled();
  const restoredField = fixture(() => silent.promised);
  restoredField.select('owned-agent');
  const pendingField = restoredField.lookup();
  restoredField.get('id').value = 'browser-restored-id';
  silent.resolve(reply());
  await pendingField;
  assertNoResult(restoredField);
  assert.equal(restoredField.get('status').textContent, '');

  const kind = controlled();
  const switched = fixture(() => kind.promised);
  switched.select('owned-agent');
  const lateError = switched.lookup();
  switched.select('agent');
  kind.reject(new Error('Old lookup error'));
  await lateError;
  assertNoResult(switched);
  assert.equal(switched.get('status').textContent, '');

  const workspace = controlled();
  const invalidated = fixture(() => workspace.promised);
  invalidated.select('owned-agent');
  const lateResult = invalidated.lookup();
  invalidated.invalidate();
  workspace.resolve(reply());
  await lateResult;
  assertNoResult(invalidated);
  assert.match(invalidated.get('status').textContent, /access or workspace changed/);
  assert.equal(invalidated.get('submit').disabled, true);
});

test('BFCache restore clears only the owned result or request without fetching', async () => {
  const ready = fixture();
  ready.select('owned-agent');
  await ready.lookup();
  ready.restore(false);
  assert.equal(ready.get('open').href, href);
  ready.restore();
  assertNoResult(ready);
  assert.equal(ready.calls.length, 1);
  assert.equal(ready.get('id').value, id);
  await ready.lookup();
  ready.get('kind').value = 'agent';  // The restored select can differ without a change event.
  ready.restore();
  assertNoResult(ready);
  assert.equal(ready.calls.length, 2);

  const old = controlled(), next = controlled();
  let runs = 0, staleAccess;
  const loading = fixture((_url, options) => {
    if (++runs === 1) {
      staleAccess = options.onAccess;
      return old.promised;
    }
    return next.promised;
  });
  loading.select('owned-agent');
  const abandoned = loading.lookup();
  loading.restore();
  assertNoResult(loading);
  assert.equal(loading.calls.length, 1);
  assert.equal(loading.get('submit').disabled, false);
  const current = loading.lookup();
  staleAccess();
  old.resolve(reply());
  await abandoned;
  assertNoResult(loading);
  assert.equal(loading.get('submit').disabled, true);
  next.resolve(reply());
  await current;
  assert.equal(loading.get('open').href, href);
  assert.equal(loading.calls.length, 2);

  const another = fixture(() => ({id, label: 'Another record', href: '/external-agents/' + id,
                                   connect_href: '/external-agents?connect=' + id, revision: 'retained'}));
  another.select('agent');
  await another.lookup();
  another.restore();
  assert.equal(another.get('open').href, '/external-agents/' + id);
  assert.equal(another.calls.length, 1);
});

test('normal same-page navigation reloads the native GET with the exact selection', async () => {
  const samePage = fixture(reply, {pathname: '/my-agents', hash: '#agent-prior'});
  samePage.select('owned-agent');
  await samePage.lookup();
  assert.equal(samePage.click(), true);
  assert.deepEqual(samePage.navigation, [{event: 'replace', target: href},
    {event: 'reload', hash: fragment, search: '', panelClosed: true}]);
  assert.equal(samePage.calls.length, 1);

  for (const search of ['', '?old=1']) {
    const sameHash = fixture(reply, {pathname: '/my-agents', hash: fragment, search});
    sameHash.select('owned-agent');
    await sameHash.lookup();
    assert.equal(sameHash.click(), true);
    assert.deepEqual(sameHash.navigation, [...(search ? [{event: 'replace', target: href}] : []),
      {event: 'reload', hash: fragment, search: '', panelClosed: true}]);
  }
});

test('other pages and requested separate navigation keep the browser default', async () => {
  const elsewhere = fixture();
  elsewhere.select('owned-agent');
  await elsewhere.lookup();
  assert.equal(elsewhere.click(), false);
  assert.deepEqual(elsewhere.navigation, []);
  const same = fixture(reply, {pathname: '/my-agents'});
  same.select('owned-agent');
  await same.lookup();
  for (const options of [{button: 1}, {metaKey: true}, {ctrlKey: true}, {shiftKey: true}, {altKey: true}]) {
    assert.equal(same.click(options), false);
  }
  same.get('open').setAttribute('target', '_blank');
  assert.equal(same.click(), false);
  assert.deepEqual(same.navigation, []);
  assert.equal(same.get('panel').hidden, false);
});
