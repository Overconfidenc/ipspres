// Builds a Playwright script from selectors taken off the fixture page, then replays it.
const fs = require('fs');
const path = require('path');
const { spawn } = require('child_process');
const { startFixtureServer } = require('./fixture-server');
const { appendEvent } = require('../extension/lib/trace');
const { generateScript } = require('../extension/lib/scriptgen');

const root = path.resolve(__dirname, '..');
const outDir = path.join(root, '.replay-out');
const secret = 'recorded-secret';

function push(events, event) {
  return appendEvent(events, event);
}

async function main() {
  const { chromium } = require('playwright');
  const fixture = await startFixtureServer(path.join(root, 'fixtures'));
  const browser = await chromium.launch({ channel: 'chrome', headless: true });
  try {
    const page = await browser.newPage();
    const indexUrl = fixture.origin + '/index.html';
    const doneUrl = fixture.origin + '/done.html?from=login';
    await page.goto(indexUrl);
    await page.addScriptTag({ path: path.join(root, 'extension/lib/selectors.js') });
    const facts = await page.evaluate(function () {
      const password = document.querySelector('[data-testid="password"]');
      password.value = 'recorded-secret';
      const pick = function (selector) {
        return window.RR.collectFacts(document.querySelector(selector));
      };
      return {
        email: pick('[data-testid="email"]'),
        notes: pick('input[name="notes"]'),
        password: pick('[data-testid="password"]'),
        passwordRead: window.RR.readControlValue(password),
        country: pick('#country'),
        details: pick('#details'),
        signIn: pick('button[type="submit"]'),
        token: pick('input[name="token"]'),
        more: pick('a[href="done.html"]'),
      };
    });

    assertKind(facts.email, 'testid');
    assertKind(facts.notes, 'name');
    assertKind(facts.password, 'testid');
    assertKind(facts.country, 'id');
    assertKind(facts.details, 'id');
    assertKind(facts.signIn, 'role');
    assertKind(facts.token, 'name');
    assertKind(facts.more, 'role');
    if (JSON.stringify(facts.password).includes(secret) || facts.passwordRead.value) {
      throw new Error('Password value leaked into the snapshot: ' + JSON.stringify(facts.passwordRead));
    }
    if (facts.signIn.preferred.name !== 'Sign in') {
      throw new Error('Unexpected sign-in name: ' + JSON.stringify(facts.signIn.preferred));
    }
    if (String(facts.token.preferred.selector).includes(':r1:') || String(facts.token.cssPath).includes(':r1:')) {
      throw new Error('Dynamic id leaked into the token selector: ' + JSON.stringify(facts.token));
    }

    const tab = { tabId: 1 };
    let events = [];
    const at = function (offset) { return 10_000 + offset; };
    events = push(events, Object.assign({ type: 'navigation', url: indexUrl, trigger: 'record-start', timestamp: at(0) }, tab));
    events = push(events, Object.assign({ type: 'fill', url: indexUrl, timestamp: at(100), value: 'ada@example.com', target: facts.email }, tab));
    events = push(events, Object.assign({ type: 'fill', url: indexUrl, timestamp: at(200), value: 'hello', target: facts.notes }, tab));
    events = push(events, Object.assign({
      type: 'fill', url: indexUrl, timestamp: at(300), password: true, value: secret, target: facts.password, inputType: 'password',
    }, tab));
    events = push(events, Object.assign({ type: 'select', url: indexUrl, timestamp: at(400), value: 'ru', target: facts.country }, tab));
    events = push(events, Object.assign({ type: 'click', url: indexUrl, timestamp: at(500), button: 'left', target: facts.details }, tab));
    events = push(events, Object.assign({
      type: 'navigation', url: indexUrl + '#details', trigger: 'pushState', timestamp: at(600),
    }, tab));
    events = push(events, Object.assign({
      type: 'click', url: indexUrl + '#details', timestamp: at(700), button: 'left', target: facts.signIn,
    }, tab));
    events = push(events, Object.assign({
      type: 'navigation', url: doneUrl, trigger: 'form_submit', timestamp: at(800),
    }, tab));

    const trace = { version: 1, startedAt: '2026-12-20T16:00:00.000Z', events: events };
    const script = generateScript(trace);
    const traceJson = JSON.stringify(trace, null, 2);
    if (script.includes(secret) || traceJson.includes(secret)) {
      throw new Error('Recorded password leaked into the export.');
    }
    if (!script.includes('process.env.RECORDER_PASSWORD')) {
      throw new Error('Password fill was not rewritten to an environment placeholder.');
    }

    fs.rmSync(outDir, { recursive: true, force: true });
    fs.mkdirSync(outDir, { recursive: true });
    fs.writeFileSync(path.join(outDir, 'replay.spec.ts'), script);
    fs.writeFileSync(path.join(outDir, 'replay.json'), traceJson + '\n');
    fs.writeFileSync(path.join(outDir, 'playwright.config.js'), [
      "const { defineConfig } = require('@playwright/test');",
      'module.exports = defineConfig({',
      '  testDir: __dirname,',
      "  testMatch: 'replay.spec.ts',",
      '  timeout: 30000,',
      '  use: { channel: "chrome", headless: true, viewport: { width: 1280, height: 720 } },',
      '});',
      '',
    ].join('\n'));

    await runPlaywright();
    console.log('Replay passed.');
    console.log(script);
  } finally {
    await browser.close();
    fixture.server.close();
  }
}

function assertKind(facts, kind) {
  if (!facts || !facts.preferred || facts.preferred.kind !== kind) {
    throw new Error('Expected selector kind ' + kind + ' but got ' + JSON.stringify(facts && facts.preferred));
  }
}

function runPlaywright() {
  return new Promise(function (resolve, reject) {
    const child = spawn('npx', ['playwright', 'test', '--config', path.join(outDir, 'playwright.config.js')], {
      cwd: root,
      env: Object.assign({}, process.env, { RECORDER_PASSWORD: secret }),
      stdio: 'inherit',
    });
    child.on('error', reject);
    child.on('exit', function (code) {
      if (code === 0) resolve();
      else reject(new Error('Playwright replay failed with exit code ' + code));
    });
  });
}

main().catch(function (error) {
  console.error(error);
  process.exit(1);
});
