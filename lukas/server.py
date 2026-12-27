"""Local web server for the Lukas screen. Listens on this PC only."""
import asyncio, contextlib, hmac, json, os, secrets as rnd
from pathlib import Path
from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, RedirectResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from . import brain, ears, greeting, stats, voice
from .agent import agent
from .chrome_link import chrome
from .hub import hub
from .store import DEFAULTS, SECRET_NAMES, db, secrets, settings
from .telegram import telegram
from .tools import accounts, browser
from .tools.memory import due_reminders

PORT = int(os.environ.get("LUKAS_PORT", 8765))
HOSTS = {f"127.0.0.1:{PORT}", f"localhost:{PORT}"}
STATIC = Path(__file__).parent / "static"
session, control, launch = rnd.token_urlsafe(32), rnd.token_urlsafe(32), {"code": rnd.token_urlsafe(32)}


async def reminder_loop():
    while True:
        for r in due_reminders():
            await hub.emit("reminder", text=r["text"])
            if not hub.screens:
                if hub.notify:
                    hub.notify(r["text"])
                try:
                    await ears.say(r["text"])
                except Exception as e:
                    print("Reminder voice:", type(e).__name__, flush=True)
        await asyncio.sleep(5)


@contextlib.asynccontextmanager
async def life(app):
    greeting.prepare()
    if secrets.get("chrome_token"):
        chrome.prepare(PORT)        # keep the installed copy up to date
    jobs = [asyncio.create_task(telegram.loop()), asyncio.create_task(reminder_loop()), asyncio.create_task(ears.loop())]
    yield
    for j in jobs:
        j.cancel()
    await browser.close()


app = FastAPI(lifespan=life, docs_url=None, redoc_url=None, openapi_url=None)


def signed_in(cookies):
    return hmac.compare_digest(cookies.get("lukas", "").encode(), session.encode())


@app.middleware("http")
async def guard(request: Request, call_next):
    """Other websites open on this PC must not be able to talk to Lukas."""
    if request.headers.get("host") not in HOSTS:
        return Response("Wrong address", 403)
    if request.url.path == "/control":          # a second launch asks the running Lukas to open its window
        if request.method != "POST" or not hmac.compare_digest(request.headers.get("x-lukas", "").encode(), control.encode()):
            return Response("No", 403)
        if hub.open_window:
            hub.open_window()
        return Response("ok")
    if request.url.path != "/start" and not signed_in(request.cookies):
        return Response("Open Lukas with Start Lukas.cmd", 401)
    if request.method != "GET" and request.headers.get("origin") not in {"http://" + h for h in HOSTS}:
        return Response("Wrong origin", 403)
    r = await call_next(request)
    r.headers["Content-Security-Policy"] = ("default-src 'self'; style-src 'self' 'unsafe-inline'; media-src blob:; "
                                            "worker-src 'self' blob:; script-src 'self' blob:; frame-ancestors 'none'")
    r.headers["Cache-Control"], r.headers["Referrer-Policy"] = "no-store", "no-referrer"
    return r


@app.get("/start")
async def start(code: str, view: str = ""):
    """A one-time code from the launcher becomes the session cookie."""
    if not launch["code"] or not hmac.compare_digest(code.encode(), launch["code"].encode()):
        raise HTTPException(401, "This link was already used. Start Lukas again.")
    launch["code"] = ""
    r = RedirectResponse("/?connections" if view == "connections" else "/")
    r.set_cookie("lukas", session, httponly=True, samesite="strict")
    return r


@app.get("/")
async def home():
    return FileResponse(STATIC / "index.html")


@app.websocket("/ws")
async def ws(sock: WebSocket):
    if sock.headers.get("host") not in HOSTS or sock.headers.get("origin") not in {"http://" + h for h in HOSTS} or not signed_in(sock.cookies):
        return await sock.close(4401)
    await sock.accept()
    send = sock.send_json
    hub.listeners.append(send)
    hub.screens += 1
    try:
        for _, event in list(hub.pending.values()):
            await send({"type": "approval", **event})
        while True:
            await sock.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        hub.listeners.remove(send)
        hub.screens -= 1


@app.websocket("/chrome")
async def chrome_socket(sock: WebSocket):
    if sock.headers.get("host") not in HOSTS:
        return await sock.close(4403)
    await chrome.serve(sock)


@app.post("/api/open")
async def open_link(request: Request):
    """News links open in the user's normal browser."""
    url = str((await request.json()).get("url", ""))
    if not url.startswith("https://"):
        raise HTTPException(400, "Only https links")
    await asyncio.to_thread(os.startfile, url)
    return {"ok": True}


@app.get("/api/history")
async def history():
    return db.history(50)


@app.post("/api/chat")
async def chat(request: Request):
    b = await request.json()
    text = str(b.get("text", "")).strip()[:8000]
    if not text:
        raise HTTPException(400, "Empty message")
    answer, private = await agent.run(text, "screen", bool(b.get("private")))
    return {"text": answer, "private": private}


@app.post("/api/approve")
async def approve(request: Request):
    b = await request.json()
    return {"ok": hub.answer(str(b.get("id")), b.get("yes") is True)}


@app.post("/api/voice")
async def hear(request: Request, awake: bool = False, private: bool = True):
    audio = await request.body()
    if len(audio) > 3_000_000:
        raise HTTPException(413, "Too long")
    try:
        return await voice.listen(audio, awake, private)
    except RuntimeError as e:
        raise HTTPException(409, str(e))


async def _rest(first, parts):
    yield first
    async for p in parts:
        yield p


@app.post("/api/speak")
async def say(request: Request):
    b = await request.json()
    if b.get("private") is not False:
        raise HTTPException(409, "Private replies are not sent to the online voice")
    try:
        parts = voice.stream(str(b.get("text", "")))
        first = await anext(parts)          # so a failure is still reported as one
    except Exception as e:
        raise HTTPException(502, f"Voice service unavailable ({type(e).__name__})")
    return StreamingResponse(_rest(first, parts), media_type="audio/mpeg")


@app.get("/api/system")
async def system():
    return await stats.system()


@app.get("/api/activity")
async def activity():
    return stats.activity()


@app.get("/api/news")
async def news():
    return await stats.news()


@app.get("/api/weather")
async def weather():
    return await stats.weather()


@app.post("/api/greet")
async def greet():
    return {"text": await greeting.once()}


@app.get("/api/voices")
async def voices():
    return {"voices": voice.VOICES, "rates": voice.RATES}


@app.post("/api/sample")
async def sample(request: Request):
    b = await request.json()
    lang = next((k for k, v in voice.VOICES.items() if b.get("voice") in v), None)
    if not lang or b.get("rate") not in voice.RATES:
        raise HTTPException(400, "Unknown voice")
    name = settings.get("name")
    text = f"Hi {name}! I'm Lukas. It's a clear day, and I'm ready when you are." if lang == "en" else f"مرحبا {name}! أنا لوكاس، الجو صافي اليوم وأنا جاهز."
    try:
        return Response(await voice.speak(text, b["voice"], b["rate"]), media_type="audio/mpeg")
    except Exception as e:
        raise HTTPException(502, f"Voice service unavailable ({type(e).__name__})")


@app.get("/api/settings")
async def read_settings():
    return {"settings": settings.all(), "secrets": {n: bool(secrets.get(n)) for n in SECRET_NAMES}, "speech": voice.ready(),
            "accounts": accounts.connected(), "chrome": chrome.on, "brains": brain.available(), "telegram_error": telegram.error}


@app.post("/api/settings")
async def write_settings(request: Request):
    b = await request.json()
    changes = {k: v for k, v in b.get("settings", {}).items() if k in DEFAULTS and k not in ("telegram_owner", "chrome_linked") and type(v) is type(DEFAULTS[k])}
    if not str(changes.get("ollama_url", "http://127.0.0.1")).startswith(("http://127.0.0.1", "http://localhost")):
        raise HTTPException(400, "The local model must run on this PC")
    settings.update(changes)
    for k, v in b.get("secrets", {}).items():
        if k in SECRET_NAMES and isinstance(v, str):
            if k == "google_client" and v:
                try:
                    assert "installed" in json.loads(v)
                except (ValueError, AssertionError, TypeError):
                    raise HTTPException(400, "Google needs the JSON of a Desktop app client")
            if k == "telegram_token":
                settings.update({"telegram_owner": 0})
            secrets.set(k, v.strip())
    return await read_settings()


@app.post("/api/do/{action}")
async def do(action: str):
    try:
        if action == "pair":
            if not secrets.get("telegram_token"):
                raise ValueError("Paste your bot token first (step 3)")
            bot = (await telegram.api("getMe"))["username"]
            settings.update({"telegram_owner": 0})
            return {"text": f"Now open Telegram, find @{bot}, and send it this exact message:", "copy": f"/pair {telegram.new_code()}"}
        if action == "warm":
            await voice.warm()
            return {"text": ""}
        if action == "chrome":
            folder = chrome.prepare(PORT)
            os.startfile(folder)
            return {"text": "The folder is open. In Chrome's Load unpacked window, paste this path:", "copy": folder}
        if action == "speech":
            await voice.install()
            return {"text": "Speech is ready."}
        if action == "google":
            await asyncio.to_thread(accounts.google_connect)
            return {"text": "Google connected."}
        if action == "microsoft":
            await asyncio.to_thread(accounts.microsoft_connect)
            return {"text": "Microsoft connected."}
        if action == "disconnect":
            for k in ("google_token", "microsoft_cache"):
                secrets.set(k, "")
            return {"text": "Removed from this PC. You can also revoke access in your Google and Microsoft account pages."}
        if action == "clear":
            db.run("delete from messages")
            return {"text": "Chat cleared."}
    except Exception as e:
        raise HTTPException(400, str(e)[:300])
    raise HTTPException(404)


app.mount("/static", StaticFiles(directory=STATIC), name="static")
