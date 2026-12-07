/* Check the installed controller's approval links without any app or network. */
'use strict';

const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const source = fs.readFileSync(path.join(__dirname, '../../maverick_dashboard/static/second-shift-workspace-copilot.js'), 'utf8');
const lookup = '/api/v1/workspace-copilot/approval';
const id = 57;
const fragment = '/approvals#approval-' + id;
const exact = '/approvals?review=' + id + '#approval-' + id;
const revision = 'b'.repeat(64);

function element() {
  const listeners = new Map();
  const attributes = new Map();
  return {
    dataset: {}, hidden: false, classList: {toggle() {}}, value: '', textContent: '',
    addEventListener(type, handler) { listeners.set(type, handler); },
    setAttribute(name, value) { attributes.set(name, value); },
    getAttribute(name) { return attributes.get(name) ?? null; },
    removeAttribute(name) { attributes.delete(name); },
    get href() { return this.getAttribute('href'); },
    set href(value) { this.setAttribute('href', value); },
    focus() {}, append() {}, prepend() {}, remove() {},
    dispatch(type) { return listeners.get(type)({preventDefault() {}}); },
  };
}

function fixture(reply, confirmation = null) {
  const names = new Map();
  const calls = [], dialogs = [];
  const optional = new Set(['setting', 'kind', 'warning-days', 'isolation']);
  function get(key) {
    if (!names.has(key)) names.set(key, element());
    return names.get(key);
  }
  const find = get('find');
  find.dataset.defaultKind = 'approval';
  find.querySelector = () => get('find-submit');
  get('mv-form').showModal = () => {};
  const context = {
    document: {
      getElementById(name) {
        const key = name.replace(/^workspace-copilot-/, '');
        return optional.has(key) || key.startsWith('mvf-') ? null : get(key);
      },
      addEventListener() {}, createElement: element,
    },
    URLSearchParams,
    window: {
      location: {origin: 'http://127.0.0.1'},
      async mvForm(heading) { dialogs.push(heading); return confirmation; },
      async mvFetchJSON(url, options) {
        const method = options.method || 'GET';
        calls.push({url, method, body: options.body ? JSON.parse(JSON.stringify(options.body)) : undefined});
        if (url === lookup + '?approval_id=' + id && method === 'GET') return reply;
        assert.equal(url, lookup + '/approve');
        assert.equal(method, 'POST');
        const headers = new Map([
          ['X-Second-Shift-Decision-Id', 'approval-v1-' + 'a'.repeat(64)],
          ['X-Second-Shift-Approval-Audit', 'delivered'],
          ['X-Second-Shift-Approval-State', 'approved'],
        ]);
        return {status: 204, headers};
      },
    },
  };
  vm.runInNewContext(source, context);
  return {
    get, calls, dialogs,
    async find(value = String(id)) {
      get('id').value = value;
      await find.dispatch('submit');
    },
  };
}

const summary = () => ({id, href: fragment, label: 'Review contract', target: 'Vendor contract A', risk: 'medium'});
const pending = () => ({...summary(), approval: {
  review_revision: revision,
  summary: 'Review the requested contract.',
  acknowledgement_required: false,
  typed_confirmation_required: false,
  approved_count: 0,
  approvals_required: 1,
}});

test('a verified approval with the legacy API fragment opens the one-card native review', async () => {
  const response = Object.freeze(summary());
  const ui = fixture(response);
  await ui.find();
  assert.equal(ui.get('open').href, exact);
  assert.equal(ui.get('open').textContent, 'Open approval');
  assert.equal(ui.get('record').hidden, false);
  assert.equal(ui.get('identity').textContent, 'Request #57 · Medium risk');
  assert.equal(response.href, fragment, 'The API response itself keeps its established link');
  assert.deepEqual(ui.calls.map(call => [call.method, call.url]), [['GET', lookup + '?approval_id=57']]);
});

test('a mismatched ID or unrecognized API link does not expose a native review link', async () => {
  for (const invalid of [{...summary(), id: id + 1}, {...summary(), href: exact},
                         {...summary(), href: '/approvals#approval-58'}]) {
    const ui = fixture(invalid);
    await ui.find();
    assert.equal(ui.get('open').href, null);
    assert.equal(ui.get('record').hidden, true);
    assert.equal(ui.calls.length, 1);
  }
  for (const value of ['0', '057', '#approval-57', '2147483648']) {
    const ui = fixture(summary());
    await ui.find(value);
    assert.equal(ui.get('open').href, null);
    assert.equal(ui.calls.length, 0);
  }
});

test('an in-panel cancel writes nothing and a signed decision still opens the full queue', async () => {
  const canceled = fixture(pending());
  await canceled.find();
  assert.equal(canceled.get('approve').hidden, false);
  await canceled.get('approve').dispatch('click');
  await new Promise(resolve => setImmediate(resolve));
  assert.deepEqual(canceled.dialogs, ['Approve request #57?']);
  assert.equal(canceled.calls.length, 1);
  assert.equal(canceled.get('open').href, exact);

  const confirmed = fixture(pending(), {});
  await confirmed.find();
  await confirmed.get('approve').dispatch('click');
  await new Promise(resolve => setImmediate(resolve));
  assert.deepEqual(confirmed.dialogs, ['Approve request #57?']);
  assert.deepEqual(confirmed.calls.slice(1), [{
    url: lookup + '/approve', method: 'POST',
    body: {approval_id: id, review_revision: revision, confirmed: true},
  }]);
  assert.equal(confirmed.get('open').href, '/approvals');
  assert.equal(confirmed.get('open').textContent, 'Open approvals');
  assert.equal(confirmed.get('approve').hidden, true);
});
