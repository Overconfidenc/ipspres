// Turn a stream of raw recorder events into the stored trace.
(function (root, factory) {
  const api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  root.RR = Object.assign(root.RR || {}, api);
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
  'use strict';

  const USER_NAV = new Set(['typed', 'auto_bookmark', 'reload', 'keyword', 'keyword_generated', 'generated']);

  function eventIsPassword(event) {
    if (!event) return false;
    if (event.password) return true;
    const attributes = event.target && event.target.attributes;
    if (attributes && String(attributes.type || '').toLowerCase() === 'password') return true;
    if (attributes && String(attributes.autocomplete || '').toLowerCase().indexOf('password') !== -1) return true;
    return String(event.inputType || '').toLowerCase() === 'password';
  }

  function sanitizeEvent(event) {
    const next = Object.assign({}, event || {});
    if (next.target) {
      const attributes = Object.assign({}, next.target.attributes || {});
      delete attributes.value;
      next.target = Object.assign({}, next.target, { attributes: attributes });
    }
    if (next.type === 'fill' && eventIsPassword(next)) {
      const secret = next.value;
      next.password = true;
      delete next.value;
      if (next.target) {
        const target = Object.assign({}, next.target, { text: '' });
        if (secret && target.accessibleName === secret) target.accessibleName = '';
        if (secret && target.preferred && target.preferred.name === secret) {
          target.preferred = Object.assign({}, target.preferred, { name: '' });
        }
        next.target = target;
      }
    }
    if (next.type === 'file') delete next.value;
    return next;
  }

  function sameTab(a, b) {
    if (!a || !b) return false;
    if (a.tabId == null || b.tabId == null) return true;
    return a.tabId === b.tabId;
  }

  function closeInTime(a, b, windowMs) {
    if (!a || !b) return false;
    if (typeof a.timestamp !== 'number' || typeof b.timestamp !== 'number') return false;
    return b.timestamp - a.timestamp >= 0 && b.timestamp - a.timestamp < windowMs;
  }

  function targetKey(event) {
    const preferred = event && event.target && event.target.preferred;
    if (!preferred) return '';
    if (preferred.kind === 'testid') return 'testid:' + preferred.testId;
    if (preferred.kind === 'role') return 'role:' + preferred.role + ':' + preferred.name;
    return (preferred.kind || 'css') + ':' + (preferred.selector || '');
  }

  function sameTarget(a, b) {
    const left = targetKey(a);
    const right = targetKey(b);
    return Boolean(left) && left === right;
  }

  function plainClick(event) {
    if (!event || event.type !== 'click') return false;
    if (event.button && event.button !== 'left') return false;
    return !event.modifiers || !event.modifiers.length;
  }

  function nextId(events) {
    let max = 0;
    events.forEach(function (event) {
      if (event && event.id > max) max = event.id;
    });
    return max + 1;
  }

  function lastNavigation(events, tabEvent) {
    for (let i = events.length - 1; i >= 0; i -= 1) {
      if (events[i].type === 'navigation' && sameTab(events[i], tabEvent)) return events[i];
    }
    return null;
  }

function hasActionSince(events, since, tabEvent) {
  return events.some(function (event) {
    if (!event || event.type === 'navigation' || !sameTab(event, tabEvent)) return false;
    if (since == null) return true;
    return typeof event.timestamp === 'number' && event.timestamp > since;
  });
}

  function previousAction(events, tabEvent) {
    for (let i = events.length - 1; i >= 0; i -= 1) {
      const event = events[i];
      if (event.type !== 'navigation' && sameTab(event, tabEvent)) return event;
    }
    return null;
  }

  function appendEvent(events, raw) {
    const source = Array.isArray(events) ? events : [];
    const next = sanitizeEvent(raw);
    if (!next.type) return source;

    if (next.type === 'navigation') {
      const previous = lastNavigation(source, next);
      const acted = hasActionSince(source, previous ? previous.timestamp : null, next);
      if (previous && previous.url === next.url && !acted && next.trigger !== 'reload') return source;
      const tail = source[source.length - 1];
      if (
        next.trigger !== 'reload'
        && tail
        && tail.type === 'navigation'
        && tail.url === next.url
        && sameTab(tail, next)
        && closeInTime(tail, next, 1000)
      ) {
        return source;
      }
      if (USER_NAV.has(next.trigger)) next.followsAction = false;
      else {
        const prior = previousAction(source, next);
        const byTiming = prior && (prior.type === 'click' || prior.type === 'submit' || prior.type === 'key') && closeInTime(prior, next, 2000);
        const byTransition = next.trigger === 'link' || next.trigger === 'form_submit';
        next.followsAction = Boolean(byTiming || byTransition);
      }
    }

    if (next.type === 'submit') {
      const previous = source[source.length - 1];
      if (previous && sameTab(previous, next) && closeInTime(previous, next, 800)) {
        if (previous.type === 'click') return source;
        if (previous.type === 'key' && previous.key === 'Enter') return source;
      }
    }

    if (next.type === 'click' && plainClick(next)) {
      const previous = source[source.length - 1];
      if (previous && previous.type === 'fill' && sameTarget(previous, next) && closeInTime(previous, next, 1500)) {
        return source;
      }
    }

    let base = source;
    if (next.type === 'fill') {
      const previous = base[base.length - 1];
      if (previous && plainClick(previous) && sameTarget(previous, next) && closeInTime(previous, next, 1500)) {
        base = base.slice(0, -1);
      }
      const last = base[base.length - 1];
      if (last && last.type === 'fill' && sameTarget(last, next)) {
        return base.slice(0, -1).concat(Object.assign({}, next, { id: last.id }));
      }
    }

    next.id = nextId(base);
    return base.concat(next);
  }

  function suggestBaseName(iso) {
    const date = iso ? new Date(iso) : new Date();
    if (Number.isNaN(date.getTime())) return 'recording';
    const pad = function (value) { return String(value).padStart(2, '0'); };
    return 'recording-'
      + date.getFullYear()
      + pad(date.getMonth() + 1)
      + pad(date.getDate())
      + '-'
      + pad(date.getHours())
      + pad(date.getMinutes())
      + pad(date.getSeconds());
  }

  return {
    appendEvent: appendEvent,
    eventIsPassword: eventIsPassword,
    suggestBaseName: suggestBaseName,
  };
});
