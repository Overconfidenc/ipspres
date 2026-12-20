// Stable selectors and compact DOM snapshots shared by the extension and tests.
(function (root, factory) {
  const api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  root.RR = Object.assign(root.RR || {}, api);
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
  'use strict';

  const TEST_ID_ATTRS = ['data-testid', 'data-test-id', 'data-test', 'data-cy', 'data-qa'];
  const KEPT_ATTRS = ['id', 'name', 'type', 'role', 'href', 'placeholder', 'aria-label', 'title', 'autocomplete']
    .concat(TEST_ID_ATTRS);
  const MAX_NAME = 80;

  function collapse(value) {
    return String(value || '').replace(/\s+/g, ' ').trim();
  }

  function cssAttrEscape(value) {
    return String(value)
      .replace(/\\/g, '\\\\')
      .replace(/"/g, '\\"')
      .replace(/\n/g, '\\a ')
      .replace(/\r/g, '\\d ');
  }

  function attrSelector(name, value) {
    return '[' + name + '="' + cssAttrEscape(value) + '"]';
  }

  function idSelector(id) {
    if (/^[A-Za-z_][A-Za-z0-9_-]*$/.test(id)) return '#' + id;
    return attrSelector('id', id);
  }

  function nameSelector(tag, name) {
    return (tag || '*') + '[name="' + cssAttrEscape(name) + '"]';
  }

  function readAttr(el, name) {
    if (!el) return '';
    if (typeof el.getAttribute === 'function') {
      const value = el.getAttribute(name);
      if (value != null && String(value) !== '') return String(value);
    }
    if (name === 'id' && el.id) return String(el.id);
    return '';
  }

  function isDynamicId(id) {
    if (!id) return true;
    const value = String(id);
    if (value.length > 80) return true;
    if (/:r[0-9a-z]+:/i.test(value)) return true;
    if (/^ember\d+$/i.test(value)) return true;
    if (/^(css|mui|rc|headlessui)-/i.test(value)) return true;
    if (/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/i.test(value)) return true;
    if (/\d{5,}/.test(value)) return true;
    if (value.length >= 20 && /\d/.test(value) && /[a-z]/i.test(value)) return true;
    return false;
  }

  function inputTypeOf(el) {
    if (!el || !el.tagName || el.tagName.toLowerCase() !== 'input') return '';
    return (readAttr(el, 'type') || 'text').toLowerCase();
  }

  function isPasswordField(el) {
    if (!el || !el.tagName || el.tagName.toLowerCase() !== 'input') return false;
    if (inputTypeOf(el) === 'password') return true;
    return readAttr(el, 'autocomplete').toLowerCase().indexOf('password') !== -1;
  }

  function readControlValue(el) {
    if (!el) return { password: false, value: '' };
    if (isPasswordField(el)) return { password: true };
    if (inputTypeOf(el) === 'file') return { file: true };
    let value = '';
    if (el.isContentEditable) value = typeof el.innerText === 'string' ? el.innerText : (el.textContent || '');
    else if ('value' in el && el.value != null) value = String(el.value);
    return { password: false, value: String(value).slice(0, 5000) };
  }

  function implicitRole(el) {
    if (!el || !el.tagName) return null;
    const explicit = readAttr(el, 'role');
    if (explicit) return explicit.split(/\s+/)[0] || null;
    const tag = el.tagName.toLowerCase();
    if (tag === 'button') return 'button';
    if (tag === 'a') return readAttr(el, 'href') ? 'link' : null;
    if (tag === 'select') return 'combobox';
    if (tag === 'textarea') return 'textbox';
    if (tag === 'img') return readAttr(el, 'alt') ? 'img' : null;
    if (/^h[1-6]$/.test(tag)) return 'heading';
    if (tag === 'nav') return 'navigation';
    if (tag === 'main') return 'main';
    if (tag !== 'input') return null;
    const type = inputTypeOf(el);
    if (type === 'button' || type === 'submit' || type === 'reset' || type === 'image') return 'button';
    if (type === 'checkbox') return 'checkbox';
    if (type === 'radio') return 'radio';
    if (type === 'range') return 'slider';
    if (type === 'number') return 'spinbutton';
    if (type === 'hidden' || type === 'file') return null;
    return 'textbox';
  }

function elementText(el) {
  if (!el || isPasswordField(el)) return '';
  if (typeof el.innerText === 'string') return el.innerText;
  return el.textContent || '';
}

function visibleSnippet(el) {
  if (!el || isPasswordField(el)) return '';
  if (el.tagName && el.tagName.toLowerCase() === 'select' && el.selectedOptions && el.selectedOptions.length) {
    const labels = [];
    for (let i = 0; i < el.selectedOptions.length; i += 1) labels.push(elementText(el.selectedOptions[i]));
    return collapse(labels.join(' ')).slice(0, 80);
  }
  return collapse(elementText(el)).slice(0, 80);
}

  function rawAccessibleName(el) {
    const aria = readAttr(el, 'aria-label');
    if (aria) return aria;
    const labelledby = readAttr(el, 'aria-labelledby');
    const doc = el.ownerDocument;
    if (labelledby && doc && typeof doc.getElementById === 'function') {
      const text = labelledby.split(/\s+/).map(function (id) {
        const node = doc.getElementById(id);
        return node ? elementText(node) : '';
      }).join(' ');
      if (collapse(text)) return text;
    }
    const tag = el.tagName.toLowerCase();
    if ((tag === 'input' || tag === 'select' || tag === 'textarea') && doc && typeof doc.querySelector === 'function') {
      const id = readAttr(el, 'id');
      if (id) {
        let label = null;
        try {
          label = doc.querySelector('label[for="' + cssAttrEscape(id) + '"]');
        } catch (err) {
          label = null;
        }
        if (label) return elementText(label);
      }
      let parent = el.parentElement;
      while (parent) {
        if (parent.tagName && parent.tagName.toLowerCase() === 'label') return elementText(parent);
        parent = parent.parentElement;
      }
    }
    if (tag === 'img') return readAttr(el, 'alt');
    if (tag === 'input') {
      const type = inputTypeOf(el);
      if (type === 'submit' || type === 'button' || type === 'reset') return readAttr(el, 'value');
      if (type === 'image') return readAttr(el, 'alt');
      const title = readAttr(el, 'title');
      return title;
    }
    if (tag === 'button' || tag === 'a' || tag === 'summary' || tag === 'option' || /^h[1-6]$/.test(tag)) {
      return elementText(el);
    }
    return readAttr(el, 'title');
  }

  function accessibleName(el) {
    if (!el || !el.tagName) return '';
    return collapse(rawAccessibleName(el)).slice(0, MAX_NAME);
  }

  function nameWasTruncated(el) {
    if (!el || !el.tagName) return false;
    return collapse(rawAccessibleName(el)).length > MAX_NAME;
  }

  function queryCount(doc, selector) {
    if (!doc || typeof doc.querySelectorAll !== 'function') return 0;
    try {
      return doc.querySelectorAll(selector).length;
    } catch (err) {
      return 0;
    }
  }

  function childElements(parent) {
    if (!parent || !parent.children) return [];
    return Array.from(parent.children).filter(function (child) {
      return child && child.tagName;
    });
  }

  function buildCssPath(el, isUnique) {
    if (!el || !el.tagName) return '';
    const doc = el.ownerDocument;
    const unique = typeof isUnique === 'function' ? isUnique : function (selector) {
      return queryCount(doc, selector) === 1;
    };
    const parts = [];
    let node = el;
    let depth = 0;
    while (node && node.tagName && node.tagName.toLowerCase() !== 'html' && depth < 8) {
      const tag = node.tagName.toLowerCase();
      const id = readAttr(node, 'id');
      if (id && !isDynamicId(id)) {
        const sel = idSelector(id);
        if (unique(sel)) {
          parts.unshift(sel);
          break;
        }
      }
      let part = tag;
      const parent = node.parentElement;
      if (parent) {
        const same = childElements(parent).filter(function (child) {
          return child.tagName.toUpperCase() === node.tagName.toUpperCase();
        });
        if (same.length > 1) {
          const index = same.indexOf(node) + 1;
          if (index > 0) part += ':nth-of-type(' + index + ')';
        }
      }
      parts.unshift(part);
      const candidate = parts.join(' > ');
      if (unique(candidate) || tag === 'body') return candidate;
      node = parent;
      depth += 1;
    }
    return parts.join(' > ');
  }

  function countRoleName(doc, role, name) {
    if (!doc || typeof doc.getElementsByTagName !== 'function') return 0;
    const nodes = Array.from(doc.getElementsByTagName('*'));
    const limit = Math.min(nodes.length, 8000);
    let count = 0;
    for (let i = 0; i < limit; i += 1) {
      const node = nodes[i];
      if (nameWasTruncated(node)) continue;
      if (implicitRole(node) === role && accessibleName(node) === name) {
        count += 1;
        if (count > 1) return count;
      }
    }
    if (nodes.length > limit) return 2;
    return count;
  }

  function choosePreferred(facts) {
    const unique = facts.unique || {};
    if (facts.testId && unique.testId) {
      const attr = facts.testIdAttr || 'data-testid';
      const selector = attrSelector(attr, facts.testId);
      if (attr === 'data-testid') {
        return { kind: 'testid', testId: facts.testId, selector: selector };
      }
      return { kind: 'css', selector: selector };
    }
    if (facts.id && !facts.dynamicId && unique.id) {
      return { kind: 'id', selector: idSelector(facts.id) };
    }
    if (facts.name && unique.name) {
      return { kind: 'name', selector: nameSelector(facts.tag || '*', facts.name) };
    }
    if (facts.role && facts.accessibleName && unique.role && !facts.nameTruncated) {
      return {
        kind: 'role',
        role: facts.role,
        name: facts.accessibleName,
        selector: 'role=' + facts.role + '[name="' + facts.accessibleName + '"]',
      };
    }
    return { kind: 'css', selector: facts.cssPath || facts.tag || '*' };
  }

  function keptAttributes(el) {
    const attributes = {};
    KEPT_ATTRS.forEach(function (name) {
      const value = readAttr(el, name);
      if (value) attributes[name] = value.slice(0, 160);
    });
    return attributes;
  }

  function collectFacts(el) {
    if (!el || !el.tagName) throw new Error('collectFacts expects an element');
    const doc = el.ownerDocument;
    const tag = el.tagName.toLowerCase();
    let testId = '';
    let testIdAttr = '';
    for (let i = 0; i < TEST_ID_ATTRS.length; i += 1) {
      const value = readAttr(el, TEST_ID_ATTRS[i]);
      if (collapse(value)) {
        testId = value;
        testIdAttr = TEST_ID_ATTRS[i];
        break;
      }
    }
    const id = readAttr(el, 'id');
    const name = readAttr(el, 'name');
    const dynamicId = isDynamicId(id);
    const role = implicitRole(el);
    const nameText = accessibleName(el);
    const nameTruncated = nameWasTruncated(el);
    const unique = {
      testId: Boolean(testId) && queryCount(doc, attrSelector(testIdAttr, testId)) === 1,
      id: Boolean(id) && !dynamicId && queryCount(doc, idSelector(id)) === 1,
      name: Boolean(name) && queryCount(doc, nameSelector(tag, name)) === 1,
      role: false,
    };
    const cssPath = buildCssPath(el);
    if (!unique.testId && !unique.id && !unique.name && role && nameText && !nameTruncated) {
      unique.role = countRoleName(doc, role, nameText) === 1;
    }
    const facts = {
      tag: tag,
      testId: testId,
      testIdAttr: testIdAttr,
      id: id,
      name: name,
      dynamicId: Boolean(id) && dynamicId,
      role: role,
      accessibleName: nameText,
      nameTruncated: nameTruncated,
      unique: unique,
      cssPath: cssPath,
    };
    const text = visibleSnippet(el);
    return {
      tag: tag,
      text: text,
      role: role || '',
      accessibleName: nameText,
      attributes: keptAttributes(el),
      cssPath: cssPath,
      preferred: choosePreferred(facts),
    };
  }

  return {
    accessibleName: accessibleName,
    attrSelector: attrSelector,
    buildCssPath: buildCssPath,
    choosePreferred: choosePreferred,
    collectFacts: collectFacts,
    cssAttrEscape: cssAttrEscape,
    idSelector: idSelector,
    implicitRole: implicitRole,
    isDynamicId: isDynamicId,
    isPasswordField: isPasswordField,
    nameSelector: nameSelector,
    readControlValue: readControlValue,
  };
});
