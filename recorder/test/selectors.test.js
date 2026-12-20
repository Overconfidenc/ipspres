const test = require('node:test');
const assert = require('node:assert/strict');
const { h, createDocument } = require('./minidom');
const {
  accessibleName,
  buildCssPath,
  choosePreferred,
  collectFacts,
  implicitRole,
  isDynamicId,
  isPasswordField,
  readControlValue,
} = require('../extension/lib/selectors');

function page(body) {
  return createDocument(body);
}

test('stable ids stay, generated ids are skipped', function () {
  assert.equal(isDynamicId('email'), false);
  assert.equal(isDynamicId('login-form'), false);
  assert.equal(isDynamicId('user_name'), false);
  assert.equal(isDynamicId(':r1:'), true);
  assert.equal(isDynamicId(':R1ab:'), true);
  assert.equal(isDynamicId('radix-:r1:'), true);
  assert.equal(isDynamicId('ember123'), true);
  assert.equal(isDynamicId('css-1abc'), true);
  assert.equal(isDynamicId('mui-12'), true);
  assert.equal(isDynamicId('6f9619ff-8b86-d011-b42d-00cf4fc964ff'), true);
  assert.equal(isDynamicId('field-123456'), true);
  assert.equal(isDynamicId('a1b2c3d4e5f6g7h8i9j0'), true);
  assert.equal(isDynamicId(''), true);
});

test('implicit roles cover ordinary controls', function () {
  assert.equal(implicitRole(h('button')), 'button');
  assert.equal(implicitRole(h('a', { attrs: { href: '/next' } })), 'link');
  assert.equal(implicitRole(h('a')), null);
  assert.equal(implicitRole(h('select')), 'combobox');
  assert.equal(implicitRole(h('textarea')), 'textbox');
  assert.equal(implicitRole(h('input')), 'textbox');
  assert.equal(implicitRole(h('input', { attrs: { type: 'password' } })), 'textbox');
  assert.equal(implicitRole(h('input', { attrs: { type: 'checkbox' } })), 'checkbox');
  assert.equal(implicitRole(h('input', { attrs: { type: 'submit', value: 'Go' } })), 'button');
  assert.equal(implicitRole(h('h2')), 'heading');
  assert.equal(implicitRole(h('div', { attrs: { role: 'dialog' } })), 'dialog');
  assert.equal(implicitRole(h('div')), null);
});

test('data-testid wins over id, name, and role', function () {
  const button = h('button', {
    id: 'save',
    attrs: { 'data-testid': 'save-button', name: 'save' },
    text: 'Save',
  });
  page(h('body', {}, [button]));
  const facts = collectFacts(button);
  assert.deepEqual(facts.preferred, {
    kind: 'testid',
    testId: 'save-button',
    selector: '[data-testid="save-button"]',
  });
});

test('data-cy is used before id when it is the only test id', function () {
  const button = h('button', { id: 'save', attrs: { 'data-cy': 'save-btn' }, text: 'Save' });
  page(h('body', {}, [button]));
  const facts = collectFacts(button);
  assert.equal(facts.preferred.kind, 'css');
  assert.equal(facts.preferred.selector, '[data-cy="save-btn"]');
});

test('a non-unique test id falls through to a stable id', function () {
  const save = h('button', { id: 'save', attrs: { 'data-testid': 'go' }, text: 'Save' });
  const go = h('button', { attrs: { 'data-testid': 'go' }, text: 'Go' });
  page(h('body', {}, [save, go]));
  assert.equal(collectFacts(save).preferred.kind, 'id');
  assert.equal(collectFacts(save).preferred.selector, '#save');
  assert.equal(collectFacts(go).preferred.kind, 'role');
  assert.equal(collectFacts(go).preferred.name, 'Go');
});

test('dynamic ids fall through to name', function () {
  const input = h('input', { id: ':r1:', attrs: { name: 'token' } });
  const facts = collectFacts(inputFrom(input));
  assert.equal(facts.preferred.kind, 'name');
  assert.equal(facts.preferred.selector, 'input[name="token"]');
  assert.equal(facts.cssPath.includes(':r1:'), false);
});

test('name is used when id and test id are absent', function () {
  const input = h('input', { attrs: { name: 'notes' } });
  const label = h('label', { text: 'Notes' }, [input]);
  page(h('body', {}, [label]));
  const facts = collectFacts(input);
  assert.equal(facts.preferred.kind, 'name');
  assert.equal(facts.preferred.selector, 'input[name="notes"]');
  assert.equal(facts.accessibleName, 'Notes');
});

test('role and accessible name are the next choice', function () {
  const cancel = h('button', { text: 'Cancel' });
  const signIn = h('button', { text: 'Sign in' });
  page(h('body', {}, [h('form', { id: 'login' }, [cancel, signIn])]));
  const facts = collectFacts(signIn);
  assert.equal(facts.preferred.kind, 'role');
  assert.equal(facts.preferred.role, 'button');
  assert.equal(facts.preferred.name, 'Sign in');
  assert.equal(accessibleName(signIn), 'Sign in');
});

test('duplicate role names fall back to a css path that matches one element', function () {
  const first = h('button', { text: 'OK' });
  const second = h('button', { text: 'OK' });
  const doc = page(h('body', {}, [first, second]));
  const facts = collectFacts(second);
  assert.equal(facts.preferred.kind, 'css');
  const found = doc.querySelectorAll(facts.preferred.selector);
  assert.deepEqual(found, [second]);
});

test('css path stops at a stable ancestor id', function () {
  function spanPair() {
    return [h('span'), h('span')];
  }
  const target = h('span');
  const main = h('section', { id: 'main' }, [
    h('div', {}, spanPair()),
    h('div', {}, [h('span'), target]),
  ]);
  const other = h('section', { id: 'other' }, [
    h('div', {}, spanPair()),
    h('div', {}, spanPair()),
  ]);
  const doc = page(h('body', {}, [main, other]));
  const facts = collectFacts(target);
  assert.equal(facts.cssPath, '#main > div:nth-of-type(2) > span:nth-of-type(2)');
  assert.deepEqual(doc.querySelectorAll(facts.cssPath), [target]);
});

test('buildCssPath anchors on an id when shorter paths are not unique', function () {
  const target = h('span');
  const main = h('section', { id: 'main' }, [
    h('div', {}, [h('span'), target]),
  ]);
  page(h('body', {}, [main]));
  const path = buildCssPath(target, function (selector) {
    return selector === '#main' || selector.indexOf('#main >') === 0;
  });
  assert.equal(path, '#main > div > span:nth-of-type(2)');
});

test('quoted attribute values stay valid selectors', function () {
  const input = h('input', { attrs: { name: 'a"b' } });
  const doc = page(h('body', {}, [input]));
  const facts = collectFacts(input);
  assert.equal(facts.preferred.selector, 'input[name="a\\"b"]');
  assert.deepEqual(doc.querySelectorAll(facts.preferred.selector), [input]);
});

test('password fields do not keep the typed value', function () {
  const input = h('input', {
    attrs: { type: 'password', name: 'password', 'data-testid': 'password' },
    value: 'hunter2',
  });
  page(h('body', {}, [h('label', { attrs: { for: 'password' }, text: 'Password' }), input]));
  input.id = '';
  assert.equal(isPasswordField(input), true);
  assert.deepEqual(readControlValue(input), { password: true });
  const facts = collectFacts(input);
  assert.equal(JSON.stringify(facts).includes('hunter2'), false);
  assert.equal(facts.text, '');
  assert.equal(facts.attributes.type, 'password');
  assert.equal(facts.preferred.kind, 'testid');
});

test('autocomplete=current-password is treated as a password field', function () {
  const input = h('input', { attrs: { type: 'text', autocomplete: 'current-password' }, value: 'hunter2' });
  assert.equal(isPasswordField(input), true);
  assert.deepEqual(readControlValue(input), { password: true });
});

test('file inputs do not keep the chosen path', function () {
  const input = h('input', { attrs: { type: 'file' }, value: 'C:\\secret\\tax.pdf' });
  assert.deepEqual(readControlValue(input), { file: true });
});

test('a select snapshot keeps the chosen option, not the whole list', function () {
  const chosen = h('option', { attrs: { value: 'ru' }, text: 'Russia' });
  const select = h('select', { id: 'country' }, [
    h('option', { attrs: { value: '' }, text: 'Choose' }),
    chosen,
  ]);
  select.selectedOptions = [chosen];
  page(h('body', {}, [select]));
  assert.equal(collectFacts(select).text, 'Russia');
});

test('choosePreferred can be called with plain facts', function () {
  assert.equal(choosePreferred({
    tag: 'input',
    id: 'email',
    dynamicId: false,
    unique: { id: true },
    cssPath: 'form > input',
  }).kind, 'id');
  assert.equal(choosePreferred({
    tag: 'div',
    cssPath: 'main > div:nth-of-type(2)',
    unique: {},
  }).selector, 'main > div:nth-of-type(2)');
});

function inputFrom(input) {
  page(h('body', {}, [input]));
  return input;
}
