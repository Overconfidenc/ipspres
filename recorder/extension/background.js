importScripts('lib/selectors.js', 'lib/trace.js', 'lib/scriptgen.js');

const RR = globalThis.RR;

const MAX_EVENTS = 2000;
const STORAGE_KEY = 'rrState';

function defaultState() {
  return {
    version: 1,
    recording: false,
    tabId: null,
    startedAt: null,
    endedAt: null,
    notice: '',
    events: [],
  };
}

let state = defaultState();
let loaded = null;
let chain = Promise.resolve();

function loadState() {
  if (!loaded) {
    loaded = chrome.storage.local.get(STORAGE_KEY).then(function (data) {
      if (data && data[STORAGE_KEY]) state = data[STORAGE_KEY];
      if (!state || !Array.isArray(state.events)) state = defaultState();
      updateBadge();
    }).catch(function () {
      state = defaultState();
    });
  }
  return loaded;
}

function save() {
  return chrome.storage.local.set({ [STORAGE_KEY]: state });
}

function enqueue(work) {
  const run = chain.then(work, work);
  chain = run.then(function () {}, function () {});
  return run;
}

function updateBadge() {
  if (!chrome.action) return;
  if (state.recording) {
    chrome.action.setBadgeText({ text: 'REC' });
    chrome.action.setBadgeBackgroundColor({ color: '#b42318' });
  } else {
    chrome.action.setBadgeText({ text: '' });
  }
}

function isRecordableUrl(url) {
  return /^(https?|file):\/\//i.test(url || '');
}

function publicState() {
  const last = state.events[state.events.length - 1];
  return {
    ok: true,
    recording: Boolean(state.recording),
    startedAt: state.startedAt,
    endedAt: state.endedAt,
    count: state.events.length,
    url: last && last.url ? last.url : null,
    notice: state.notice || '',
  };
}

async function ensureContent(tabId) {
  try {
    await chrome.tabs.sendMessage(tabId, { type: 'recording-started' });
  } catch (err) {
    await chrome.scripting.executeScript({
      target: { tabId: tabId },
      files: ['lib/selectors.js', 'content.js'],
    });
    await chrome.tabs.sendMessage(tabId, { type: 'recording-started' });
  }
}

async function startRecording() {
  await loadState();
  const tabs = await chrome.tabs.query({ active: true, currentWindow: true });
  const tab = tabs[0];
  if (!tab || tab.id == null || !isRecordableUrl(tab.url)) {
    return { ok: false, error: 'Open a regular web page (http or https), then start recording.' };
  }
  state = defaultState();
  state.recording = true;
  state.tabId = tab.id;
  state.startedAt = new Date().toISOString();
  state.events = RR.appendEvent([], {
    type: 'navigation',
    url: tab.url,
    trigger: 'record-start',
    tabId: tab.id,
    timestamp: Date.now(),
  });
  updateBadge();
  await save();
  try {
    await ensureContent(tab.id);
  } catch (err) {
    state.notice = 'Recording the address, but this page did not accept the recorder. Reload the tab and start again.';
    await save();
  }
  return publicState();
}

async function stopRecording() {
  await loadState();
  if (!state.recording) return publicState();
  if (state.tabId != null) {
    try {
      const response = await chrome.tabs.sendMessage(state.tabId, { type: 'recording-stopped' });
      const fills = response && response.fills ? response.fills : [];
      fills.forEach(function (fill) {
        state.events = RR.appendEvent(state.events, Object.assign({}, fill, { tabId: state.tabId }));
      });
    } catch (err) {
      // The tab can close before the recorder flushes.
    }
  }
  state.recording = false;
  state.endedAt = new Date().toISOString();
  updateBadge();
  await save();
  return publicState();
}

function appendFromPage(event, tabId) {
  state.events = RR.appendEvent(state.events, Object.assign({}, event, {
    tabId: tabId,
    timestamp: event.timestamp || Date.now(),
  }));
}

async function handleMessage(message, sender) {
  await loadState();
  const type = message && message.type;
  if (type === 'get-state') {
    const snapshot = publicState();
    if (sender.tab) snapshot.recording = Boolean(state.recording && sender.tab.id === state.tabId);
    return snapshot;
  }
  if (type === 'start') return startRecording();
  if (type === 'stop') return stopRecording();
  if (type === 'clear') {
    if (state.recording) await stopRecording();
    state = defaultState();
    updateBadge();
    await save();
    return publicState();
  }
  if (type === 'export') {
    if (state.recording) await stopRecording();
    if (!state.events.length) return { ok: false, error: 'Nothing recorded yet.' };
    const trace = {
      version: 1,
      startedAt: state.startedAt,
      endedAt: state.endedAt,
      events: state.events,
    };
    return {
      ok: true,
      baseName: RR.suggestBaseName(state.startedAt),
      traceJson: JSON.stringify(trace, null, 2) + '\n',
      script: RR.generateScript(trace),
    };
  }
  if (type === 'events') {
    if (!state.recording) return { ok: false };
    if (!sender.tab || sender.tab.id !== state.tabId) return { ok: false };
    (message.events || []).forEach(function (event) {
      appendFromPage(event, sender.tab.id);
    });
    if (state.events.length >= MAX_EVENTS) {
      state.notice = 'Recording stopped after ' + MAX_EVENTS + ' events.';
      await stopRecording();
    } else {
      await save();
    }
    return { ok: true, count: state.events.length };
  }
  return { ok: false, error: 'Unknown message.' };
}

chrome.runtime.onMessage.addListener(function (message, sender, sendResponse) {
  enqueue(function () {
    return handleMessage(message, sender);
  }).then(sendResponse, function (error) {
    sendResponse({ ok: false, error: error && error.message ? error.message : String(error) });
  });
  return true;
});

chrome.webNavigation.onCommitted.addListener(function (details) {
  enqueue(async function () {
    await loadState();
    if (!state.recording || details.tabId !== state.tabId || details.frameId !== 0) return;
    state.events = RR.appendEvent(state.events, {
      type: 'navigation',
      url: details.url,
      trigger: details.transitionType || 'navigation',
      tabId: details.tabId,
      timestamp: Date.now(),
    });
    await save();
  });
});

loadState();

self.__rr = {
  start: function () { return enqueue(startRecording); },
  stop: function () { return enqueue(stopRecording); },
  exportRecording: function () { return enqueue(function () { return handleMessage({ type: 'export' }, {}); }); },
};
