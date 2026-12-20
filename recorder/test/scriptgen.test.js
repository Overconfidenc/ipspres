const test = require('node:test');
const assert = require('node:assert/strict');
const { generateScript } = require('../extension/lib/scriptgen');

const SECRET = 'super-secret-should-not-appear';

function target(preferred, extra) {
  return Object.assign({ tag: 'input', text: '', attributes: {}, preferred: preferred }, extra);
}

test('a session becomes a Playwright test', function () {
  const script = generateScript({
    version: 1,
    startedAt: '2026-12-20T16:00:00.000Z',
    events: [
      { id: 1, type: 'navigation', url: 'https://example.com/login', followsAction: false },
      {
        id: 2,
        type: 'fill',
        value: 'ada@example.com',
        target: target(
          { kind: 'testid', testId: 'email', selector: '[data-testid="email"]' },
          { accessibleName: 'Email' },
        ),
      },
      {
        id: 3,
        type: 'fill',
        password: true,
        value: SECRET,
        target: target(
          { kind: 'name', selector: 'input[name="password"]' },
          { attributes: { type: 'password', name: 'password' } },
        ),
      },
      {
        id: 4,
        type: 'select',
        value: 'ru',
        target: target({ kind: 'id', selector: '#country' }, { tag: 'select', attributes: { id: 'country' } }),
      },
      {
        id: 5,
        type: 'click',
        button: 'left',
        target: {
          tag: 'button',
          text: 'Sign in',
          preferred: { kind: 'role', role: 'button', name: 'Sign in', selector: 'role=button[name="Sign in"]' },
        },
      },
      { id: 6, type: 'navigation', url: 'https://example.com/home', followsAction: true },
      {
        id: 7,
        type: 'key',
        key: 'Escape',
        target: { tag: 'body', preferred: { kind: 'css', selector: 'body' } },
      },
    ],
  });

  assert.equal(script, [
    "import { test } from '@playwright/test';",
    '',
    '// Recorded session (2026-12-20T16:00:00.000Z).',
    '// Password fields are not stored. Set RECORDER_PASSWORD before replaying.',
    '',
    "test('recorded session', async ({ page }) => {",
    '  await page.goto("https://example.com/login");',
    '  // fill input "Email"',
    '  await page.getByTestId("email").fill("ada@example.com");',
    '  // Password field was filled; value is not recorded.',
    '  await page.locator("input[name=\\"password\\"]").fill(process.env.RECORDER_PASSWORD ?? \'\');',
    '  // select "country"',
    '  await page.locator("#country").selectOption("ru");',
    '  // click button "Sign in"',
    '  await page.getByRole("button", { name: "Sign in", exact: true }).click();',
    '  await page.waitForURL((location) => location.href === "https://example.com/home");',
    '  // key body',
    '  await page.locator("body").press("Escape");',
    '});',
    '',
  ].join('\n'));
  assert.equal(script.includes(SECRET), false);
});

test('password values are omitted even when the event forgot the flag', function () {
  const script = generateScript({
    events: [
      {
        type: 'fill',
        value: SECRET,
        inputType: 'text',
        target: target(
          { kind: 'css', selector: '#pw' },
          { attributes: { type: 'text', autocomplete: 'current-password' } },
        ),
      },
    ],
  });
  assert.equal(script.includes(SECRET), false);
  assert.match(script, /process\.env\.RECORDER_PASSWORD \?\? ''/);
});

test('query strings are matched exactly, not as globs', function () {
  const script = generateScript({
    events: [
      { type: 'navigation', url: 'https://example.com/start', followsAction: false },
      { type: 'navigation', url: 'https://example.com/search?q=a&x=1', followsAction: true },
    ],
  });
  assert.match(script, /page\.goto\("https:\/\/example\.com\/start"\)/);
  assert.match(script, /waitForURL\(\(location\) => location\.href === "https:\/\/example\.com\/search\?q=a&x=1"\)/);
  assert.doesNotMatch(script, /waitForURL\("https:/);
});

test('clicks, keys, selects, files, and submits keep their options', function () {
  const script = generateScript({
    events: [
      {
        type: 'click',
        button: 'right',
        modifiers: ['Control'],
        target: target({ kind: 'id', selector: '#menu' }, { tag: 'button', text: 'Menu' }),
      },
      { type: 'key', key: 'Enter', modifiers: ['Control'] },
      { type: 'key', key: 'A', modifiers: ['Shift'], target: target({ kind: 'id', selector: '#q' }) },
      {
        type: 'select',
        values: ['a', 'b'],
        target: target({ kind: 'id', selector: '#tags' }, { tag: 'select' }),
      },
      { type: 'file', target: target({ kind: 'css', selector: 'input[type="file"]' }) },
      { type: 'submit', target: target({ kind: 'id', selector: '#login' }, { tag: 'form' }) },
      { type: 'navigation', url: 'chrome://settings', followsAction: false },
      { type: 'dance' },
    ],
  });
  assert.match(script, /#menu"\)\.click\(\{ button: "right", modifiers: \["Control"\] \}\)/);
  assert.match(script, /page\.keyboard\.press\("Control\+Enter"\)/);
  assert.match(script, /page\.locator\("#q"\)\.press\("A"\)/);
  assert.doesNotMatch(script, /Shift\+A/);
  assert.match(script, /selectOption\(\["a","b"\]\)/);
  assert.match(script, /File input was used/);
  assert.match(script, /form\.requestSubmit\(\)/);
  assert.match(script, /Skipped a non-replayable URL "chrome:\/\/settings"/);
  assert.match(script, /Skipped unsupported event "dance"/);
});

test('fill values are escaped and an empty trace is still valid', function () {
  const script = generateScript({
    events: [{
      type: 'fill',
      value: 'say "hi"\nnext',
      target: target({ kind: 'testid', testId: 'q' }),
    }],
  });
  assert.match(script, /getByTestId\("q"\)\.fill\("say \\"hi\\"\\nnext"\)/);
  const empty = generateScript({ events: [] });
  assert.match(empty, /Nothing was recorded/);
  assert.match(empty, /test\('recorded session'/);
});
