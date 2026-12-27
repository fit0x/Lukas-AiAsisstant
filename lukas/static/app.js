const $ = id => document.getElementById(id);
const api = async (path, body) => {
  const r = await fetch(path, body === undefined ? {} : {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)});
  if (!r.ok) { let t = await r.text(); try { t = JSON.parse(t).detail; } catch {} throw new Error(t); }
  return r.json();
};
let isPrivate = false, voiceOn = true, state = "idle", level = 0, speaking = false, awakeUntil = 0;
const LABEL = {idle: "Ready", thinking: "Thinking", waiting: "Waiting for your approval", listening: "Listening", speaking: "Speaking"};
function setState(s) { state = s; $("state").textContent = s === "idle" && mic ? "Say “Hey Lukas”" : LABEL[s] || s; }

/* chat */
function show(m) {
  document.body.classList.remove("empty");
  const d = document.createElement("div");
  d.className = `msg ${m.role}${m.private >= 2 ? " gemini" : m.private ? " private" : ""}`; d.dir = "auto"; d.textContent = m.role === "assistant" ? m.text.replace(/\*\*|`/g, "") : m.text;
  $("log").append(d); $("log").scrollTop = $("log").scrollHeight;
}
async function send(text) {
  try { const a = await api("/api/chat", {text, private: isPrivate}); await speak(a.text.replace(/^\[.*\]$/gm, "").trim(), a.private); }
  catch (e) { show({role: "assistant", text: "Something went wrong: " + e.message}); setState("idle"); }
}
$("form").onsubmit = e => { e.preventDefault(); const t = $("text").value.trim(); if (t) { $("text").value = ""; send(t); } };
$("text").onkeydown = e => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); $("form").requestSubmit(); } };

/* approvals: always plain text, never HTML */
function approval(e) {
  if (document.getElementById("a" + e.id)) return;
  const box = document.createElement("div"); box.className = "approval"; box.id = "a" + e.id; box.setAttribute("role", "alertdialog");
  const h = document.createElement("h2"); h.textContent = "Allow this? " + e.tool.replaceAll("_", " ");
  const p = document.createElement("pre"); p.dir = "auto";
  p.textContent = Object.entries(e.args).map(([k, v]) => `${k}: ${v}`).join("\n") + (e.reason ? "\n\n" + e.reason : "");
  const row = document.createElement("div"); row.className = "row";
  for (const [label, yes] of [["Allow once", true], ["Decline", false]]) {
    const b = document.createElement("button"); b.textContent = label; if (yes) b.className = "main";
    b.onclick = () => { row.querySelectorAll("button").forEach(x => x.disabled = true); api("/api/approve", {id: e.id, yes}); };
    row.append(b);
  }
  box.append(h, p, row); $("approvals").append(box);
}
function connect() {
  const ws = new WebSocket(`ws://${location.host}/ws`);
  ws.onmessage = ({data}) => {
    const e = JSON.parse(data);
    if (e.type === "message") show(e);
    if (e.type === "status") { if (!speaking) setState(e.state); if (e.brain) $("brain").textContent = "using " + e.brain; }
    if (e.type === "approval") approval(e);
    if (e.type === "approval_done") document.getElementById("a" + e.id)?.remove();
    if (e.type === "activity") $("activity").textContent = `${e.tool.replaceAll("_", " ")}: ${e.state}`;
    if (e.type === "reminder") { show({role: "assistant", text: "⏰ " + e.text}); speak(e.text, true); }
    if (e.type === "settings") loadSettings();
  };
  ws.onclose = () => { $("brain").textContent = "disconnected"; $("approvals").replaceChildren(); setTimeout(connect, 3000); };
  ws.onopen = loadSettings;
}

/* speaking: sentence by sentence, fetching the next while the current one plays */
let turnId = 0, stopSpeech = () => {};
let sound = null; const bins = new Uint8Array(128);
function meter(a) {                     // only when the sound engine is running, otherwise the voice would go silent
  try {
    sound ??= (() => { const c = new AudioContext(), n = c.createAnalyser(); n.fftSize = 256; n.smoothingTimeConstant = .6; n.connect(c.destination); return {c, n}; })();
    if (sound.c.state === "running") sound.c.createMediaElementSource(a).connect(sound.n); else sound.c.resume().catch(() => {});
  } catch {}
}
function loudness() {                   // 0 to 1, with bins[] holding the tones
  if (!speaking || !sound || sound.c.state !== "running") return 0;
  sound.n.getByteFrequencyData(bins); let s = 0; for (let i = 2; i < 50; i++) s += bins[i]; return Math.min(1, s / 48 / 130);
}
const play = blob => new Promise(done => {
  const a = new Audio(URL.createObjectURL(blob)); let at = -1, stuck = 0;
  const watch = setInterval(() => { stuck = a.currentTime === at ? stuck + 1 : 0; at = a.currentTime; if (stuck >= 6) end(); }, 500);     // never wait forever on silent audio
  const end = () => { clearInterval(watch); a.pause(); URL.revokeObjectURL(a.src); done(); };
  a.onended = a.onerror = end; stopSpeech = end; meter(a); a.play().catch(end);
});
const audio = async (path, body) => { const r = await fetch(path, {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)}); if (!r.ok) throw new Error("voice"); return r.blob(); };
/* plays the voice while it is still arriving */
async function playLive(text, id) {
  const stop = new AbortController(), r = await fetch("/api/speak", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({text, private: false}), signal: stop.signal});
  if (!r.ok) throw new Error("voice"); if (id !== turnId || !voiceOn) return stop.abort();
  const media = new MediaSource(), a = new Audio(URL.createObjectURL(media)), reader = r.body.getReader(); let at = -1, stuck = 0, end;
  const over = new Promise(done => end = () => { clearInterval(watch); stop.abort(); a.pause(); URL.revokeObjectURL(a.src); done(); });
  const watch = setInterval(() => { stuck = a.currentTime === at ? stuck + 1 : 0; at = a.currentTime; if (stuck >= 16) end(); }, 500);
  a.onended = a.onerror = end; stopSpeech = end; meter(a);
  media.onsourceopen = async () => {
    try {
      const buffer = media.addSourceBuffer("audio/mpeg"), ready = () => new Promise(ok => buffer.addEventListener("updateend", ok, {once: true})); let first = true;
      for (;;) { const {value, done} = await reader.read(); if (done) break; const w = ready(); buffer.appendBuffer(value); await w; if (first) { first = false; a.play().catch(end); } }
      media.endOfStream();
    } catch { if (media.readyState === "open") try { media.endOfStream(); } catch {} }
  };
  await over;
}
async function speak(text, priv) {
  const id = ++turnId; stopSpeech();
  if (!voiceOn || !text) return;
  speaking = true; setState("speaking");
  try {
    if (priv) throw new Error("private");
    await playLive(text, id);
  } catch {                                 // private replies, or no internet: use a voice built into Windows
    const lang = /[\u0600-\u06ff]/.test(text) ? "ar" : "en", v = speechSynthesis.getVoices().find(x => x.localService && x.lang.startsWith(lang));
    if (v && id === turnId) await new Promise(done => { const u = new SpeechSynthesisUtterance(text.slice(0, 1500)); u.voice = v; u.lang = v.lang; u.onend = u.onerror = done; stopSpeech = () => { speechSynthesis.cancel(); done(); }; speechSynthesis.speak(u); });
  } finally { if (id === turnId) { speaking = false; if (mic) awakeUntil = Date.now() + 8000; setState(mic ? "listening" : "idle"); } }
}
$("mute").onclick = () => { voiceOn = !voiceOn; if (!voiceOn) stopSpeech(); $("mute").textContent = "Voice replies: " + (voiceOn ? "on" : "off"); $("mute").setAttribute("aria-pressed", !voiceOn); };
$("private").onclick = () => { isPrivate = !isPrivate; $("private").textContent = "Private: " + (isPrivate ? "on" : "off"); $("private").setAttribute("aria-pressed", isPrivate); };

/* listening: record only while someone speaks, then ask the local model whether the name was said */
let mic = null;
function wav(chunks, rate) {
  const all = new Float32Array(chunks.reduce((n, c) => n + c.length, 0)); let o = 0; for (const c of chunks) { all.set(c, o); o += c.length; }
  const step = rate / 16000, n = Math.floor(all.length / step), v = new DataView(new ArrayBuffer(44 + n * 2));
  const s = (at, t) => [...t].forEach((c, i) => v.setUint8(at + i, c.charCodeAt(0)));
  s(0, "RIFF"); v.setUint32(4, 36 + n * 2, true); s(8, "WAVEfmt "); v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true);
  v.setUint32(24, 16000, true); v.setUint32(28, 32000, true); v.setUint16(32, 2, true); v.setUint16(34, 16, true); s(36, "data"); v.setUint32(40, n * 2, true);
  for (let i = 0; i < n; i++) {                       // average each step so high frequencies don't fold into speech
    const a = Math.floor(i * step), b = Math.max(a + 1, Math.floor((i + 1) * step)); let x = 0; for (let j = a; j < b; j++) x += all[j];
    v.setInt16(44 + i * 2, Math.max(-1, Math.min(1, x / (b - a))) * 32767, true);
  }
  return v.buffer;
}
async function startMic() {
  const stream = await navigator.mediaDevices.getUserMedia({audio: {echoCancellation: true, noiseSuppression: true, channelCount: 1}});
  const ctx = new AudioContext(); await ctx.audioWorklet.addModule("/static/mic.js");
  const node = new AudioWorkletNode(ctx, "mic"); ctx.createMediaStreamSource(stream).connect(node);
  let before = [], clip = null, quiet = 0, noise = 0.004, busy = false;
  node.port.onmessage = ({data}) => {
    const rms = Math.sqrt(data.reduce((s, x) => s + x * x, 0) / data.length); level = Math.max(rms * 8, level * .9);
    if (speaking || busy || state === "thinking") { clip = null; before = []; return; }
    const loud = rms > Math.max(.012, noise * 3), sec = data.length / ctx.sampleRate;
    if (!clip) {
      if (!loud) noise = noise * .98 + rms * .02;
      before.push(data); if (before.length * sec > .4) before.shift();
      if (loud) { clip = before; before = []; quiet = 0; }
      return;
    }
    clip.push(data); quiet = loud ? 0 : quiet + sec;
    if (quiet > .7 || clip.length * sec > 20) {
      const done = clip; clip = null;
      if (done.length * sec < 1.3) return;
      busy = true; heard(wav(done, ctx.sampleRate)).finally(() => busy = false);
    }
  };
  mic = {stop() { stream.getTracks().forEach(t => t.stop()); ctx.close(); }};
}
async function heard(audio) {
  const awake = Date.now() < awakeUntil;
  const r = await fetch(`/api/voice?awake=${awake}&private=${isPrivate}`, {method: "POST", body: audio});
  if (!r.ok) { const e = await r.json().catch(() => ({})); show({role: "assistant", text: e.detail || "I couldn't process that audio."}); toggleMic(false); return; }
  const {woke, text} = await r.json();
  if (!woke) return;
  if (text) { awakeUntil = 0; send(text); } else { awakeUntil = Date.now() + 10000; setState("listening"); }
}
async function toggleMic(on) {
  if (!on) { mic?.stop(); mic = null; level = 0; }
  else try { await startMic(); api("/api/do/warm", {}).catch(() => {}); } catch (e) { show({role: "assistant", text: "I can't use the microphone: " + e.message}); }
  localStorage.mic = mic ? "1" : ""; api("/api/settings", {settings: {listen: !!mic}}).catch(() => {});
  $("mic").setAttribute("aria-pressed", !!mic); $("mic").textContent = mic ? "Turn off microphone" : "Turn on “Hey Lukas”"; setState("idle");
}
$("mic").onclick = () => toggleMic(!mic);
setInterval(() => { if (mic && state === "listening" && !speaking && Date.now() > awakeUntil) setState("idle"); }, 500);

/* settings */
const SOURCES = {email: "Email", calendar: "Calendar", files: "Files and commands", browser: "Lukas's browser"};
const boxes = kind => document.querySelectorAll(`[data-${kind}]`);
async function loadSettings(data) {
  const d = data?.settings ? data : await api("/api/settings");
  $("brain").textContent = d.brains.length ? "brain: " + d.brains.join(", ") : "brain: local only";
  boxes("secret").forEach(e => { const saved = d.secrets[e.dataset.secret]; e.classList.toggle("saved", saved); e.placeholder = saved ? "✓ Saved and hidden. Paste here to replace" : "Not set"; });
  const mark = (id, on, yes, no = "Not set up") => { $(id).textContent = on ? "✓ " + yes : no; $(id).className = on ? "on" : ""; };
  mark("s-brain", d.brains.length, "Ready"); mark("speech", d.speech, "Installed"); mark("tg", d.settings.telegram_owner && !d.telegram_error, "Paired", d.telegram_error || "Not set up");
  mark("s-chrome", d.chrome, "Connected", "Not connected"); mark("s-google", d.accounts.google, "Connected");
  $("install").hidden = d.speech; $("installed").hidden = !d.speech;
  window.showLinks?.(d);
  return d;
}
/* fields are filled only when the panel opens, so a refresh never wipes what is being typed */
$("open-settings").onclick = async () => {
  const d = await loadSettings(); $("note").textContent = ""; $("online-speech").checked = d.settings.online_speech; $("greeting").checked = d.settings.greeting;
  await showVoices(d);
  boxes("setting").forEach(e => { const v = d.settings[e.dataset.setting]; e.value = Array.isArray(v) ? v.join(",") : v; });
  $("sources").replaceChildren(...Object.entries(SOURCES).map(([k, name]) => { const l = document.createElement("label"), c = document.createElement("input"); c.type = "checkbox"; c.value = k; c.checked = d.settings.private_sources.includes(k); l.append(c, " " + name); return l; }));
  $("settings").showModal();
};
async function save() {
  const settings = {private_sources: [...document.querySelectorAll("#sources input:checked")].map(e => e.value), online_speech: $("online-speech").checked, greeting: $("greeting").checked}, secrets = {}, sent = [];
  document.querySelectorAll("#voices input:checked").forEach(e => settings["voice_" + e.name.slice(-2)] = e.value);
  boxes("setting").forEach(e => settings[e.dataset.setting] = e.dataset.setting === "providers" ? e.value.split(",") : e.value.trim());
  boxes("secret").forEach(e => { if (e.value.trim()) { secrets[e.dataset.secret] = e.value; sent.push([e, e.value]); } });
  const d = await api("/api/settings", {settings, secrets});
  sent.forEach(([e, v]) => { if (e.value === v) e.value = ""; });     // clear a key only after it is stored
  await loadSettings(d);
}
async function saveAndClose() {
  try { await save(); $("settings").close(); }
  catch (e) { $("note").textContent = "Not saved: " + e.message; }
}
async function showVoices(d) {
  const {voices, rates} = await api("/api/voices");
  $("rate").replaceChildren(...Object.entries(rates).map(([v, name]) => new Option(name, v)));
  $("voices").replaceChildren(...[["en", "English"], ["ar", "العربية"]].map(([lang, title]) => {
    const set = document.createElement("fieldset"), head = document.createElement("legend"); head.textContent = title; set.append(head);
    for (const [id, name] of Object.entries(voices[lang])) {
      const l = document.createElement("label"), c = document.createElement("input"); c.type = "radio"; c.name = "voice-" + lang; c.value = id; c.checked = d.settings["voice_" + lang] === id;
      c.onclick = async () => {
        const mine = ++turnId; stopSpeech(); speaking = true; l.classList.add("busy");
        try { const b = await audio("/api/sample", {voice: id, rate: $("rate").value}); l.classList.remove("busy"); if (mine === turnId) await play(b); }
        catch { $("note").textContent = "That example couldn't play. Try again."; } finally { l.classList.remove("busy"); if (mine === turnId) { speaking = false; setState(mic ? "listening" : "idle"); } }
      };
      l.append(c, " " + name); set.append(l);
    }
    return set;
  }));
}
$("close").onclick = saveAndClose;
$("settings").oncancel = e => { e.preventDefault(); saveAndClose(); };
$("settings").onclick = e => { if (e.target === $("settings") && e.clientX < $("settings").getBoundingClientRect().left) saveAndClose(); };
document.querySelectorAll("[data-do]").forEach(b => b.onclick = async () => {
  if (b.dataset.do === "clear" && !confirm("Delete the whole chat history from this PC?")) return;
  b.disabled = true; $("note").textContent = "Working on it...";
  try { await save(); const r = await api("/api/do/" + b.dataset.do, {}); if (b.dataset.do === "clear") { $("log").replaceChildren(); document.body.classList.add("empty"); } await loadSettings(); $("note").textContent = r.text; if (r.copy) { const c = document.createElement("code"); c.textContent = r.copy; $("note").append(document.createElement("br"), c); } }
  catch (e) { $("note").textContent = e.message; } finally { b.disabled = false; }
});

async function begin() {
  if (location.search === "?connections") {           // opened from the Lukas window: only the setup page
    document.title = "Lukas: Connect"; document.body.classList.add("connections"); $("settings-title").textContent = "CONNECT"; document.querySelectorAll("#settings>details").forEach(d => d.open = false); connect(); $("open-settings").click(); $("settings").addEventListener("close", () => { document.body.classList.add("saved"); }); return;
  }
  (await api("/api/history")).forEach(show); connect();
  const {text} = await api("/api/greet", {});
  if (text) { show({role: "assistant", text}); await speak(text.replace(/^\[.*\]$/gm, "").trim(), false); }
  if ((localStorage.mic || (await api("/api/settings")).settings.listen) && !mic) toggleMic(true);        // keep listening if it was on last time
}
begin();
