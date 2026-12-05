/* Exercise the nonce-bearing native My agents anchor script with a fake DOM. */
'use strict';

const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const partial = fs.readFileSync(path.join(__dirname, '../../maverick_dashboard/templates/_my_agents_anchor.html'), 'utf8');
const script = partial.match(/<script id="my-agents-anchor" nonce="\{\{ csp_script_nonce \}\}">([\s\S]*?)<\/script>/);
assert.ok(script, 'the production script is inline and uses the page nonce');

const id = 'support.own_7';
const anchor = 'agent-' + id;
const title = anchor + '-title';
const hash = '#' + anchor;

function fixture(fragment, {present = true, section = true, ownerId = id, named = true,
                            headingPresent = true, contained = true, headingType = true} = {}) {
  const listeners = new Map(), frames = [], actions = [], reads = [];
  const location = {hash: fragment};
  const heading = {
    matches(selector) { return headingType && selector === 'h2[tabindex="-1"]'; },
    focus(options) { actions.push(['focus', {...options}]); },
    scrollIntoView(options) { actions.push(['scroll', {...options}]); },
  };
  const card = {
    matches(selector) { return section && selector === 'section[data-agent]'; },
    dataset: {agent: ownerId},
    getAttribute(name) { return named && name === 'aria-labelledby' ? title : null; },
    contains(node) { return contained && node === heading; },
  };
  vm.runInNewContext(script[1], {
    window: {
      location,
      addEventListener(name, callback, options = {}) { listeners.set(name, {callback, options}); },
      requestAnimationFrame(callback) { frames.push(callback); },
      fetch() { assert.fail('native anchor must not make a request'); },
    },
    document: {
      getElementById(identity) {
        reads.push(identity);
        if (identity === anchor && present) return card;
        if (identity === title && headingPresent) return heading;
        return null;
      },
    },
  });
  return {
    location, frames, actions, reads,
    emit(name, event = {}) {
      const listener = listeners.get(name);
      if (!listener) return;
      if (listener.options.once) listeners.delete(name);
      listener.callback(event);
    },
    frame() { frames.splice(0).forEach(callback => callback()); },
  };
}

test('one fresh load frames the exact native owner heading after scroll restoration', () => {
  const nav = fixture(hash);
  assert.deepEqual(nav.actions, []);
  nav.emit('load');
  assert.deepEqual(nav.actions, []);
  assert.equal(nav.frames.length, 1);
  nav.frame();
  assert.deepEqual(nav.reads, [anchor, title]);
  assert.deepEqual(nav.actions, [['focus', {preventScroll: true}], ['scroll', {block: 'center'}]]);
  nav.emit('load');
  nav.emit('pageshow', {persisted: true});
  nav.frame();
  assert.equal(nav.actions.length, 2);
});

test('noncanonical fragments and browser restores never choose another heading', () => {
  for (const bad of ['', '#agent-', '#agent-Support', '#agent-support%2eown_7', '#agent-support/own',
    '#agent-support.own_7-title\n', hash + '\n', '#agent-' + 'a'.repeat(65)]) {
    const nav = fixture(bad);
    nav.emit('load');
    nav.frame();
    assert.deepEqual(nav.actions, [], bad);
    assert.deepEqual(nav.reads, [], bad);
  }
  const restored = fixture(hash);
  restored.emit('pageshow', {persisted: true});
  restored.emit('hashchange');
  restored.frame();
  assert.deepEqual(restored.actions, []);
  assert.deepEqual(restored.reads, []);
});

test('no focus fallback for absent, mismatched or uncontained markup', () => {
  for (const variant of [{present: false}, {section: false}, {ownerId: 'another'}, {named: false},
    {headingPresent: false}, {contained: false}, {headingType: false}]) {
    const nav = fixture(hash, variant);
    nav.emit('load');
    nav.frame();
    assert.deepEqual(nav.actions, [], JSON.stringify(variant));
  }
});

test('a hash changed before the frame does not focus the old target', () => {
  const nav = fixture(hash);
  nav.emit('load');
  nav.location.hash = '#agent-newer';
  nav.frame();
  assert.deepEqual(nav.actions, []);
  assert.deepEqual(nav.reads, []);
});
