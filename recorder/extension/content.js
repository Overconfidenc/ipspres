// Records user actions in the top frame and sends them to the service worker.
(function () {
  'use strict';

  if (globalThis.__rrContentLoaded) return;
  globalThis.__rrContentLoaded = true;

  const RR = globalThis.RR;
  if (!RR || typeof RR.collectFacts !== 'function') return;

  const NON_TEXT = new Set(['checkbox', 'radio', 'button', 'submit', 'reset', 'image', 'file', 'hidden']);
  const MODIFIER_KEYS = new Set(['Control', 'Shift', 'Alt', 'Meta', 'OS']);
  const FILL_DELAY = 400;

  let enabled = false;
  const pending = new Map();

  function elementFrom(event) {
    const target = event.target;
    if (!target) return null;
    if (target.nodeType === 1) return target;
    return target.parentElement || null;
  }

  function inputType(el) {
    if (!el || !el.tagName || el.tagName !== 'INPUT') return '';
    return (el.getAttribute('type') || 'text').toLowerCase();
  }

  function isTypingElement(el) {
    if (!el || !el.tagName) return false;
    if (el.isContentEditable) return true;
    if (el.tagName === 'TEXTAREA') return true;
    if (el.tagName !== 'INPUT') return false;
    return !NON_TEXT.has(inputType(el));
  }

  function editingHost(el) {
    let node = el;
    let host = null;
    while (node && node.nodeType === 1) {
      if (node.isContentEditable) host = node;
      else if (host) break;
      node = node.parentElement;
    }
    return host || el;
  }

  function modifiersOf(event) {
    const modifiers = [];
    if (event.ctrlKey) modifiers.push('Control');
    if (event.altKey) modifiers.push('Alt');
    if (event.shiftKey) modifiers.push('Shift');
    if (event.metaKey) modifiers.push('Meta');
    return modifiers;
  }

  function snapshot(el) {
    try {
      return RR.collectFacts(el);
    } catch (err) {
      return null;
    }
  }

  function buildFill(el) {
    const host = isTypingElement(el) ? editingHost(el) : el;
    const read = RR.readControlValue(host);
    const event = {
      type: read.file ? 'file' : 'fill',
      url: location.href,
      timestamp: Date.now(),
      target: snapshot(host),
      inputType: host.tagName === 'INPUT' ? inputType(host) : host.tagName.toLowerCase(),
    };
    if (read.password) event.password = true;
    else if (!read.file) event.value = read.value;
    return event;
  }

  function takePendingFills() {
    const fills = [];
    pending.forEach(function (timer, el) {
      clearTimeout(timer);
      fills.push(buildFill(el));
    });
    pending.clear();
    return fills.filter(function (event) { return event.target; });
  }

  function send(events) {
    if (!events.length) return;
    try {
      chrome.runtime.sendMessage({ type: 'events', events: events }, function () {
        void chrome.runtime.lastError;
      });
    } catch (err) {
      // The page can unload while a message is going out.
    }
  }

  function emit(event) {
    if (!enabled) return;
    const fills = takePendingFills();
    const events = event ? fills.concat(event) : fills;
    send(events);
  }

  function scheduleFill(el) {
    const host = editingHost(el);
    const existing = pending.get(host);
    if (existing) clearTimeout(existing);
    const timer = setTimeout(function () {
      if (!pending.has(host)) return;
      pending.delete(host);
      if (!enabled) return;
      const fill = buildFill(host);
      if (fill.target) emit(fill);
    }, FILL_DELAY);
    pending.set(host, timer);
  }

  function shouldRecordKey(event, el) {
    if (!event.isTrusted || event.repeat) return false;
    const key = event.key;
    if (!key || MODIFIER_KEYS.has(key)) return false;
    if (key === 'Process' || key === 'Unidentified' || key === 'Dead') return false;
    const shortcut = event.ctrlKey || event.metaKey || event.altKey;
    const host = el ? editingHost(el) : null;
    // A select's arrow keys only move the choice. The change event records the result.
    if (host && host.tagName === 'SELECT' && !shortcut) {
      return key === 'Tab' || key === 'Escape' || key === 'Enter';
    }
    if (host && isTypingElement(host) && !shortcut) {
      if (key === 'Tab' || key === 'Escape') return true;
      const insertsNewline = host.tagName === 'TEXTAREA' || host.isContentEditable;
      return key === 'Enter' && !insertsNewline;
    }
    if (shortcut) return true;
    return key === 'Enter' || key === 'Tab' || key === 'Escape'
      || key === 'Backspace' || key === 'Delete'
      || key === 'ArrowUp' || key === 'ArrowDown' || key === 'ArrowLeft' || key === 'ArrowRight'
      || key === 'Home' || key === 'End' || key === 'PageUp' || key === 'PageDown';
  }

  function onClick(event) {
    if (!enabled || !event.isTrusted) return;
    if (event.button !== 0 && event.button !== 1 && event.button !== 2) return;
    const el = elementFrom(event);
    if (!el || el.tagName === 'HTML' || el.tagName === 'SELECT' || el.tagName === 'OPTION') return;
    const target = snapshot(el);
    if (!target) return;
    const buttons = ['left', 'middle', 'right'];
    const record = {
      type: 'click',
      url: location.href,
      timestamp: Date.now(),
      button: buttons[event.button] || 'left',
      target: target,
    };
    const modifiers = modifiersOf(event);
    if (modifiers.length) record.modifiers = modifiers;
    emit(record);
  }

  function onInput(event) {
    if (!enabled || !event.isTrusted) return;
    const el = elementFrom(event);
    if (!el || !isTypingElement(el)) return;
    scheduleFill(el);
  }

  function onChange(event) {
    if (!enabled || !event.isTrusted) return;
    const el = event.target;
    if (!el || !el.tagName) return;
    if (el.tagName === 'SELECT') {
      const record = {
        type: 'select',
        url: location.href,
        timestamp: Date.now(),
        value: el.value,
        target: snapshot(el),
      };
      if (!record.target) return;
      if (el.multiple) record.values = Array.from(el.selectedOptions).map(function (option) { return option.value; });
      emit(record);
      return;
    }
    if (el.tagName === 'INPUT' && inputType(el) === 'file') {
      const target = snapshot(el);
      if (!target) return;
      emit({ type: 'file', url: location.href, timestamp: Date.now(), target: target });
    }
  }

  function onKey(event) {
    if (!enabled) return;
    const el = elementFrom(event);
    if (!shouldRecordKey(event, el)) return;
    const record = {
      type: 'key',
      url: location.href,
      timestamp: Date.now(),
      key: event.key,
    };
    const modifiers = modifiersOf(event).filter(function (modifier) {
      return !(modifier === 'Shift' && event.key.length === 1);
    });
    if (modifiers.length) record.modifiers = modifiers;
    if (el && el.tagName !== 'HTML' && el.tagName !== 'BODY') {
      const target = snapshot(el);
      if (target) record.target = target;
    }
    emit(record);
  }

  function onSubmit(event) {
    if (!enabled || !event.isTrusted) return;
    const form = event.target;
    if (!form || form.tagName !== 'FORM') return;
    const target = snapshot(form);
    if (!target) return;
    emit({ type: 'submit', url: location.href, timestamp: Date.now(), target: target });
  }

  function reportSpa(trigger) {
    if (!enabled) return;
    emit({ type: 'navigation', url: location.href, trigger: trigger, timestamp: Date.now() });
  }

  function patchHistory() {
    if (history.__rrPatched) return;
    try {
      history.__rrPatched = true;
      ['pushState', 'replaceState'].forEach(function (name) {
        const original = history[name];
        history[name] = function () {
          const result = original.apply(this, arguments);
          reportSpa(name);
          return result;
        };
      });
      window.addEventListener('popstate', function () { reportSpa('popstate'); });
      window.addEventListener('hashchange', function () { reportSpa('hashchange'); });
    } catch (err) {
      // A locked-down page can refuse the patch. Clicks and typing still record.
    }
  }

  document.addEventListener('click', onClick, true);
  document.addEventListener('input', onInput, true);
  document.addEventListener('change', onChange, true);
  document.addEventListener('keydown', onKey, true);
  document.addEventListener('submit', onSubmit, true);
  patchHistory();

  chrome.runtime.onMessage.addListener(function (message, _sender, sendResponse) {
    if (!message) return;
    if (message.type === 'recording-started') {
      enabled = true;
      sendResponse({ ok: true });
      return;
    }
    if (message.type === 'recording-stopped') {
      const fills = takePendingFills();
      enabled = false;
      sendResponse({ fills: fills });
    }
  });

  try {
    chrome.runtime.sendMessage({ type: 'get-state' }, function (response) {
      void chrome.runtime.lastError;
      enabled = Boolean(response && response.recording);
    });
  } catch (err) {
    enabled = false;
  }
})();
