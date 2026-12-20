// Loads the unpacked extension in Chrome and checks that a short session exports without the password.
const fs = require('fs');
const os = require('os');
const path = require('path');
const { startFixtureServer } = require('./fixture-server');

const root = path.resolve(__dirname, '..');
const extensionPath = path.join(root, 'extension');
const secret = 'smoke-only-secret';

async function main() {
  const { chromium } = require('playwright');
  const fixture = await startFixtureServer(path.join(root, 'fixtures'));
  const userData = fs.mkdtempSync(path.join(os.tmpdir(), 'record-replay-'));
  // Chrome for Testing still accepts --load-extension. Installed Google Chrome does not.
  const context = await chromium.launchPersistentContext(userData, {
    headless: false,
    viewport: { width: 1280, height: 800 },
    ignoreDefaultArgs: ['--disable-extensions'],
    args: [
      '--no-first-run',
      '--no-default-browser-check',
      `--disable-extensions-except=${extensionPath}`,
      `--load-extension=${extensionPath}`,
    ],
  });
  try {
    let worker = context.serviceWorkers()[0];
    if (!worker) worker = await context.waitForEvent('serviceworker', { timeout: 15000 });
    worker.on('console', function (message) {
      console.log('extension:', message.text());
    });

    const page = context.pages()[0] || await context.newPage();
    await page.goto(fixture.origin + '/index.html', { waitUntil: 'domcontentloaded' });
    const started = await worker.evaluate(function () { return globalThis.__rr.start(); });
    if (!started || started.ok === false) throw new Error('Could not start recording: ' + JSON.stringify(started));

    await page.locator('[data-testid="email"]').click();
    await page.keyboard.type('ada@example.com');
    await page.locator('[data-testid="password"]').click();
    await page.keyboard.type(secret);
    await page.locator('#country').focus();
    await page.keyboard.press('ArrowDown');
    await page.keyboard.press('Escape');
    await page.locator('button[type="submit"]').click();
    await page.waitForTimeout(200);

    const exported = await worker.evaluate(function () { return globalThis.__rr.exportRecording(); });
    if (!exported || !exported.ok) throw new Error('Export failed: ' + JSON.stringify(exported));
    const combined = exported.script + '\n' + exported.traceJson;
    if (combined.includes(secret)) {
      throw new Error('Password leaked into the extension export.');
    }
    const trace = JSON.parse(exported.traceJson);
    const types = trace.events.map(function (event) { return event.type; });
    console.log('Recorded events:', types.join(', '));
    requireIncludes(exported.script, 'ada@example.com');
    requireIncludes(exported.script, 'process.env.RECORDER_PASSWORD');
    requireIncludes(exported.script, 'selectOption("ru")');
    requireIncludes(exported.script, 'Escape');
    const passwordEvent = trace.events.find(function (event) { return event.password; });
    if (!passwordEvent) throw new Error('No password fill was recorded. Events: ' + types.join(', '));
    if (passwordEvent.value) throw new Error('Password event kept a value.');
    console.log('Extension smoke passed.');
  } finally {
    await context.close();
    fixture.server.close();
    fs.rmSync(userData, { recursive: true, force: true });
  }
}

function requireIncludes(script, text) {
  if (!script.includes(text)) throw new Error('Export is missing ' + JSON.stringify(text) + '\n' + script);
}

main().catch(function (error) {
  console.error(error);
  process.exit(1);
});
