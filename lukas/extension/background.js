importScripts("config.js");           // {port, token}, written by Lukas on this PC
let ws = null, tab = null, beat = null;
const wait = ms => new Promise(r => setTimeout(r, ms));
function connect() {
  if (ws && ws.readyState < 2) return;
  ws = new WebSocket(`ws://127.0.0.1:${LUKAS.port}/chrome`);
  ws.onopen = () => { ws.send(JSON.stringify({token: LUKAS.token})); clearInterval(beat); beat = setInterval(() => ws.readyState === 1 && ws.send("{}"), 20000); chrome.action.setBadgeText({text: "on"}); };
  ws.onclose = () => { clearInterval(beat); chrome.action.setBadgeText({text: ""}); };
  ws.onerror = () => {};
  ws.onmessage = async ({data}) => {
    const {id, cmd, args} = JSON.parse(data); let reply;
    try { reply = {id, ok: await run[cmd](...args)}; } catch (e) { reply = {id, error: String(e.message || e)}; }
    ws.send(JSON.stringify(reply));
  };
}
async function current() {
  if (tab !== null) try { return await chrome.tabs.get(tab); } catch { tab = null; }
  const [t] = await chrome.tabs.query({active: true, lastFocusedWindow: true}); if (!t) throw new Error("No open tab."); tab = t.id; return t;
}
async function settle() {              // wait for a click or address to finish loading
  await wait(500); for (let i = 0; i < 40; i++) { const t = await current(); if (t.status === "complete") break; await wait(300); } await wait(700);
}
async function page(name, ...args) {
  const t = await current();
  if (!/^https?:/.test(t.url || "") || t.url.startsWith(`http://127.0.0.1:${LUKAS.port}`) || t.url.startsWith(`http://localhost:${LUKAS.port}`)) throw new Error("Lukas can't work on this kind of page. Open a website first.");
  await chrome.scripting.executeScript({target: {tabId: t.id}, files: ["page.js"]});
  const [r] = await chrome.scripting.executeScript({target: {tabId: t.id}, args: [name, args], func: (n, a) => { try { return {ok: lukasPage[n](...a)}; } catch (e) { return {error: e.message}; } }});
  if (r.result?.error) throw new Error(r.result.error); return r.result?.ok;
}
const run = {
  tabs: async () => (await chrome.tabs.query({})).filter(t => /^https?:/.test(t.url || "")).map(t => ({id: t.id, title: t.title, url: t.url, active: t.id === tab})),
  use: async id => { const t = await chrome.tabs.update(id, {active: true}); tab = t.id; await settle(); return page("scan"); },
  open: async url => { let t; try { t = await chrome.tabs.create({url, active: true}); } catch { t = (await chrome.windows.create({url})).tabs[0]; } tab = t.id; await settle(); return page("scan"); },
  scan: () => page("scan"), info: n => page("info", n),
  click: async n => { const before = tab; await page("click", n); await wait(300); const kids = await chrome.tabs.query({}); const kid = kids.filter(t => t.openerTabId === before && t.id > before).at(-1); if (kid && Date.now() - (kid.lastAccessed || 0) < 5000) tab = kid.id; await settle(); return page("scan"); },
  type: async (n, text, enter) => { await page("type", n, text, enter); if (enter) await settle(); return page("scan"); },
  scroll: async w => { await page("scroll", w); await wait(700); return page("scan"); },
  back: async () => { await chrome.tabs.goBack((await current()).id); await settle(); return page("scan"); },
  close: async () => { await chrome.tabs.remove((await current()).id); tab = null; return "Closed the tab."; }
};
chrome.alarms.create("connect", {periodInMinutes: .5}); chrome.alarms.onAlarm.addListener(connect);
chrome.runtime.onStartup.addListener(connect); chrome.runtime.onInstalled.addListener(connect); chrome.action.onClicked.addListener(connect);
connect();
