const test = require('node:test');
const assert = require('node:assert/strict');
const { appendEvent, suggestBaseName } = require('../extension/lib/trace');

function click(selector, timestamp) {
  return {
    type: 'click',
    timestamp: timestamp,
    tabId: 1,
    button: 'left',
    url: 'https://example.com/',
    target: { tag: 'button', preferred: { kind: 'css', selector: selector } },
  };
}

function fill(selector, value, timestamp, extra) {
  return Object.assign({
    type: 'fill',
    timestamp: timestamp,
    tabId: 1,
    url: 'https://example.com/',
    value: value,
    target: { tag: 'input', text: value, preferred: { kind: 'css', selector: selector } },
  }, extra);
}

test('startup navigation is not repeated when the load event arrives', function () {
  let events = appendEvent([], {
    type: 'navigation', url: 'https://example.com/login', trigger: 'record-start', tabId: 1, timestamp: 1000,
  });
  events = appendEvent(events, {
    type: 'navigation', url: 'https://example.com/login', trigger: 'link', tabId: 1, timestamp: 1100,
  });
  assert.equal(events.length, 1);
  assert.equal(events[0].followsAction, false);
});

test('a click makes the following navigation a continuation', function () {
  let events = appendEvent([], {
    type: 'navigation', url: 'https://example.com/', trigger: 'record-start', tabId: 1, timestamp: 1000,
  });
  events = appendEvent(events, click('a', 2000));
  events = appendEvent(events, {
    type: 'navigation', url: 'https://example.com/next', trigger: 'link', tabId: 1, timestamp: 2200,
  });
  assert.equal(events[2].followsAction, true);
});

test('typing a new address is its own navigation', function () {
  let events = appendEvent([], {
    type: 'navigation', url: 'https://example.com/', trigger: 'record-start', tabId: 1, timestamp: 1000,
  });
  events = appendEvent(events, click('a', 2000));
  events = appendEvent(events, {
    type: 'navigation', url: 'https://other.test/', trigger: 'typed', tabId: 1, timestamp: 2100,
  });
  assert.equal(events[2].followsAction, false);
});

test('reload of the same url is kept', function () {
  let events = appendEvent([], {
    type: 'navigation', url: 'https://example.com/', trigger: 'record-start', tabId: 1, timestamp: 1000,
  });
  events = appendEvent(events, {
    type: 'navigation', url: 'https://example.com/', trigger: 'reload', tabId: 1, timestamp: 5000,
  });
  assert.equal(events.length, 2);
  assert.equal(events[1].followsAction, false);
});

test('submit right after a click or Enter is dropped', function () {
  const form = { tag: 'form', preferred: { kind: 'id', selector: '#login' } };
  let events = appendEvent([], click('#login button', 1000));
  events = appendEvent(events, { type: 'submit', timestamp: 1050, tabId: 1, target: form });
  assert.equal(events.length, 1);

  events = appendEvent([], { type: 'key', key: 'Enter', timestamp: 1000, tabId: 1 });
  events = appendEvent(events, { type: 'submit', timestamp: 1100, tabId: 1, target: form });
  assert.equal(events.length, 1);

  events = appendEvent([], { type: 'key', key: 'Escape', timestamp: 1000, tabId: 1 });
  events = appendEvent(events, { type: 'submit', timestamp: 1100, tabId: 1, target: form });
  assert.equal(events[1].type, 'submit');
});

test('a focus click is absorbed by the fill that follows it', function () {
  let events = appendEvent([], click('input[name="email"]', 1000));
  events = appendEvent(events, fill('input[name="email"]', 'ada@example.com', 1200));
  assert.equal(events.length, 1);
  assert.equal(events[0].type, 'fill');
  assert.equal(events[0].value, 'ada@example.com');
});

test('later keystrokes replace the previous fill on the same field', function () {
  let events = appendEvent([], fill('#email', 'a', 1000));
  events = appendEvent(events, fill('#email', 'ada@example.com', 5000));
  assert.equal(events.length, 1);
  assert.equal(events[0].value, 'ada@example.com');
  assert.equal(events[0].id, 1);
});

test('password values are removed from the stored event', function () {
  const events = appendEvent([], fill('input[name="password"]', 'super-secret', 1000, {
    password: true,
    target: {
      tag: 'input',
      text: 'super-secret',
      accessibleName: 'super-secret',
      attributes: { type: 'password', value: 'super-secret' },
      preferred: { kind: 'role', role: 'textbox', name: 'super-secret', selector: 'role=textbox' },
    },
  }));
  const saved = JSON.stringify(events);
  assert.equal(saved.includes('super-secret'), false);
  assert.equal(events[0].password, true);
  assert.equal(events[0].value, undefined);
  assert.equal(events[0].target.attributes.value, undefined);
});

test('suggestBaseName uses the local clock', function () {
  const iso = '2026-12-20T16:00:00.000Z';
  const date = new Date(iso);
  const pad = function (value) { return String(value).padStart(2, '0'); };
  const expected = 'recording-'
    + date.getFullYear() + pad(date.getMonth() + 1) + pad(date.getDate())
    + '-' + pad(date.getHours()) + pad(date.getMinutes()) + pad(date.getSeconds());
  assert.equal(suggestBaseName(iso), expected);
});
