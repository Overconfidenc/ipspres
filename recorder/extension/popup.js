const statusEl = document.getElementById('status');
const urlEl = document.getElementById('url');
const countEl = document.getElementById('count');
const noticeEl = document.getElementById('notice');
const toggleEl = document.getElementById('toggle');
const exportEl = document.getElementById('export');
const clearEl = document.getElementById('clear');

let recording = false;

function hostOf(url) {
  try { return new URL(url).host || url; }
  catch (err) { return url || ''; }
}

function showNotice(text) {
  noticeEl.hidden = !text;
  noticeEl.textContent = text || '';
}

function render(state) {
  recording = Boolean(state && state.recording);
  const count = state && state.count ? state.count : 0;
  statusEl.textContent = recording ? 'Recording this tab' : (count ? 'Recording stopped' : 'Not recording');
  statusEl.classList.toggle('live', recording);
  toggleEl.textContent = recording ? 'Stop' : 'Start recording';
  countEl.textContent = count === 1 ? '1 event' : count + ' events';
  urlEl.textContent = state && state.url ? hostOf(state.url) : 'Open a page, then start.';
  exportEl.disabled = count === 0;
  showNotice(state && state.notice);
}

function call(type) {
  return new Promise(function (resolve) {
    chrome.runtime.sendMessage({ type: type }, function (response) {
      const error = chrome.runtime.lastError;
      if (error) resolve({ ok: false, error: error.message });
      else resolve(response || { ok: false, error: 'No response from the recorder.' });
    });
  });
}

function download(filename, text) {
  const blob = new Blob([text], { type: 'text/plain;charset=utf-8' });
  const url = URL.createObjectURL(blob);
  return new Promise(function (resolve, reject) {
    chrome.downloads.download({
      url: url,
      filename: filename,
      saveAs: false,
      conflictAction: 'uniquify',
    }, function () {
      const error = chrome.runtime.lastError;
      setTimeout(function () { URL.revokeObjectURL(url); }, 20000);
      if (error) reject(new Error(error.message));
      else resolve();
    });
  });
}

toggleEl.addEventListener('click', async function () {
  toggleEl.disabled = true;
  const response = await call(recording ? 'stop' : 'start');
  toggleEl.disabled = false;
  if (!response || response.ok === false && response.error) {
    showNotice(response && response.error ? response.error : 'Could not update recording.');
    return;
  }
  showNotice('');
  render(response);
});

exportEl.addEventListener('click', async function () {
  exportEl.disabled = true;
  const response = await call('export');
  if (!response || !response.ok) {
    showNotice(response && response.error ? response.error : 'Export failed.');
    exportEl.disabled = false;
    return;
  }
  try {
    await download(response.baseName + '.spec.ts', response.script);
    await download(response.baseName + '.json', response.traceJson);
    showNotice('Saved ' + response.baseName + '.spec.ts and .json to Downloads.');
  } catch (err) {
    showNotice(err.message || 'Could not download the files.');
  }
  const state = await call('get-state');
  render(state);
});

clearEl.addEventListener('click', async function () {
  const response = await call('clear');
  showNotice('');
  render(response);
});

chrome.storage.onChanged.addListener(function (changes, area) {
  if (area === 'local' && changes.rrState) call('get-state').then(render);
});

call('get-state').then(render);
