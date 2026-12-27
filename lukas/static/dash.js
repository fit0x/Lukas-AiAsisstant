/* Dashboard: every number is real. A value that isn't available is shown as such, never invented. */
const el = (tag, text = "", cls = "") => { const e = document.createElement(tag); e.textContent = text; if (cls) e.className = cls; return e; };
const GLOW = "#b98aff", TEXT = "#f1eaf9", DIM = "#a994c6", LINE = "#46306d";
function sharp(c) {                    // size the canvas to the screen so lines stay crisp
  const k = Math.min(2, devicePixelRatio || 1), w = c.clientWidth, h = c.clientHeight;
  if (c.width !== Math.round(w * k) || c.height !== Math.round(h * k)) { c.width = Math.round(w * k); c.height = Math.round(h * k); }
  const x = c.getContext("2d"); x.setTransform(k, 0, 0, k, 0, 0); x.clearRect(0, 0, w, h); return [x, w, h];
}
function chart(id, lines, {min = 0, max, fill = true, left = 34, marks = [], bottom = 0, unit = v => Math.round(v)} = {}) {
  const [x, w, h] = sharp($(id)); if (!w) return;
  const H = h - bottom - 6, Y = v => 3 + H - (v - min) / (max - min || 1) * H;
  x.font = "11px Bahnschrift, sans-serif"; x.fillStyle = DIM; x.strokeStyle = LINE; x.lineWidth = 1;
  for (const v of [min, (min + max) / 2, max]) { x.beginPath(); x.moveTo(left, Y(v)); x.lineTo(w, Y(v)); x.stroke(); x.fillText(unit(v), 0, Math.min(h - bottom - 1, Math.max(10, Y(v) + 4))); }
  for (const [i, label] of marks) x.fillText(label, Math.min(w - 28, left + i * (w - left)), h - 1);
  lines.forEach((v, n) => {
    if (v.length < 2) return; const X = i => left + i / (v.length - 1) * (w - left);
    x.beginPath(); v.forEach((y, i) => i ? x.lineTo(X(i), Y(y)) : x.moveTo(X(i), Y(y)));
    x.strokeStyle = n ? TEXT : GLOW; x.lineWidth = 1.6; x.setLineDash(n ? [4, 3] : []); x.stroke(); x.setLineDash([]);
    if (fill && !n) { x.lineTo(w, 3 + H); x.lineTo(left, 3 + H); x.fillStyle = "#7c3fe050"; x.fill(); }
  });
}
const size = b => b >= 1e9 ? (b / 1e9).toFixed(1) + " GB" : b >= 1e6 ? (b / 1e6).toFixed(1) + " MB" : Math.round(b / 1e3) + " KB";

/* this PC */
const cpu = [], down = [], up = []; let before = null;
const push = (a, v) => { a.push(v); if (a.length > 60) a.shift(); };
async function system() {
  const s = await api("/api/system");
  if (before) {
    push(cpu, s.cores.reduce((a, b) => a + b, 0) / s.cores.length); $("cpu").textContent = Math.round(cpu.at(-1)) + "%";
    const t = s.time - before.time; push(down, Math.max(0, s.down - before.down) / t); push(up, Math.max(0, s.up - before.up) / t);
    $("net").textContent = `↓ ${size(down.at(-1))}/s  ↑ ${size(up.at(-1))}/s`;
  }
  before = s; device = s.device;
  $("place").textContent = device;
  $("cores").replaceChildren(...s.cores.map(v => { const i = el("i"); i.style.height = v + "%"; return i; }));
  const rows = [["Memory", s.memory, `${size(s.memory_used)} of ${size(s.memory_total)}`], ["Storage", s.disk, size(s.disk_free) + " free"]];
  if (s.battery !== null) rows.push(["Battery", s.battery, s.battery + "%" + (s.charging ? " charging" : "")]);
  $("meters").replaceChildren(...rows.flatMap(([n, v, t]) => { const bar = el("dd", "", "bar"), i = el("i"); i.style.width = v + "%"; bar.append(i); return [el("dt", n), bar, el("dd", t)]; }));
  $("programs").replaceChildren(...s.programs.map(p => { const r = el("tr"); r.append(el("td", p.name), el("td", p.count), el("td", p.mb + " MB")); return r; }));
  const m = Math.floor(s.uptime / 60); $("uptime").textContent = `PC on for ${Math.floor(m / 1440)}d ${Math.floor(m / 60) % 24}h ${m % 60}m`;
  chart("cpu-chart", [cpu], {max: 100, unit: v => v + "%"});
  chart("net-chart", [down, up], {max: Math.max(1e5, ...down, ...up), left: 50, unit: v => v ? size(v) : "0"});
}

/* your day */
function clock() {
  const n = new Date(); $("clock").textContent = n.toLocaleTimeString("en-GB");
  $("date").textContent = n.toLocaleDateString("en-GB", {weekday: "long", day: "numeric", month: "long", year: "numeric"});
}
let home = null, forecast = null, failed = "";
async function weather() {
  const w = await api("/api/weather"); forecast = w.temps ? w : null; failed = w.error || ""; home = w.temps ? w : null;
  $("temp").textContent = w.temps ? Math.round(w.temp) + "°C" : "";
  $("sky").textContent = w.temps ? `${w.city}: ${w.sky}, feels like ${Math.round(w.feels)}°C, humidity ${w.humidity}%, wind ${Math.round(w.wind)} km/h` : w.error || "Add your city in Settings to see the weather.";
  $("weather-chart").hidden = !w.temps; drawWeather();
}
function drawWeather() {
  if (forecast) chart("weather-chart", [forecast.temps], {min: Math.floor(Math.min(...forecast.temps)) - 1, max: Math.ceil(Math.max(...forecast.temps)) + 1, bottom: 14,
    unit: v => Math.round(v) + "°", marks: [0, 8, 16, 23].map(i => [i / 23, forecast.hours[i]])});
}
async function activity() {
  const a = await api("/api/activity"), top = Math.max(1, ...a.counts), start = new Date(a.start + "T00:00");
  $("days").replaceChildren(..."MTWTFSS".split("").map(d => el("span", d)), ...a.counts.map((n, i) => {
    const e = el("i", "", i === a.today ? "now" : ""), px = n ? 6 + 9 * Math.sqrt(n / top) : 3, day = new Date(start); day.setDate(day.getDate() + i);
    e.style.width = e.style.height = px + "px"; e.style.opacity = i > a.today ? .15 : n ? 1 : .45; e.title = `${day.toLocaleDateString("en-GB")}: ${n} messages`; return e;
  }));
  $("reminders").replaceChildren(...a.reminders.map(r => { const l = el("li"), t = el("span", r.text); t.dir = "auto"; l.append(t, el("span", new Date(r.due * 1000).toLocaleString("en-GB", {weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit"}))); return l; }));
  if (!a.reminders.length) $("reminders").append(el("li", "None yet. Ask Lukas to remind you of something."));
  $("actions").replaceChildren(...a.actions.map(x => el("li", `${new Date(x.ts * 1000).toLocaleTimeString("en-GB", {hour: "2-digit", minute: "2-digit"})} ${x.tool.replaceAll("_", " ")}${x.outcome === "ok" ? "" : x.outcome === "declined" ? ": declined" : ": failed"}`, x.outcome === "ok" ? "" : "bad")));
  if (!a.actions.length) $("actions").append(el("li", "Nothing yet"));
}
window.showLinks = d => $("links").replaceChildren(...[["Gemini", d.secrets.gemini_key, "key saved"], ["Groq", d.secrets.groq_key, "key saved"], ["Claude", d.secrets.claude_key, "key saved"],
  ["Telegram", d.settings.telegram_owner && !d.telegram_error, "paired"], ["Google", d.accounts.google, "connected"],
  ["Speech", d.speech, "installed"], ["Your Chrome", d.chrome, "connected"]].map(([n, on, yes]) => { const l = el("li", n); l.append(el("span", on ? yes : "not set up", on ? "on" : "")); return l; }));

/* the globe: real land, real day and night, and a beam at your city */
const still = matchMedia("(prefers-reduced-motion: reduce)").matches, R = Math.PI / 180;
let land = new Float32Array(0), spin = 40, tilt = 18, zoom = 1, drawn = 0, swell = 0;
/* drag to turn, wheel to zoom, double-click to go back to your city */
let hold = null, pushX = 0, pushY = 0, restUntil = 0, goHome = false;
const orb = $("orb"), clampTilt = v => Math.max(-85, Math.min(85, v)), radius = () => Math.min(orb.clientWidth, orb.clientHeight) * .41 * zoom;
orb.onpointerdown = e => { if (e.button) return; hold = {x: e.clientX, y: e.clientY, t: e.timeStamp}; pushX = pushY = 0; goHome = false; orb.setPointerCapture(e.pointerId); };
orb.onpointermove = e => {
  if (!hold) return;
  const k = 57.3 / radius(), dx = -(e.clientX - hold.x) * k, dy = (e.clientY - hold.y) * k, dt = Math.max(1, e.timeStamp - hold.t) / 1000;
  spin += dx; tilt = clampTilt(tilt + dy); pushX = pushX * .5 + dx / dt * .5; pushY = pushY * .5 + dy / dt * .5; hold = {x: e.clientX, y: e.clientY, t: e.timeStamp};
};
orb.onpointerup = orb.onpointercancel = e => { if (hold && e.timeStamp - hold.t > 80) pushX = pushY = 0; pushX = Math.max(-90, Math.min(90, pushX)); pushY = Math.max(-30, Math.min(30, pushY)); hold = null; restUntil = performance.now() + 5000; };
orb.addEventListener("wheel", e => { e.preventDefault(); goHome = false; zoom = Math.max(.6, Math.min(3, zoom * Math.exp(-e.deltaY * .0012))); restUntil = performance.now() + 5000; }, {passive: false});
orb.ondblclick = () => { goHome = true; pushX = pushY = 0; };
const point = (lat, lon) => [Math.cos(lat * R) * Math.sin(lon * R), Math.sin(lat * R), Math.cos(lat * R) * Math.cos(lon * R)];
let coast = [], border = [], names = [], cities = [], device = "This PC";
const flat = a => { const out = new Float32Array(a.length / 2 * 3); for (let i = 0; i < a.length; i += 2) out.set(point(a[i] / 10, a[i + 1] / 10), i / 2 * 3); return out; };
fetch("/static/world.json").then(r => r.json()).then(w => { land = flat(w.land); coast = w.coast.map(flat); border = w.border.map(flat); const p = ([n, a, b]) => [n, point(a, b)]; names = w.names.map(p); cities = w.cities.map(p); });
/* particles: they rise from the globe and follow the real sound of Lukas's voice */
const bits = Array.from({length: 700}, (_, i) => ({a: i / 700 * Math.PI * 2, d: Math.random(), v: .4 + Math.random() * .9, s: 1.6 + Math.random() * 2.4, w: Math.random() * 7}));
let energy = 0, voice = 0;
function particles(g, cx, cy, r, dt, t, color) {
  const talking = state === "speaking", heard = loudness();
  voice += ((heard || (talking ? .35 + .3 * Math.sin(t / 130) * Math.sin(t / 370) : 0)) - voice) * .35; energy += ((talking ? 1 : 0) - energy) * Math.min(1, dt * 4);
  if (energy < .02) return;
  for (let k = 0; k < 3; k++) {
    g.fillStyle = k === 2 ? `rgba(255,255,255,${.9 * energy})` : `rgba(${color},${(.35 + k * .35) * energy})`; g.beginPath();
    for (let i = k; i < bits.length; i += 3) {
      const b = bits[i]; if (!still) { b.d += dt * b.v * (.12 + voice * .7); b.a += dt * (.12 + voice * .5) * (i % 2 ? 1 : -1); } if (b.d > 1) b.d -= 1;
      const tone = heard ? bins[2 + Math.floor(Math.abs(Math.sin(b.a * 1.5)) * 46)] / 255 : voice, far = r * (1.02 + b.d * (.1 + tone * .42)) + Math.sin(b.w + t / 300) * 4 * voice, size = b.s * (1 - b.d * .6) * (1 + voice * .5);
      g.rect(cx + Math.cos(b.a) * far - size / 2, cy + Math.sin(b.a) * far - size / 2, size, size);
    }
    g.fill();
  }
}
function sun() {
  const n = new Date(), day = (Date.UTC(n.getUTCFullYear(), n.getUTCMonth(), n.getUTCDate()) - Date.UTC(n.getUTCFullYear(), 0, 0)) / 864e5;
  return point(-23.44 * Math.cos(R * 360 / 365 * (day + 10)), 180 - (n.getUTCHours() + n.getUTCMinutes() / 60) * 15);
}
let light = sun(); setInterval(() => light = sun(), 60000);
function globe(t) {
  requestAnimationFrame(globe);
  const busy = state !== "idle" || level > .05; if (t - drawn < (hold || goHome || Math.abs(pushX) + Math.abs(pushY) > 1 ? 15 : busy ? 33 : 60)) return;      // light on the processor, which the local AI needs
  const dt = Math.min(.1, (t - drawn) / 1000); drawn = t;
  if (goHome) {
    const far = (((home?.lon ?? spin) - spin) % 360 + 540) % 360 - 180, up = (home ? home.lat : 18) - tilt, k = still ? 1 : Math.min(1, dt * 6);
    spin += far * k; tilt += up * k; zoom += (1 - zoom) * k; restUntil = t + 5000;
    if (Math.abs(far) + Math.abs(up) + Math.abs(zoom - 1) * 50 < .3) goHome = false;
  } else if (!hold) {
    if (!still) { spin += pushX * dt; tilt = clampTilt(tilt + pushY * dt); }
    pushX *= Math.exp(-dt * 3); pushY *= Math.exp(-dt * 3);
  }
  if (!still && !hold && !goHome && t > restUntil) spin -= dt * ({thinking: 40, speaking: 12, listening: 9}[state] || 4);
  swell += ((state === "speaking" ? voice : Math.min(1, level)) - swell) * .2;
  const [g, w, h] = sharp($("orb")), cx = w / 2, cy = h / 2, r = Math.min(w, h) * .41 * zoom, amber = state === "waiting";
  const ca = Math.cos(-spin * R), sa = Math.sin(-spin * R), ct = Math.cos(tilt * R), st = Math.sin(tilt * R);
  const turn = (x, y, z) => { const X = x * ca + z * sa, Z = z * ca - x * sa; return [X, y * ct - Z * st, y * st + Z * ct]; };
  const color = amber ? "255,190,107" : "185,138,255";
  const halo = g.createRadialGradient(cx, cy, r * .96, cx, cy, r * (1.12 + swell * .12)); halo.addColorStop(0, `rgba(${color},${.28 + swell * .3})`); halo.addColorStop(1, `rgba(${color},0)`);
  g.fillStyle = halo; g.beginPath(); g.arc(cx, cy, r * 1.25, 0, 7); g.fill(); g.fillStyle = "#0f081b"; g.beginPath(); g.arc(cx, cy, r, 0, 7); g.fill();
  g.lineWidth = 1; g.strokeStyle = `rgba(${color},.24)`; g.beginPath();
  const path = (a, b, f) => { let pen = false; for (let i = a; i <= b; i += 5) { const [x, y, z] = turn(...f(i)); if (z > 0) { pen ? g.lineTo(cx + x * r, cy - y * r) : g.moveTo(cx + x * r, cy - y * r); pen = true; } else pen = false; } };
  for (let lat = -60; lat <= 60; lat += 20) path(-180, 180, lon => point(lat, lon));
  for (let lon = -180; lon < 180; lon += 30) path(-90, 90, lat => point(lat, lon));
  g.stroke(); g.strokeStyle = `rgba(${color},.7)`; g.beginPath(); g.arc(cx, cy, r, 0, 7); g.stroke();
  const trace = (lines, style, width) => {
    g.strokeStyle = style; g.lineWidth = width; g.beginPath();
    for (const p of lines) for (let i = 0, pen = false; i < p.length; i += 3) {
      const X = p[i] * ca + p[i + 2] * sa, Z = p[i + 2] * ca - p[i] * sa; if (p[i + 1] * st + Z * ct < 0) { pen = false; continue; }
      const px = cx + X * r, py = cy - (p[i + 1] * ct - Z * st) * r; pen ? g.lineTo(px, py) : g.moveTo(px, py); pen = true;
    }
    g.stroke();
  };
  const dot = Math.max(1, Math.min(3, r / 260)), groups = [new Path2D(), new Path2D()];
  for (let i = 0; i < land.length; i += 3) {
    const X = land[i] * ca + land[i + 2] * sa, Z = land[i + 2] * ca - land[i] * sa, z = land[i + 1] * st + Z * ct; if (z < .02) continue;
    const y = land[i + 1] * ct - Z * st, lit = land[i] * light[0] + land[i + 1] * light[1] + land[i + 2] * light[2] > 0;
    groups[+lit].rect(cx + X * r - dot / 2, cy - y * r - dot / 2, dot, dot);
  }
  g.fillStyle = `rgba(${color},.42)`; g.fill(groups[0]); g.fillStyle = amber ? "#ffe0b0" : "#eadcff"; g.fill(groups[1]);
  trace(border, `rgba(${color},.55)`, .8); trace(coast, `rgba(${color},.95)`, 1.2);
  /* names: biggest first, more as you zoom in, never on top of each other */
  const boxes = [], room = (x, y, w, h) => { if (boxes.some(b => x < b[0] + b[2] && b[0] < x + w && y < b[1] + b[3] && b[1] < y + h)) return false; boxes.push([x, y, w, h]); return true; };
  const label = (text, px, py, font, fill) => { g.font = font; const wide = g.measureText(text).width; if (!room(px - wide / 2 - 4, py - 9, wide + 8, 16)) return; g.strokeStyle = "#0d0716"; g.lineWidth = 4; g.lineJoin = "round"; g.strokeText(text, px - wide / 2, py + 4); g.fillStyle = fill; g.fillText(text, px - wide / 2, py + 4); };
  let mine = null;
  if (home) { const [x, y, z] = turn(...point(home.lat, home.lon)); if (z > 0) { mine = [cx + x * r, cy - y * r, x, y]; boxes.push([mine[0] - 14, mine[1] - 14, 28, 28]); } }
  for (const [n, p] of names.slice(0, Math.round(r / 7 * zoom))) { const [x, y, z] = turn(...p); if (z > .25) label(n, cx + x * r, cy - y * r, "12px Bahnschrift, sans-serif", "#fff"); }
  for (const [n, p] of cities) {
    const [x, y, z] = turn(...p); if (z < .1) continue; const px = cx + x * r, py = cy - y * r;
    g.fillStyle = "#ffbe6b"; g.beginPath(); g.arc(px, py, zoom > 1.3 ? 2.6 : 1.7, 0, 7); g.fill(); if (zoom > 1.3 && z > .3) label(n, px, py - 11, "11px Bahnschrift, sans-serif", "#ffbe6b");
  }
  if (mine) {
    const [px, py, x, y] = mine, n = Math.hypot(x, y) || 1, long = Math.min(w, h) * (.17 + swell * .08), ex = px + x / n * long, ey = py - y / n * long;
    g.strokeStyle = g.fillStyle = "#ffbe6b"; g.lineWidth = 1.8; g.beginPath(); g.moveTo(px, py); g.lineTo(ex, ey); g.stroke(); g.beginPath(); g.arc(px, py, 3.6, 0, 7); g.fill();
    const wave = still ? .5 : t / 1400 % 1; g.globalAlpha = 1 - wave; g.beginPath(); g.arc(px, py, 4 + wave * 18, 0, 7); g.stroke(); g.globalAlpha = 1;
    g.font = "600 15px Bahnschrift, sans-serif"; const wide = g.measureText(device).width + 16, bx = x < 0 ? ex - wide : ex;
    g.fillStyle = "#0d0716"; g.fillRect(bx, ey - 13, wide, 26); g.lineWidth = 1.2; g.strokeRect(bx, ey - 13, wide, 26); g.fillStyle = "#ffbe6b"; g.fillText(device, bx + 8, ey + 5);
  }
  particles(g, cx, cy, r, dt, t, color);
}
requestAnimationFrame(globe);

/* refresh */
const every = (fn, ms) => {              // pauses while the window is hidden and catches up when it returns
  let next = 0;
  const go = async () => { if (document.hidden || Date.now() < next) return; next = Date.now() + ms - 50; try { await fn(); } catch { next = Date.now() + Math.min(ms, 20000); } };
  go(); setInterval(go, Math.min(ms, 5000)); document.addEventListener("visibilitychange", go);
};
clock(); setInterval(clock, 1000); async function news() {
  const rows = await api("/api/news"); if (!rows.length) { $("news").replaceChildren(el("li", "News isn't available right now.")); throw 0; }
  $("news").replaceChildren(...rows.map(n => { const l = el("li"), a = el("a", n.title), h = Math.max(0, Math.round((Date.now() / 1000 - n.time) / 3600)); a.href = n.link; a.onclick = e => { e.preventDefault(); api("/api/open", {url: n.link}); }; l.append(a, el("span", `${n.source}, ${h ? h + "h ago" : "just now"}`)); return l; }));
}
every(news, 600000); setInterval(() => { if (!document.hidden && !$("settings").open) loadSettings().catch(() => {}); }, 15000); every(system, 2000); every(activity, 5000);
every(async () => { const first = !home; await weather(); if (first && home) spin = home.lon + 25; if (failed) throw failed; }, 300000);
$("settings").addEventListener("close", () => weather().catch(() => {})); addEventListener("resize", drawWeather);
