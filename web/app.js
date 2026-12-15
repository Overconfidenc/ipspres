const state = {
  analysis: null,
  sessionId: null,
  profiles: [],
  selectedNote: null,
  selectedFinding: null,
  peaks: null,
  duration: 0,
  compareIds: new Set(),
  listening: false,
};

const player = document.querySelector("#player");
const statusEl = document.querySelector("#status");

const TONICS = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"];
const SHAPES = {
  flat: "ровная",
  crescendo: "нарастание",
  diminuendo: "спад",
  swell: "волна",
  broken: "провал",
};
const tonicSelect = document.querySelector("#tonic");
for (const name of TONICS) {
  const option = document.createElement("option");
  option.value = name;
  option.textContent = name;
  tonicSelect.appendChild(option);
}

function setStatus(text) {
  statusEl.textContent = text || "";
}

async function loadProfiles() {
  const response = await fetch("/api/profiles");
  const data = await response.json();
  state.profiles = data.profiles;
  const select = document.querySelector("#profile");
  select.innerHTML = "";
  for (const profile of data.profiles) {
    const option = document.createElement("option");
    option.value = profile.id;
    option.textContent = profile.title;
    if (profile.id === "pop") option.selected = true;
    select.appendChild(option);
  }
}

async function loadSessions() {
  const response = await fetch("/api/sessions");
  const data = await response.json();
  const list = document.querySelector("#sessions");
  list.innerHTML = "";
  for (const session of data.sessions) {
    const item = document.createElement("li");
    const open = document.createElement("button");
    open.className = "link";
    open.type = "button";
    const index = session.scores && session.scores.index != null ? ` · ${session.scores.index}` : "";
    open.innerHTML = `<strong>${escapeHtml(session.source_name || session.id)}</strong><div class="meta">${escapeHtml(session.alias || "")}${index}</div>`;
    open.addEventListener("click", () => openSession(session.id));
    const actions = document.createElement("div");
    actions.className = "row-actions";
    const pick = document.createElement("label");
    pick.className = "check";
    const box = document.createElement("input");
    box.type = "checkbox";
    box.checked = state.compareIds.has(session.id);
    box.addEventListener("change", () => {
      if (box.checked) state.compareIds.add(session.id);
      else state.compareIds.delete(session.id);
      if (state.compareIds.size > 2) {
        const first = state.compareIds.values().next().value;
        if (first !== session.id) state.compareIds.delete(first);
      }
      loadSessions();
    });
    pick.append(box, document.createTextNode(" в сравнение"));
    const remove = document.createElement("button");
    remove.type = "button";
    remove.textContent = "Удалить";
    remove.addEventListener("click", async () => {
      await fetch(`/api/sessions/${session.id}`, { method: "DELETE" });
      state.compareIds.delete(session.id);
      if (state.sessionId === session.id) clearView();
      loadSessions();
    });
    actions.append(pick, remove);
    item.append(open, actions);
    list.appendChild(item);
  }
  if (!data.sessions.length) {
    list.innerHTML = "<li class='meta'>Пока пусто. Разберите файл или откройте пример.</li>";
  }
}

function clearView() {
  state.analysis = null;
  state.sessionId = null;
  document.querySelector("#summary").hidden = true;
  document.querySelector("#stage").hidden = true;
  document.querySelector("#findings").hidden = true;
  document.querySelector("#caveats").hidden = true;
}

async function openSession(id) {
  setStatus("Открываю сессию…");
  const response = await fetch(`/api/sessions/${id}`);
  const doc = await response.json();
  if (!response.ok) {
    setStatus(doc.error || "Сессия не открылась.");
    return;
  }
  state.sessionId = id;
  showAnalysis(doc);
  player.src = `/api/sessions/${id}/audio`;
  player.load();
  decodeWave(player.src);
}

function showAnalysis(doc) {
  state.analysis = doc;
  state.selectedNote = null;
  state.selectedFinding = null;
  const report = doc.report || { caveats: [], paragraphs: [] };
  const caveats = document.querySelector("#caveats");
  caveats.innerHTML = "";
  if (report.caveats && report.caveats.length) {
    caveats.hidden = false;
    for (const text of report.caveats) {
      const p = document.createElement("p");
      p.textContent = text;
      caveats.appendChild(p);
    }
  } else {
    caveats.hidden = true;
  }
  const summary = document.querySelector("#summary");
  summary.hidden = false;
  const scores = doc.scores || {};
  const labels = [
    ["pitch", "строй"],
    ["stability", "устойчивость"],
    ["gesture", "приём"],
    ["phrase", "фраза"],
  ];
  const line = document.querySelector("#scoreline");
  line.innerHTML = "";
  for (const [key, title] of labels) {
    if (scores[key] == null) continue;
    const cell = document.createElement("div");
    cell.className = "score";
    cell.innerHTML = `<b>${scores[key]}</b><span>${title}</span>`;
    line.appendChild(cell);
  }
  if (scores.index != null) {
    const cell = document.createElement("div");
    cell.className = "score";
    cell.innerHTML = `<b>${scores.index}</b><span>индекс</span>`;
    line.appendChild(cell);
  }
  const paragraphs = document.querySelector("#paragraphs");
  paragraphs.innerHTML = "";
  for (const text of report.paragraphs || []) {
    const p = document.createElement("p");
    p.textContent = text;
    paragraphs.appendChild(p);
  }
  drawStage(doc);
  drawFindings(doc);
  drawDetails(doc);
  document.querySelector("#card").innerHTML = "<p class='hint'>Выберите ноту на ленте или стрелками.</p>";
  setStatus("");
}

function durationOf(doc) {
  return (doc.source && doc.source.duration_s) || 0;
}

function drawStage(doc) {
  const stage = document.querySelector("#stage");
  stage.hidden = false;
  const duration = durationOf(doc) || 1;
  state.duration = duration;
  const ruler = document.querySelector("#ruler");
  ruler.innerHTML = "";
  const step = duration > 20 ? 5 : 1;
  for (let t = 0; t <= duration; t += step) {
    const mark = document.createElement("span");
    mark.style.left = `${(t / duration) * 100}%`;
    mark.textContent = formatTime(t);
    ruler.appendChild(mark);
  }
  const lane = document.querySelector("#lane");
  lane.innerHTML = "";
  for (const note of doc.notes || []) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = `note ${note.intonation ? note.intonation.status : note.role}`;
    button.style.left = `${(note.start_s / duration) * 100}%`;
    button.style.width = `${Math.max(0.4, ((note.end_s - note.start_s) / duration) * 100)}%`;
    button.dataset.id = String(note.id);
    const status = note.intonation ? note.intonation.status : note.role;
    const widthPct = ((note.end_s - note.start_s) / duration) * 100;
    button.textContent = widthPct >= 2.2 ? note.name : "";
    if (widthPct >= 6) {
      const small = document.createElement("small");
      small.textContent = status;
      button.appendChild(small);
    }
    button.setAttribute("aria-label", `${note.name}, ${status}, ${note.start_s.toFixed(2)}–${note.end_s.toFixed(2)} с`);
    button.addEventListener("click", () => selectNote(note.id, true));
    lane.appendChild(button);
  }
  const phrases = document.querySelector("#phrases");
  phrases.innerHTML = "";
  for (const phrase of doc.phrases || []) {
    const chip = document.createElement("div");
    chip.className = "phrase";
    chip.style.left = `${(phrase.start_s / duration) * 100}%`;
    chip.style.width = `${Math.max(0.4, ((phrase.end_s - phrase.start_s) / duration) * 100)}%`;
    chip.textContent = SHAPES[phrase.shape] || phrase.shape || "фраза";
    phrases.appendChild(chip);
  }
  drawCents(doc);
  drawPeaks();
}

function drawCents(doc) {
  const canvas = document.querySelector("#cents");
  const width = canvas.clientWidth || 800;
  const height = 150;
  const ratio = window.devicePixelRatio || 1;
  canvas.width = width * ratio;
  canvas.height = height * ratio;
  const ctx = canvas.getContext("2d");
  ctx.scale(ratio, ratio);
  ctx.clearRect(0, 0, width, height);
  ctx.strokeStyle = "#3a342c";
  ctx.beginPath();
  ctx.moveTo(0, height / 2);
  ctx.lineTo(width, height / 2);
  ctx.stroke();
  ctx.fillStyle = "#6f675c";
  ctx.font = "12px Consolas, monospace";
  ctx.fillText("+50 ¢", 8, 16);
  ctx.fillText("0", 8, height / 2 - 4);
  ctx.fillText("−50 ¢", 8, height - 8);
  const duration = state.duration || 1;
  const notes = doc.notes || [];
  const points = [];
  for (const row of doc.contour || []) {
    const time = row[0];
    const midi = row[1];
    const note = notes.find((item) => time >= item.start_s && time <= item.end_s);
    if (!note) continue;
    const target = note.intonation && note.intonation.target_midi != null ? note.intonation.target_midi : Math.round(midi);
    points.push([time, (midi - target) * 100, note.id]);
  }
  ctx.strokeStyle = "#e0a15c";
  ctx.lineWidth = 1.4;
  ctx.beginPath();
  let drawing = false;
  for (let i = 0; i < points.length; i++) {
    const [time, cents, noteId] = points[i];
    const previous = i > 0 ? points[i - 1] : null;
    const gap = previous && (time - previous[0] > 0.025 || previous[2] !== noteId || Math.abs(cents - previous[1]) > 40);
    if (gap) drawing = false;
    const x = (time / duration) * width;
    const y = Math.max(6, Math.min(height - 6, height / 2 - (cents / 50) * (height * 0.36)));
    if (!drawing) {
      ctx.moveTo(x, y);
      drawing = true;
    } else {
      ctx.lineTo(x, y);
    }
  }
  ctx.stroke();
}

async function decodeWave(url) {
  try {
    const response = await fetch(url);
    const buffer = await response.arrayBuffer();
    const context = new AudioContext();
    const audio = await context.decodeAudioData(buffer.slice(0));
    const channel = audio.getChannelData(0);
    const bins = 900;
    const peaks = [];
    const size = Math.max(1, Math.floor(channel.length / bins));
    for (let i = 0; i < bins; i++) {
      let min = 1;
      let max = -1;
      const start = i * size;
      for (let j = start; j < Math.min(channel.length, start + size); j++) {
        const value = channel[j];
        if (value < min) min = value;
        if (value > max) max = value;
      }
      peaks.push([min, max]);
    }
    state.peaks = peaks;
    drawPeaks();
    context.close();
  } catch (error) {
    state.peaks = null;
  }
}

function drawPeaks() {
  const canvas = document.querySelector("#wave");
  const width = canvas.clientWidth || 800;
  const height = 96;
  const ratio = window.devicePixelRatio || 1;
  canvas.width = width * ratio;
  canvas.height = height * ratio;
  const ctx = canvas.getContext("2d");
  ctx.scale(ratio, ratio);
  ctx.clearRect(0, 0, width, height);
  ctx.fillStyle = "#d9c7a5";
  const peaks = state.peaks || [];
  if (!peaks.length) return;
  const mid = height / 2;
  for (let i = 0; i < peaks.length; i++) {
    const x = (i / peaks.length) * width;
    const [min, max] = peaks[i];
    ctx.fillRect(x, mid - max * mid, Math.max(1, width / peaks.length), (max - min) * mid);
  }
}

function drawFindings(doc) {
  const section = document.querySelector("#findings");
  const list = document.querySelector("#finding-list");
  const rank = { main: 0, notice: 1, info: 2 };
  const items = (doc.findings || [])
    .filter((item) => !String(item.code).startsWith("quality."))
    .slice()
    .sort((a, b) => (rank[a.severity] ?? 9) - (rank[b.severity] ?? 9));
  section.hidden = false;
  list.innerHTML = "";
  if (!items.length) {
    list.innerHTML = "<li>Замечаний нет.</li>";
    return;
  }
  for (const finding of items) {
    const li = document.createElement("li");
    const button = document.createElement("button");
    button.type = "button";
    button.className = `item ${finding.severity}`;
    const [start, end] = finding.time_s;
    button.innerHTML = `<div class="code">${start.toFixed(2)}–${end.toFixed(2)} с</div><div>${escapeHtml(finding.text)}</div>`;
    button.addEventListener("click", () => focusFinding(finding));
    li.appendChild(button);
    list.appendChild(li);
  }
}

function drawDetails(doc) {
  const profile = state.profiles.find((item) => item.id === doc.profile);
  const quality = (doc.source && doc.source.quality) || {};
  const rows = [
    ["Профиль", profile ? profile.title : doc.profile],
    ["Допуск «хорошо»", profile ? `≤ ${profile.good_cents} центов` : "—"],
    ["Допуск «мимо»", profile ? `> ${profile.out_cents} центов` : "—"],
    ["Подъезд без штрафа", profile ? `≤ ${profile.scoop_ms} мс` : "—"],
    ["Кадры с высотой", doc.pitch ? String(doc.pitch.frames_voiced) : "—"],
    ["Запасной трекер", doc.pitch ? String(doc.pitch.fallback_frames) : "—"],
    ["Отделение голоса", quality.separation_applied ? "да" : "нет"],
    ["Похоже на микс", quality.likely_mix ? "да" : "нет"],
  ];
  const list = document.querySelector("#detail-list");
  list.innerHTML = "";
  for (const [name, value] of rows) {
    const dt = document.createElement("dt");
    dt.textContent = name;
    const dd = document.createElement("dd");
    dd.textContent = value;
    list.append(dt, dd);
  }
}

function selectNote(id, seek) {
  const note = (state.analysis.notes || []).find((item) => item.id === id);
  if (!note) return;
  state.selectedNote = note;
  for (const button of document.querySelectorAll(".note")) {
    button.classList.toggle("selected", button.dataset.id === String(id));
  }
  const into = note.intonation || {};
  const vibrato = note.vibrato && note.vibrato.has_vibrato
    ? `<p>Вибрато ${note.vibrato.rate_hz} Гц, ±${note.vibrato.extent_cents} центов.</p>`
    : "";
  document.querySelector("#card").innerHTML = `
    <p><strong>${escapeHtml(note.name)}</strong></p>
    <p class="status-word">${escapeHtml(into.status || note.role)}</p>
    <p>${note.start_s.toFixed(2)}–${note.end_s.toFixed(2)} с</p>
    <p>Ошибка оси: ${into.error_cents == null ? "—" : signed(into.error_cents)} центов</p>
    <p>Флаги: ${escapeHtml((note.flags || []).join(", ") || "нет")}</p>
    ${vibrato}`;
  if (seek) seekTo(Math.max(0, note.start_s - 0.05));
}

function focusFinding(finding) {
  state.selectedFinding = finding;
  const start = Math.max(0, finding.time_s[0] - 0.3);
  seekTo(start);
  player.play();
  const note = (state.analysis.notes || []).find((item) => item.start_s < finding.time_s[1] && item.end_s > finding.time_s[0]);
  if (note) selectNote(note.id, false);
  const code = document.createElement("p");
  code.className = "code";
  code.textContent = finding.code;
  document.querySelector("#card").appendChild(code);
}

function seekTo(time) {
  if (!state.sessionId) return;
  const apply = () => {
    const duration = Number.isFinite(player.duration) ? player.duration : time;
    player.currentTime = Math.max(0, Math.min(time, Math.max(0, duration - 0.05)));
    document.querySelector("#clock").textContent = formatTime(player.currentTime);
    movePlayhead();
  };
  if (player.readyState >= 1) apply();
  else player.addEventListener("loadedmetadata", apply, { once: true });
}

function formatTime(seconds) {
  const whole = Math.max(0, Math.floor(seconds));
  return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, "0")}`;
}

function signed(value) {
  const number = Number(value);
  return `${number > 0 ? "+" : ""}${number.toFixed(0)}`;
}

function escapeHtml(value) {
  return String(value).replace(/[&<>"']/g, (char) => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#39;",
  }[char]));
}

document.querySelector("#form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const data = new FormData(event.target);
  if (!data.get("file") || !data.get("file").name) {
    setStatus("Сначала выберите запись.");
    return;
  }
  setStatus("Слушаю запись…");
  const response = await fetch("/api/analyze", { method: "POST", body: data });
  const payload = await response.json();
  if (!response.ok) {
    setStatus(payload.error || "Разбор не выполнен.");
    return;
  }
  await finishUpload(payload);
});

document.querySelector("#demo").addEventListener("click", async () => {
  setStatus("Собираю пример и разбираю его…");
  const response = await fetch("/api/demo", { method: "POST" });
  const payload = await response.json();
  if (!response.ok) {
    setStatus(payload.error || "Пример не собрался.");
    return;
  }
  await finishUpload(payload);
});

async function finishUpload(payload) {
  await loadSessions();
  if (payload.session) {
    await openSession(payload.session.id);
  } else if (payload.analysis) {
    showAnalysis(payload.analysis);
    setStatus("Разбор готов, но звук сессии не сохранён.");
  }
}

document.querySelector("#play").addEventListener("click", togglePlay);
player.addEventListener("timeupdate", () => {
  document.querySelector("#clock").textContent = formatTime(player.currentTime);
  movePlayhead();
});
player.addEventListener("play", () => {
  document.querySelector("#play").textContent = "Пауза";
});
player.addEventListener("pause", () => {
  document.querySelector("#play").textContent = "Слушать";
});

function togglePlay() {
  if (!state.sessionId) return;
  if (player.paused) player.play();
  else player.pause();
}

function movePlayhead() {
  const head = document.querySelector("#playhead");
  if (!state.duration || !state.sessionId) {
    head.hidden = true;
    return;
  }
  head.hidden = false;
  const stage = document.querySelector("#stage");
  const rect = stage.getBoundingClientRect();
  const wave = document.querySelector("#wave").getBoundingClientRect();
  head.style.left = `${wave.left - rect.left + (player.currentTime / state.duration) * wave.width}px`;
}

window.addEventListener("resize", () => {
  if (!state.analysis) return;
  drawCents(state.analysis);
  drawPeaks();
  movePlayhead();
});

document.querySelector("#wave").addEventListener("click", (event) => {
  const rect = event.currentTarget.getBoundingClientRect();
  const ratio = (event.clientX - rect.left) / rect.width;
  seekTo(ratio * state.duration);
});

document.addEventListener("keydown", (event) => {
  const tag = document.activeElement && document.activeElement.tagName;
  if (tag === "INPUT" || tag === "SELECT" || tag === "TEXTAREA") return;
  if (!state.analysis) return;
  if (event.code === "Space") {
    event.preventDefault();
    togglePlay();
  } else if (event.key === "ArrowRight" || event.key === "ArrowLeft") {
    event.preventDefault();
    const notes = state.analysis.notes || [];
    if (!notes.length) return;
    let index = notes.findIndex((note) => state.selectedNote && note.id === state.selectedNote.id);
    index = event.key === "ArrowRight" ? Math.min(notes.length - 1, index + 1) : Math.max(0, index - 1);
    if (index < 0) index = 0;
    selectNote(notes[index].id, true);
  } else if ((event.key === "[" || event.key === "]") && state.selectedFinding) {
    const time = event.key === "[" ? state.selectedFinding.time_s[0] : state.selectedFinding.time_s[1];
    seekTo(time);
  }
});

document.querySelector("#compare-go").addEventListener("click", async () => {
  const ids = [...state.compareIds];
  const out = document.querySelector("#compare-out");
  if (ids.length !== 2) {
    out.textContent = "Нужны ровно две отмеченные сессии.";
    return;
  }
  if (!document.querySelector("#same-material").checked) {
    out.textContent = "Подтвердите, что это один и тот же материал.";
    return;
  }
  const response = await fetch("/api/compare", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ left: ids[0], right: ids[1], confirmed: true }),
  });
  const data = await response.json();
  if (!response.ok) {
    out.textContent = data.error || "Сравнение не выполнено.";
    return;
  }
  const deltas = data.deltas || {};
  out.innerHTML = `
    <div class="compare-cols">
      <div><b>Ошибка оси, центы</b><div>${deltas.left_pitch_error_cents ?? "—"} / ${deltas.right_pitch_error_cents ?? "—"}</div></div>
      <div><b>Контраст, дБ</b><div>${deltas.left_phrase_contrast_db ?? "—"} / ${deltas.right_phrase_contrast_db ?? "—"}</div></div>
    </div>
    ${(data.findings || []).map((item) => `<p>${escapeHtml(item.text)}</p>`).join("")}`;
});

document.querySelector("#export-json").addEventListener("click", () => {
  if (!state.analysis) return;
  const blob = new Blob([JSON.stringify(state.analysis, null, 2)], { type: "application/json" });
  download(blob, `${state.analysis.id || "analysis"}.json`);
});

document.querySelector("#export-png").addEventListener("click", () => {
  if (!state.analysis) return;
  const wave = document.querySelector("#wave");
  const cents = document.querySelector("#cents");
  const canvas = document.createElement("canvas");
  const width = Math.max(wave.width, 800);
  canvas.width = width;
  canvas.height = wave.height + cents.height + 80;
  const ctx = canvas.getContext("2d");
  ctx.fillStyle = "#12100c";
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  ctx.drawImage(wave, 0, 0);
  ctx.drawImage(cents, 0, wave.height + 40);
  canvas.toBlob((blob) => download(blob, `${state.analysis.id || "timeline"}.png`));
});

function download(blob, name) {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(blob);
  link.download = name;
  link.click();
  URL.revokeObjectURL(link.href);
}

let micContext = null;
let micTimer = null;
let micChunks = [];
let micStream = null;

document.querySelector("#mic").addEventListener("click", async () => {
  const button = document.querySelector("#mic");
  if (state.listening) {
    stopMic();
    button.textContent = "Включить микрофон";
    return;
  }
  try {
    micStream = await navigator.mediaDevices.getUserMedia({ audio: true });
  } catch (error) {
    setStatus("Микрофон не открылся. Можно разобрать файл без него.");
    return;
  }
  micContext = new AudioContext();
  const source = micContext.createMediaStreamSource(micStream);
  const processor = micContext.createScriptProcessor(4096, 1, 1);
  const mute = micContext.createGain();
  mute.gain.value = 0;
  source.connect(processor);
  processor.connect(mute);
  mute.connect(micContext.destination);
  processor.onaudioprocess = (event) => {
    micChunks.push(new Float32Array(event.inputBuffer.getChannelData(0)));
    const rate = micContext.sampleRate;
    let total = micChunks.reduce((sum, chunk) => sum + chunk.length, 0);
    while (total > rate * 2 && micChunks.length > 1) {
      total -= micChunks[0].length;
      micChunks.shift();
    }
  };
  state.listening = true;
  button.textContent = "Остановить микрофон";
  micTimer = setInterval(sendExercise, 900);
});

function stopMic() {
  state.listening = false;
  clearInterval(micTimer);
  if (micStream) micStream.getTracks().forEach((track) => track.stop());
  if (micContext) micContext.close();
  micStream = null;
  micContext = null;
  micChunks = [];
}

async function sendExercise() {
  if (!micContext || !micChunks.length) return;
  const rate = micContext.sampleRate;
  const merged = merge(micChunks);
  const blob = encodeWav(merged, rate);
  const response = await fetch("/api/exercise", { method: "POST", headers: { "Content-Type": "audio/wav" }, body: blob });
  if (!response.ok) return;
  const data = await response.json();
  drawLive(data.cents || []);
}

function drawLive(rows) {
  const canvas = document.querySelector("#live");
  const width = canvas.clientWidth || 700;
  const height = 120;
  const ratio = window.devicePixelRatio || 1;
  canvas.width = width * ratio;
  canvas.height = height * ratio;
  const ctx = canvas.getContext("2d");
  ctx.scale(ratio, ratio);
  ctx.clearRect(0, 0, width, height);
  ctx.strokeStyle = "#3a342c";
  ctx.beginPath();
  ctx.moveTo(0, height / 2);
  ctx.lineTo(width, height / 2);
  ctx.stroke();
  ctx.strokeStyle = "#8eacc4";
  ctx.beginPath();
  rows.forEach((row, index) => {
    const x = rows.length < 2 ? 0 : (index / (rows.length - 1)) * width;
    const y = height / 2 - (row[1] / 50) * (height * 0.36);
    if (index === 0) ctx.moveTo(x, y);
    else ctx.lineTo(x, y);
  });
  ctx.stroke();
}

function merge(chunks) {
  const length = chunks.reduce((sum, chunk) => sum + chunk.length, 0);
  const out = new Float32Array(length);
  let offset = 0;
  for (const chunk of chunks) {
    out.set(chunk, offset);
    offset += chunk.length;
  }
  return out;
}

function encodeWav(samples, rate) {
  const buffer = new ArrayBuffer(44 + samples.length * 2);
  const view = new DataView(buffer);
  const write = (offset, text) => {
    for (let i = 0; i < text.length; i++) view.setUint8(offset + i, text.charCodeAt(i));
  };
  write(0, "RIFF");
  view.setUint32(4, 36 + samples.length * 2, true);
  write(8, "WAVE");
  write(12, "fmt ");
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true);
  view.setUint16(22, 1, true);
  view.setUint32(24, rate, true);
  view.setUint32(28, rate * 2, true);
  view.setUint16(32, 2, true);
  view.setUint16(34, 16, true);
  write(36, "data");
  view.setUint32(40, samples.length * 2, true);
  let offset = 44;
  for (const sample of samples) {
    const clamped = Math.max(-1, Math.min(1, sample));
    view.setInt16(offset, clamped * 0x7fff, true);
    offset += 2;
  }
  return new Blob([buffer], { type: "audio/wav" });
}

window.addEventListener("resize", () => {
  if (state.analysis) {
    drawCents(state.analysis);
    drawPeaks();
  }
});

loadProfiles().then(loadSessions).catch(() => setStatus("Сервер разбора не ответил."));
