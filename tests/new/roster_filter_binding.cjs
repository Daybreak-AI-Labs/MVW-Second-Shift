'use strict';

const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const {join} = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const dashboard = join(__dirname, '../../maverick_dashboard');
const template = readFileSync(join(dashboard, 'templates/external_agents.html'), 'utf8');
const enrollment = readFileSync(join(dashboard, 'static/second-shift-outside-agents.js'), 'utf8');
const filterSelector = '#xa-filters select';

function page() {
  const handlers = [];
  const document = {
    getElementById: () => null,
    addEventListener(type, fn) { if (type === 'change') handlers.push(fn); },
  };
  const context = vm.createContext({document});
  return {
    run(source, filename) { new vm.Script(source, {filename}).runInContext(context); },
    change(form, {name = 'level', inside = true, select = true} = {}) {
      const target = {name, form, matches: selector => selector === filterSelector && inside && select};
      handlers.forEach(handler => handler({target}));
    },
  };
}

function installCommonFilter(browser) {
  const candidates = [...template.matchAll(/<script\b([^>]*)>([\s\S]*?)<\/script>/g)]
    .filter(([, attributes, body]) => !/\bsrc\s*=/.test(attributes) && body.includes(filterSelector));
  assert.equal(candidates.length, 1, 'one native inline filter script, independent of enrollment loading');
  const [, attributes, body] = candidates[0];
  assert.match(attributes, /\bnonce="\{\{\s*csp_script_nonce\s*\}\}"/);
  browser.run(body, 'external_agents.html');
}

for (const manager of [false, true]) {
  test(`the ${manager ? 'manager' : 'read-only'} page submits its current roster filters once per select change`, () => {
    const browser = page();
    installCommonFilter(browser);
    if (manager) browser.run(enrollment, 'second-shift-outside-agents.js');
    const submissions = [];
    const original = {submit: () => submissions.push('original')};
    const replacement = {submit: () => submissions.push('replacement')};

    browser.change(original);
    assert.deepEqual(submissions, ['original']);
    browser.change(original, {name: 'platform'});
    assert.deepEqual(submissions, ['original', 'original']);
    browser.change(original, {name: 'budget', inside: false});
    browser.change(original, {name: 'other', select: false});
    assert.deepEqual(submissions, ['original', 'original']);

    // A confirmed enrollment replaces #xa-roster. The document listener must
    // use the changed select's current form without any reinstallation.
    browser.change(replacement);
    assert.deepEqual(submissions, ['original', 'original', 'replacement']);
    browser.change(replacement, {name: 'platform'});
    assert.deepEqual(submissions, ['original', 'original', 'replacement', 'replacement']);
  });
}

test('the deferred enrollment controller does not register its own filter submit behavior', () => {
  const browser = page();
  browser.run(enrollment, 'second-shift-outside-agents.js');
  let submitted = 0;
  browser.change({submit() { submitted++; }});
  assert.equal(submitted, 0);
  // The controller's form-only initialization also must not hide a duplicate.
  assert.equal(enrollment.includes(filterSelector), false);
});
