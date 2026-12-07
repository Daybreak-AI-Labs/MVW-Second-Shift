/* Check the shared key controller without a browser, service, or network. */
'use strict';

const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const source = fs.readFileSync(path.join(__dirname, '../../maverick_dashboard/static/second-shift-external-agent-key.js'), 'utf8');
const base = '/api/v1/external-agents/fixture-agent/credentials';
const expected = '/approvals?review=57#approval-57';
const approvedReceipt = {id: 'fixture-agent', surface: 'rest', approval_id: 57, status: 'approved'};
const flush = () => new Promise(resolve => setImmediate(resolve));

function view(args = {}) {
  const calls = [], listeners = new Map(), storage = new Map();
  function element() {
    const attrs = new Map(), events = new Map();
    return {
      isConnected: true, disabled: false, hidden: false, textContent: '',
      addEventListener(name, handler) { events.set(name, handler); },
      fire(name) { events.get(name)(); },
      setAttribute(name, value) { attrs.set(name, value); },
      removeAttribute(name) { attrs.delete(name); },
      get href() { return attrs.get('href') ?? null; },
      set href(value) { this.setAttribute('href', value); },
      focus() {}, append(...items) { this.children = items; },
      insertAdjacentElement(_, child) { this.child = child; },
    };
  }
  const button = element();
  const agent = {id: 'fixture-agent', label: 'Synthetic service'};
  const key = 'second-shift.access-key-approval:fixture-workspace:fixture-agent:rest';
  if (args.saved !== undefined) storage.set(key, args.saved);
  const context = {URLSearchParams,
    sessionStorage: {getItem: name => storage.get(name) ?? null,
      setItem: (name, value) => storage.set(name, value), removeItem: name => storage.delete(name)},
    document: {readyState: 'complete', createElement: element, querySelector: () => ({content: 'fixture-workspace'}),
      querySelectorAll: selector => selector.startsWith('[data-xa-mint]') ? [button] : [],
      getElementById: () => null, addEventListener: (name, handler) => listeners.set(name, handler)},
    window: {addEventListener() {}, crypto: {getRandomValues: bytes => bytes.fill(0)},
      async mvConfirm() { return args.confirm !== false; },
      async mvFetchJSON(url, options) {
        calls.push([options.method || 'GET', url]);
        if (url === base && options.method === 'POST') {
          throw Object.assign(new Error('Synthetic pending response'), {status: 409, payload: args.pending});
        }
        assert.equal(url, base + '/approval?surface=rest&approval_id=57');
        return args.lookup;
      },
    },
  };
  vm.runInNewContext(source, context);
  context.window.xaBindAccessKey(button, () => agent, () => assert.fail('review must not expose a credential'));
  return {button, link: button.child.children[1], calls, invalidate: () => listeners.get('second-shift:authority-changed')()};
}

test('a confirmed pending key approval points at only its native review', async () => {
  const ui = view({pending: {status: 'approval_required', approval_id: 57}});
  ui.button.fire('click');
  await flush();
  assert.equal(ui.link.hidden, false);
  assert.equal(ui.link.textContent, 'Open approval #57');
  assert.equal(ui.link.href, expected);
  assert.deepEqual(ui.calls, [['POST', base]]);
  ui.invalidate();
  assert.equal(ui.link.href, null);
});

test('a saved reference is not a link until readback confirms the exact key request is pending', async () => {
  const exact = view({saved: '57', lookup: {...approvedReceipt, status: 'pending'}});
  assert.equal(exact.link.href, null);
  await flush();
  assert.equal(exact.link.href, expected);
  assert.deepEqual(exact.calls, [['GET', base + '/approval?surface=rest&approval_id=57']]);
  for (const lookup of [approvedReceipt, {...approvedReceipt, status: 'denied'},
    {...approvedReceipt, status: 'pending', id: 'other-agent'}, {...approvedReceipt, status: 'pending', surface: 'mcp'}]) {
    const refused = view({saved: '57', lookup});
    await flush();
    assert.equal(refused.link.hidden, true);
    assert.equal(refused.link.href, null);
  }
});

test('invalid IDs, other receipt states, and cancel expose no key approval link', async () => {
  for (const pending of [{status: 'approval_required', approval_id: '57'},
    {status: 'approval_required', approval_id: 2147483648}, {status: 'audit_pending', approval_id: 57}]) {
    const refused = view({pending});
    refused.button.fire('click');
    await flush();
    assert.equal(refused.link.hidden, true);
    assert.equal(refused.link.href, null);
  }
  const canceled = view({confirm: false});
  canceled.button.fire('click');
  await flush();
  assert.equal(canceled.link.href, null);
  assert.deepEqual(canceled.calls, []);
});
