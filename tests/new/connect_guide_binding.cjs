'use strict';

const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const {join} = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const template = readFileSync(join(__dirname, '../../maverick_dashboard/templates/_connect_guide.html'), 'utf8');
const scripts = [...template.matchAll(/<script\b[^>]*>([\s\S]*?)<\/script>/g)];
assert.equal(scripts.length, 1, 'exercise the actual native guide script');
const script = new vm.Script(scripts[0][1], {filename: '_connect_guide.html'});

function setup(bindAccessKey) {
  const requests = [], delays = [], handlers = new Map();
  let focused = false;
  // In the read-only guide this is disabled by the server. In the manager
  // case the same disabled flag can be temporary while a receipt is checked.
  const key = {disabled: true};
  function guide(platform) {
    return {
      hidden: true,
      getAttribute: name => name === 'data-guide-for' ? platform : null,
      querySelector(selector) {
        if (selector === 'h3') return {textContent: platform};
        if (selector === '[data-xa-guide-key]') return key;
        return null;
      },
    };
  }
  const selected = guide('foundry'), fallback = guide('custom');
  const panel = {
    hidden: true, dataset: {}, addEventListener() {},
    querySelectorAll: selector => selector === '[data-guide-for]' ? [selected, fallback] : [],
    querySelector: selector => selector === '[data-guide-for]:not([hidden])'
      ? [selected, fallback].find(item => !item.hidden) : null,
    focus() { focused = true; }, scrollIntoView() {},
  };
  const elements = new Map([
    ['xa-connect', panel], ['xa-connect-status', {}], ['xa-connect-again', {addEventListener() {}}],
    ['xa-connect-close', {dataset: {}, addEventListener() {}}], ['xa-connect-name', {}],
    ['xa-connect-agent-id', {}], ['xa-connect-added', {}], ['xa-connect-platform', {}],
  ]);
  const document = {
    getElementById: id => elements.get(id),
    addEventListener: (type, handler) => handlers.set(type, handler),
  };
  const window = {
    async mvFetchJSON(url, options) {
      requests.push({url, method: options.method || 'GET', accept: options.headers.Accept, body: options.body});
      return {level: 'added'};
    },
  };
  if (bindAccessKey) window.xaBindAccessKey = bindAccessKey;
  script.runInNewContext({document, window, setTimeout(_callback, delay) { delays.push(delay); return 1; }, clearTimeout() {}});
  function clickConnection() {
    const button = {dataset: {xaConnect: 'test-agent', xaLabel: 'Test agent', xaPlatform: 'foundry'}};
    handlers.get('click')({target: {closest: selector => selector === '[data-xa-connect]' ? button : null}});
  }
  return {
    clickConnection, key,
    async assertOpened() {
      await new Promise(resolve => setImmediate(resolve));
      assert.equal(panel.hidden, false);
      assert.equal(selected.hidden, false);
      assert.equal(fallback.hidden, true);
      assert.equal(focused, true);
      assert.equal(elements.get('xa-connect-name').textContent, 'Test agent');
      assert.equal(elements.get('xa-connect-agent-id').textContent, 'Agent ID test-agent');
      assert.deepEqual(requests, [{url: '/api/v1/external-agents/test-agent/connection', method: 'GET',
        accept: 'application/json', body: undefined}]);
      assert.deepEqual(delays, [4000]);
    },
  };
}

test('read-only Check connection opens the exact guide and begins read-only polling without a key binder', async () => {
  const viewer = setup();
  viewer.clickConnection();
  await viewer.assertOpened();
  assert.equal(viewer.key.disabled, true);
});

test('the manager key binder still runs when a guide button is temporarily disabled', async () => {
  const bindings = [];
  const manager = setup((key, target) => bindings.push({key, id: target().id, label: target().label}));
  manager.clickConnection();
  await manager.assertOpened();
  assert.deepEqual(bindings, [{key: manager.key, id: 'test-agent', label: 'Test agent'}]);
});
