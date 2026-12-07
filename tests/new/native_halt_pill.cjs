/* Exercise the native shell's emergency stop controller without a network. */
'use strict';

const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const shell = fs.readFileSync(path.join(__dirname, '../../maverick_dashboard/static/second-shift-ui.js'), 'utf8');
const start = shell.indexOf('// Halt indicator + arm/clear via /api/v1/halt.');
const end = shell.indexOf('// A form that posts and reloads the page', start);
assert.ok(start >= 0 && end > start, 'The shared shell must install the emergency stop controller');

const step = () => new Promise(setImmediate);
const payload = (active, scope) => ({active, scope, ...(scope === 'cluster' ? {cluster_halt: active} : {})});

function deferred() {
  let resolve;
  let reject;
  const promise = new Promise((yes, no) => { resolve = yes; reject = no; });
  return {promise, resolve, reject};
}

function element() {
  const classes = new Set();
  const listeners = new Map();
  const attributes = new Map();
  return {
    dataset: {}, hidden: false,
    classList: {toggle: (name, enabled) => enabled ? classes.add(name) : classes.delete(name)},
    addEventListener: (name, callback) => listeners.set(name, callback),
    setAttribute: (name, value) => attributes.set(name, String(value)),
    getAttribute: (name) => attributes.get(name),
    removeAttribute: (name) => attributes.delete(name),
    click: () => listeners.get('click')({preventDefault() {}}),
  };
}

async function fixture(active, scope) {
  const pill = element();
  const resume = element();
  const banner = element();
  const label = element();
  const requests = [];
  const dialogs = [];
  let poll;
  pill.dataset.canHalt = 'true';
  banner.querySelector = (query) => query === '[data-halt-resume]' ? resume : null;
  const nodes = {'halt-pill': pill, 'halt-banner': banner, 'halt-label': label};
  const document = {...element(), readyState: 'complete', body: element(), getElementById: (id) => nodes[id]};
  const globals = {
    document, AbortController, setTimeout: () => 1, clearTimeout() {}, mvToast() {},
    setInterval(callback) { poll = callback; },
    mvConfirm(message, options) {
      const response = deferred();
      dialogs.push({message, options, ...response});
      return response.promise;
    },
    fetch(url, options) {
      assert.equal(url, '/api/v1/halt');
      assert.equal(options.cache, 'no-store');
      const response = deferred();
      requests.push({method: options.method || 'GET', ...response});
      return response.promise;
    },
  };
  globals.window = globals;
  vm.runInNewContext(shell.slice(start, end), globals);
  function reply(index, data, status = 200) {
    requests[index].resolve({ok: status >= 200 && status < 300, status, json: async () => data});
  }
  reply(0, payload(active, scope));
  await step();
  assert.equal(pill.getAttribute('aria-pressed'), String(active));
  return {pill, resume, banner, dialogs, requests, reply, poll, methods: () => requests.map((r) => r.method)};
}

for (const [initial, scope] of [[false, 'local'], [true, 'cluster']]) {
  const action = initial ? 'Resume work' : 'Stop work';
  const target = initial ? 'across connected workers' : 'on this server';
  const method = initial ? 'DELETE' : 'POST';
  test(`${action} in ${scope} waits for confirmation and a fresh read, then submits once`, async () => {
    const ui = await fixture(initial, scope);
    const activation = (initial ? ui.resume : ui.pill).click();
    assert.deepEqual(ui.methods(), ['GET']);
    assert.equal(ui.dialogs.length, 1);
    assert.equal(ui.dialogs[0].options.okText, action);
    assert.match(ui.dialogs[0].message, new RegExp(target, 'i'));
    assert.match(ui.dialogs[0].message, initial ? /agents allowed by policy/i : /pauses at its next step/i);
    assert.equal(ui.pill.getAttribute('aria-disabled'), 'true');

    ui.pill.click();
    assert.equal(ui.dialogs.length, 1);
    assert.deepEqual(ui.methods(), ['GET']);
    ui.dialogs[0].resolve(true);
    await step();
    assert.deepEqual(ui.methods(), ['GET', 'GET']);
    ui.pill.click();
    assert.equal(ui.dialogs.length, 1);
    assert.deepEqual(ui.methods(), ['GET', 'GET']);
    ui.reply(1, payload(initial, scope));
    await step();
    assert.deepEqual(ui.methods(), ['GET', 'GET', method]);
    ui.pill.click();
    assert.deepEqual(ui.methods(), ['GET', 'GET', method]);
    ui.reply(2, undefined, 204);
    await step();
    assert.deepEqual(ui.methods(), ['GET', 'GET', method, 'GET']);
    ui.reply(3, payload(!initial, scope));
    await activation;
    await step();
    assert.equal(ui.pill.getAttribute('aria-pressed'), String(!initial));
  });

  test(`cancelling ${action} in ${scope} makes no write and leaves the state verified`, async () => {
    const ui = await fixture(initial, scope);
    const activation = (initial ? ui.resume : ui.pill).click();
    assert.deepEqual(ui.methods(), ['GET']);
    assert.equal(ui.dialogs.length, 1);
    ui.dialogs[0].resolve(false);
    await activation;
    await step();
    assert.deepEqual(ui.methods(), ['GET']);
    assert.equal(ui.pill.getAttribute('aria-pressed'), String(initial));
    assert.equal(ui.pill.getAttribute('aria-disabled'), 'false');
    assert.equal(ui.banner.hidden, !initial);
  });
}

for (const [change, data, status] of [
  ['changed state', payload(true, 'cluster'), 200],
  ['changed scope', payload(false, 'local'), 200],
  ['partial cluster status', {active: true, scope: 'cluster', cluster_halt: false}, 200],
  ['incomplete cluster status', {active: false, scope: 'cluster'}, 200],
  ['unreadable status', payload(false, 'cluster'), 503],
  ['unreachable status', null, 0],
]) {
  test(`${change} after confirmation cannot stop or resume work`, async () => {
    const ui = await fixture(false, 'cluster');
    const activation = ui.pill.click();
    ui.dialogs[0].resolve(true);
    await step();
    assert.deepEqual(ui.methods(), ['GET', 'GET']);
    if (status) ui.reply(1, data, status);
    else ui.requests[1].reject(new Error('The offline fixture could not read status'));
    await activation;
    assert.deepEqual(ui.methods(), ['GET', 'GET']);
    if (change === 'changed state') {
      const next = ui.pill.click();
      assert.equal(ui.dialogs[1].options.okText, 'Resume work');
      assert.deepEqual(ui.methods(), ['GET', 'GET']);
      ui.dialogs[1].resolve(true);
      await step();
      assert.deepEqual(ui.methods(), ['GET', 'GET', 'GET']);
      ui.reply(2, payload(true, 'cluster'));
      await step();
      assert.deepEqual(ui.methods(), ['GET', 'GET', 'GET', 'DELETE']);
      ui.reply(3, undefined, 204);
      await step();
      assert.deepEqual(ui.methods(), ['GET', 'GET', 'GET', 'DELETE', 'GET']);
      ui.reply(4, payload(false, 'cluster'));
      await next;
      assert.equal(ui.pill.getAttribute('aria-pressed'), 'false');
    } else {
      assert.equal(ui.pill.getAttribute('aria-disabled'), 'true');
    }
  });
}

test('an interrupted confirmed write never repeats and a later poll only restores status', async () => {
  const ui = await fixture(true, 'local');
  const activation = ui.pill.click();
  ui.dialogs[0].resolve(true);
  await step();
  ui.reply(1, payload(true, 'local'));
  await step();
  assert.deepEqual(ui.methods(), ['GET', 'GET', 'DELETE']);
  ui.requests[2].reject(new Error('The offline fixture lost the response'));
  await activation;
  assert.deepEqual(ui.methods(), ['GET', 'GET', 'DELETE']);
  assert.equal(ui.pill.getAttribute('aria-disabled'), 'true');
  const refresh = ui.poll();
  ui.reply(3, payload(true, 'local'));
  await refresh;
  assert.deepEqual(ui.methods(), ['GET', 'GET', 'DELETE', 'GET']);
  const next = ui.pill.click();
  assert.equal(ui.dialogs[1].options.okText, 'Resume work');
  ui.dialogs[1].resolve(false);
  await next;
  assert.deepEqual(ui.methods(), ['GET', 'GET', 'DELETE', 'GET']);
});

test('an observed stop-state round trip invalidates an open Resume review', async () => {
  const ui = await fixture(true, 'local');
  const original = ui.pill.click();
  assert.equal(ui.dialogs[0].options.okText, 'Resume work');
  for (const [index, active] of [[1, false], [2, true]]) {
    const refresh = ui.poll();
    ui.reply(index, payload(active, 'local'));
    await refresh;
    assert.equal(ui.pill.getAttribute('aria-pressed'), String(active));
  }
  ui.dialogs[0].resolve(true);
  await step();
  assert.ok(ui.methods().every((method) => method === 'GET'));
  if (ui.requests[3]) ui.reply(3, payload(true, 'local'));
  await step();
  assert.ok(ui.methods().every((method) => method === 'GET'));
  await original;
  const next = ui.pill.click();
  assert.equal(ui.dialogs.length, 2);
  assert.equal(ui.dialogs[1].options.okText, 'Resume work');
  ui.dialogs[1].resolve(false);
  await next;
  assert.ok(ui.methods().every((method) => method === 'GET'));
});
