// A tiny DOM, just enough for selector tests. Not a browser.
function h(tag, props, children) {
  const attrs = Object.assign({}, props && props.attrs);
  if (props && props.id) attrs.id = props.id;
  const node = {
    nodeType: 1,
    tagName: String(tag).toUpperCase(),
    id: attrs.id || '',
    parentElement: null,
    children: [],
    ownerDocument: null,
    isContentEditable: Boolean(props && props.editable),
    value: props && Object.prototype.hasOwnProperty.call(props, 'value') ? props.value : '',
    innerText: props && props.text != null ? props.text : '',
    textContent: props && props.text != null ? props.text : '',
    getAttribute(name) {
      return Object.prototype.hasOwnProperty.call(attrs, name) ? attrs[name] : null;
    },
  };
  (children || []).forEach(function (child) {
    child.parentElement = node;
    node.children.push(child);
  });
  return node;
}

function allElements(root) {
  const found = [];
  function walk(node) {
    if (!node || !node.tagName) return;
    found.push(node);
    (node.children || []).forEach(walk);
  }
  walk(root);
  return found;
}

function matchAttr(node, part) {
  const match = /^\[([A-Za-z_:][-A-Za-z0-9_:.]*)="((?:\\.|[^"\\])*)"\]$/.exec(part);
  if (!match) return false;
  const value = match[2].replace(/\\"/g, '"').replace(/\\\\/g, '\\');
  return node.getAttribute(match[1]) === value;
}

function matchCompound(node, part) {
  if (!node || !node.tagName) return false;
  if (part.charAt(0) === '#') return (node.id || '') === part.slice(1);
  if (part.charAt(0) === '[') return matchAttr(node, part);
  const tagMatch = /^([a-zA-Z][a-zA-Z0-9-]*)/.exec(part);
  if (!tagMatch) return false;
  if (node.tagName.toLowerCase() !== tagMatch[1].toLowerCase()) return false;
  let rest = part.slice(tagMatch[1].length);
  const nth = /^:nth-of-type\((\d+)\)/.exec(rest);
  if (nth) {
    const parent = node.parentElement;
    if (!parent) return false;
    const same = Array.from(parent.children).filter(function (child) {
      return child.tagName && child.tagName.toUpperCase() === node.tagName.toUpperCase();
    });
    if (same.indexOf(node) + 1 !== Number(nth[1])) return false;
    rest = rest.slice(nth[0].length);
  }
  if (rest.charAt(0) === '[') return matchAttr(node, rest);
  return rest === '';
}

function matches(node, selector) {
  const parts = selector.split(/\s*>\s*/);
  let current = node;
  for (let index = parts.length - 1; index >= 0; index -= 1) {
    if (!matchCompound(current, parts[index])) return false;
    if (index > 0) current = current.parentElement;
  }
  return Boolean(current);
}

function createDocument(body) {
  const html = h('html');
  html.children = [body];
  body.parentElement = html;
  const doc = {
    nodeType: 9,
    documentElement: html,
    body: body,
    getElementById(id) {
      return allElements(html).find(function (el) { return el.id === id; }) || null;
    },
    querySelector(selector) {
      const found = this.querySelectorAll(selector);
      return found[0] || null;
    },
    querySelectorAll(selector) {
      return allElements(html).filter(function (el) { return matches(el, selector); });
    },
    getElementsByTagName(tag) {
      const all = allElements(html);
      if (tag === '*') return all;
      const want = String(tag).toUpperCase();
      return all.filter(function (el) { return el.tagName === want; });
    },
  };
  allElements(html).forEach(function (el) { el.ownerDocument = doc; });
  return doc;
}

module.exports = { h, createDocument };
