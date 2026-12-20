// Build a Playwright test from a recorded trace. Password values are never written out.
(function (root, factory) {
  const api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  root.RR = Object.assign(root.RR || {}, api);
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
  'use strict';

  function isPasswordEvent(event) {
    if (!event || event.type !== 'fill') return false;
    if (event.password) return true;
    const attributes = event.target && event.target.attributes;
    if (attributes && String(attributes.type || '').toLowerCase() === 'password') return true;
    if (attributes && String(attributes.autocomplete || '').toLowerCase().indexOf('password') !== -1) return true;
    return String(event.inputType || '').toLowerCase() === 'password';
  }

  function locatorExpr(target) {
    const preferred = target && target.preferred;
    if (!preferred) return null;
    if (preferred.kind === 'testid' && preferred.testId) {
      return 'page.getByTestId(' + JSON.stringify(preferred.testId) + ')';
    }
    if (preferred.kind === 'role' && preferred.role && preferred.name) {
      return 'page.getByRole(' + JSON.stringify(preferred.role) + ', { name: ' + JSON.stringify(preferred.name) + ', exact: true })';
    }
    if (preferred.selector) return 'page.locator(' + JSON.stringify(preferred.selector) + ')';
    return null;
  }

  function hint(target) {
    if (!target) return '';
    const attributes = target.attributes || {};
    const raw = target.text || target.accessibleName || attributes.name || attributes.placeholder || attributes.id || '';
    return String(raw).replace(/\s+/g, ' ').trim();
  }

  function actionComment(event) {
    const target = event.target || {};
    const label = hint(target);
    const tag = target.tag && target.tag !== event.type ? ' ' + target.tag : '';
    const quoted = label ? ' ' + JSON.stringify(label) : '';
    return '  // ' + event.type + tag + quoted;
  }

  function isReplayableUrl(url) {
    return /^(https?|file):\/\//i.test(url || '');
  }

  function keyCombo(event) {
    if (!event || !event.key) return '';
    const modifiers = (event.modifiers || []).filter(function (modifier) {
      if (modifier === 'Shift' && event.key.length === 1) return false;
      return true;
    });
    return modifiers.concat(event.key).join('+');
  }

  function clickCall(event) {
    const parts = [];
    if (event.button && event.button !== 'left') parts.push('button: ' + JSON.stringify(event.button));
    if (event.modifiers && event.modifiers.length) parts.push('modifiers: ' + JSON.stringify(event.modifiers));
    if (!parts.length) return '.click()';
    return '.click({ ' + parts.join(', ') + ' })';
  }

  function emitEvent(event, opened) {
    if (!event || !event.type) {
      return { lines: ['  // Skipped an empty event.'], opened: opened };
    }
    if (event.type === 'navigation') {
      if (!event.url) return { lines: ['  // Skipped a navigation without a URL.'], opened: opened };
      if (!isReplayableUrl(event.url)) {
        return { lines: ['  // Skipped a non-replayable URL ' + JSON.stringify(event.url) + '.'], opened: opened };
      }
      if (!opened || !event.followsAction) {
        return { lines: ['  await page.goto(' + JSON.stringify(event.url) + ');'], opened: true };
      }
      return {
        lines: ['  await page.waitForURL((location) => location.href === ' + JSON.stringify(event.url) + ');'],
        opened: true,
      };
    }

    const locator = locatorExpr(event.target);
    if (event.type === 'fill') {
      if (!locator) return { lines: ['  // Skipped a fill without a selector.'], opened: opened };
      if (isPasswordEvent(event)) {
        return {
          lines: [
            '  // Password field was filled; value is not recorded.',
            '  await ' + locator + ".fill(process.env.RECORDER_PASSWORD ?? '');",
          ],
          opened: opened,
        };
      }
      return {
        lines: [
          actionComment(event),
          '  await ' + locator + '.fill(' + JSON.stringify(event.value == null ? '' : String(event.value)) + ');',
        ],
        opened: opened,
      };
    }
    if (event.type === 'click') {
      if (!locator) return { lines: ['  // Skipped a click without a selector.'], opened: opened };
      return { lines: [actionComment(event), '  await ' + locator + clickCall(event) + ';'], opened: opened };
    }
    if (event.type === 'select') {
      if (!locator) return { lines: ['  // Skipped a select without a selector.'], opened: opened };
      const option = Array.isArray(event.values) ? event.values : (event.value == null ? '' : event.value);
      return {
        lines: [actionComment(event), '  await ' + locator + '.selectOption(' + JSON.stringify(option) + ');'],
        opened: opened,
      };
    }
    if (event.type === 'key') {
      const combo = keyCombo(event);
      if (!combo) return { lines: ['  // Skipped a key press without a key.'], opened: opened };
      const targetLine = locator
        ? '  await ' + locator + '.press(' + JSON.stringify(combo) + ');'
        : '  await page.keyboard.press(' + JSON.stringify(combo) + ');';
      return { lines: [actionComment(event), targetLine], opened: opened };
    }
    if (event.type === 'submit') {
      if (!locator) return { lines: ['  // Skipped a submit without a selector.'], opened: opened };
      return {
        lines: [
          actionComment(event),
          '  await ' + locator + '.evaluate((form) => form.requestSubmit());',
        ],
        opened: opened,
      };
    }
    if (event.type === 'file') {
      return { lines: ['  // File input was used. Choose the file yourself before replaying.'], opened: opened };
    }
    return { lines: ['  // Skipped unsupported event ' + JSON.stringify(event.type) + '.'], opened: opened };
  }

  function generateScript(trace) {
    const events = trace && Array.isArray(trace.events) ? trace.events : [];
    const started = trace && trace.startedAt ? ' (' + trace.startedAt + ')' : '';
    const lines = [
      "import { test } from '@playwright/test';",
      '',
      '// Recorded session' + started + '.',
      '// Password fields are not stored. Set RECORDER_PASSWORD before replaying.',
      '',
      "test('recorded session', async ({ page }) => {",
    ];
    if (!events.length) lines.push('  // Nothing was recorded.');
    let opened = false;
    events.forEach(function (event) {
      const emitted = emitEvent(event, opened);
      opened = emitted.opened;
      emitted.lines.forEach(function (line) { lines.push(line); });
    });
    lines.push('});');
    lines.push('');
    return lines.join('\n');
  }

  return {
    generateScript: generateScript,
    isPasswordEvent: isPasswordEvent,
  };
});
