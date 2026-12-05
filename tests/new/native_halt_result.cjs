/* Exercise the native Agent controls stop result without any live requests. */
'use strict';

const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const source = fs.readFileSync(path.join(__dirname, '../../maverick_dashboard/static/second-shift-agent-control-plane.js'), 'utf8');
function extract(from, to) {
  const start = source.indexOf(from);
  const end = source.indexOf(to, start);
  assert.ok(start !== -1 && end > start, 'The native Agent controls still contain ' + from);
  return source.slice(start, end);
}
const controller = [
  extract('function fail(message)', 'var VERB_LABELS'),
  extract('function plainFailure(', 'function isReviewedFleetVerb('),
  extract('function haltPayloadComplete(', 'document.getElementById("acp-refresh").addEventListener'),
].join('\n');

const auditHeader = 'X-Second-Shift-Audit-Written';
const halt = (scope, active, cluster = active) => ({scope, active, ...(scope === 'cluster' ? {cluster_halt: cluster} : {})});
const result = (status, audit, text = '') => new Response(text || null, {
  status, headers: audit === null ? {} : {[auditHeader]: audit},
});

function fixture(scope, mutation, observed, ready = true) {
  const calls = [];
  const reports = [];
  const statuses = Array.isArray(observed) ? observed.slice() : [observed];
  const sandbox = {
    apiBase: '/api/v1/agent-control-plane', AbortController, TextDecoder,
    setTimeout: () => 1, clearTimeout() {}, requestTimeoutMs: 15000, maxResponseBytes: 1024 * 1024,
    maxAnnouncedErrorChars: 1000, haltScope: scope, haltAuthorityReady: ready,
    controlPlaneReady: true, planeApplied: 0, planeRequested: 0, planeRefreshPromise: null,
    desiredRosterOffset: 0, planeLastResult: null, rosterLimit: 100, rosterOffset: 0,
    document: {getElementById: () => ({})}, updateRuntimeControls() {}, setMark() {},
    validatePlaneSnapshot: (value) => value, applyStatus() {}, applyRoster() {},
    show: (message, data, ticket) => { reports.push({message, data, ticket}); return true; },
    async fetch(url, options) {
      const method = options.method || 'GET';
      calls.push({url, method, cache: options.cache});
      if (url === '/api/v1/agent-control-plane/snapshot?limit=100&offset=0') {
        return new Response('{"status":{},"agents":[]}', {status: 200});
      }
      assert.equal(url, '/api/v1/halt');
      if (method !== 'GET') {
        const reply = await mutation;
        if (reply instanceof Error) throw reply;
        return reply;
      }
      assert.ok(statuses.length, 'Unexpected additional status request');
      const latest = await statuses.shift();
      if (latest instanceof Error) throw latest;
      return latest instanceof Response ? latest : new Response(JSON.stringify(latest), {status: 200});
    },
  };
  sandbox.window = sandbox;
  vm.runInNewContext(controller, sandbox);
  return {
    calls, reports, startRefresh: () => sandbox.refreshPlane(0),
    run: (stop) => sandbox.changeHalt(stop, stop ? 'Synthetic reason' : undefined, 17),
  };
}

function assertReport(ui, action, current, audit) {
  const haltCalls = ui.calls.filter((call) => call.url === '/api/v1/halt');
  assert.deepEqual(haltCalls.map((call) => call.method), [action, 'GET']);
  assert.equal(ui.reports.length, 1);
  const {message, data, ticket} = ui.reports[0];
  assert.equal(ticket, 17);
  assert.doesNotMatch(message, /did not go through|all agents are stopped|agents can work again/i);
  assert.equal(data.current_stop_state, current);
  assert.equal(data.audit_receipt, audit);
  assert.equal(haltCalls[1].cache, 'no-store');
  assert.doesNotMatch(JSON.stringify(data), /Synthetic private diagnostic/);
  return message;
}

for (const stop of [true, false]) {
  test(`a strict audit refusal does not contradict the latest ${stop ? 'armed' : 'clear'} state`, async () => {
    const detail = stop
      ? 'halt is armed, but the required control-plane audit was refused'
      : 'halt was cleared, but the required control-plane audit was refused';
    const ui = fixture('local', result(503, null, JSON.stringify({detail})), halt('local', stop));
    await ui.run(stop);
    const message = assertReport(ui, stop ? 'POST' : 'DELETE', stop ? 'armed' : 'clear', 'unknown');
    assert.match(message, stop ? /currently on/i : /currently off/i);
    assert.match(message, /could not confirm.*installation-wide audit record/i);
    assert.match(message, /requested change was not confirmed/i);
  });
}

test('a sign-in or permission refusal still directs the operator to check their access', async () => {
  const ui = fixture('local', result(403, null, '{"detail":"Synthetic private diagnostic"}'), halt('local', true));
  await ui.run(false);
  const message = assertReport(ui, 'DELETE', 'armed', 'unknown');
  assert.match(message, /sign in again or check your permission/i);
  assert.doesNotMatch(message, /Synthetic private diagnostic/);
});

test('a second-factor refusal asks for a fresh sign-in without exposing the header value', async () => {
  const rejected = new Response('{"detail":"Synthetic private diagnostic"}', {
    status: 403, headers: {'X-Reauthenticate': '/auth/sign-in?synthetic-private-return'},
  });
  const ui = fixture('local', rejected, halt('local', true));
  await ui.run(false);
  const message = assertReport(ui, 'DELETE', 'armed', 'unknown');
  assert.match(message, /sign in again with your second factor/i);
  assert.doesNotMatch(JSON.stringify(ui.reports), /synthetic-private-return|Synthetic private diagnostic/);
});

test('a fail-soft audit result reports missing audit separately from a confirmed cluster stop', async () => {
  const ui = fixture('cluster', result(204, 'false'), halt('cluster', true));
  await ui.run(true);
  const message = assertReport(ui, 'POST', 'armed', 'not_written');
  assert.match(message, /currently on/i);
  assert.match(message, /installation-wide audit record was not written/i);
});

test('an audited failed request is not proof that work was stopped everywhere', async () => {
  const ui = fixture('cluster', result(503, 'true', '{"detail":"Synthetic private diagnostic"}'), halt('cluster', true, false));
  await ui.run(true);
  const message = assertReport(ui, 'POST', 'partial', 'written');
  assert.match(message, /not confirmed everywhere/i);
  assert.match(message, /audit recorded the result of this request in the installation-wide trail/i);
  assert.doesNotMatch(message, /Synthetic private diagnostic/);
});

test('an unexpected current state is reported as current, without attributing it to the request', async () => {
  const ui = fixture('cluster', result(204, 'true'), halt('cluster', false));
  await ui.run(true);
  const message = assertReport(ui, 'POST', 'clear', 'written');
  assert.match(message, /currently off/i);
  assert.match(message, /audit recorded the result of this request/i);
});

for (const [why, observed] of [
  ['an authority failure', new Response('{}', {status: 503})],
  ['an incomplete cluster state', {scope: 'cluster', active: true}],
  ['a different scope', halt('local', true)],
]) {
  test(`${why} leaves current state unknown without erasing a received receipt`, async () => {
    const ui = fixture('cluster', result(204, 'true'), observed);
    await ui.run(false);
    const message = assertReport(ui, 'DELETE', 'unknown', 'written');
    assert.match(message, /could not check the current emergency stop state/i);
    assert.match(message, /audit recorded the result of this request/i);
  });
}

test('a lost mutation response is not retried and cannot acquire an audit receipt from the status read', async () => {
  const ui = fixture('local', new Error('Synthetic private diagnostic'), result(200, 'true', '{"scope":"local","active":false}'));
  await ui.run(false);
  const message = assertReport(ui, 'DELETE', 'clear', 'unknown');
  assert.match(message, /currently off/i);
  assert.match(message, /could not confirm.*audit record/i);
  assert.doesNotMatch(message, /Synthetic private diagnostic/);
});

test('the received audit header is independent of error body parsing', async () => {
  const ui = fixture('local', result(503, 'true', 'not JSON'), halt('local', true));
  await ui.run(false);
  const message = assertReport(ui, 'DELETE', 'armed', 'written');
  assert.match(message, /audit recorded the result of this request/i);
});

for (const value of [null, 'true, false']) {
  test(`a ${value === null ? 'missing' : 'noncanonical'} receipt is unknown even on 204`, async () => {
    const ui = fixture('local', result(204, value), halt('local', false));
    await ui.run(false);
    assert.match(assertReport(ui, 'DELETE', 'clear', 'unknown'), /could not confirm.*audit record/i);
  });
}

test('a status refresh started before the mutation reply cannot describe its result', async () => {
  let releaseEarlier;
  const earlier = new Promise((resolve) => { releaseEarlier = resolve; });
  let finishWrite;
  const response = new Promise((resolve) => { finishWrite = resolve; });
  const ui = fixture('local', response, [earlier, halt('local', false)]);
  const mutation = ui.run(false);
  const refresh = ui.startRefresh();
  await new Promise(setImmediate);
  finishWrite(result(204, 'true'));
  await new Promise(setImmediate);
  assert.equal(ui.reports.length, 0);
  releaseEarlier(halt('local', true));
  await Promise.all([refresh, mutation]);
  assert.deepEqual(ui.calls.filter((call) => call.url === '/api/v1/halt').map((call) => call.method), ['DELETE', 'GET', 'GET']);
  assert.equal(ui.reports[0].data.current_stop_state, 'clear');
  assert.equal(ui.reports[0].data.audit_receipt, 'written');
});

test('a refused initial status still prevents any action', async () => {
  const ui = fixture('local', null, null, false);
  await assert.rejects(ui.run(true), /nothing was sent/i);
  assert.deepEqual(ui.calls, []);
});
