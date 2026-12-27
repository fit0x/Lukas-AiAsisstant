"""
core/lukas_bridge.py - Lukas's own skills inside this window.

The skills live in the `lukas` package next to the `app` folder: Gmail and calendar, the user's own Chrome, and
Telegram. They are async and run on one background event loop. Anything risky goes through
core/confirm.py, so only a press on the screen can approve it, never the model.
"""
from __future__ import annotations

import asyncio, json, os, sys, threading, time, webbrowser
import secrets as _rnd
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from core import confirm, outcome
from core.plugin_loader import PluginRecord

GROUPS = {"mail", "browser"}                        # everything else this app already does itself
EXTRA = {"read_page"}
REPLACED = {"browser_control"}                        # it opens a separate browser; Lukas uses the user's own Chrome
SITE_MINUTES = 10

_loop = asyncio.new_event_loop()
_live = None            # the JarvisLive session
_ui = None
_ctx = None
_server = None


class _Ctx:
    """One running context for the voice session. Site permissions run out after a while."""
    private = sensitive = False
    channel = "screen"

    def __init__(self):
        self.allowed, self.site, self.seen = {}, "", ""
        self.card, self.count, self.mail, self.gemini_only, self.level = "", 0, None, 0, 0

    @property
    def sites(self):
        now = time.monotonic()
        return {s for s, t in self.allowed.items() if now - t < SITE_MINUTES * 60}


def submit(coro):
    return asyncio.run_coroutine_threadsafe(coro, _loop)


def _schema(p):
    """JSON schema types in the capital form this app uses."""
    return {"type": "OBJECT", "required": p["required"],
            "properties": {k: {**v, "type": v["type"].upper()} for k, v in p["properties"].items()}}


def _tell(name, result):
    """Hand the outcome of a confirmed step back to the conversation, so the job continues."""
    if _live is not None:
        _live.plugin_say(f"[TOOL_DONE] The user confirmed {name} and it ran. Result:\n{result[:6000]}\n"
                         "If the user's request needs more steps, go on with them now. Otherwise say in one short sentence how it went.")


async def _do(tool, name, args):
    from lukas.store import db
    try:
        result, ok = str(await tool.fn(_ctx, **args))[:9000], True
    except Exception as e:
        result, ok = f"Failed: {e}", False
    if _ctx.site:
        _ctx.allowed[_ctx.site] = time.monotonic()
    _ctx.seen = (_ctx.seen + "\n" + result)[-60000:]
    if tool.source:
        _ctx.sensitive = True
    db.audit(name, {"private": True} if tool.source else args, "ok" if ok else result)
    return outcome.untrusted(tool.group, result) if tool.source or name == "read_page" else result


async def _use(tool, name, args):
    """Returns ("run", None) when nothing needs asking, or ("ask", what to show)."""
    from lukas.agent import carries_data
    said = "\n".join(str(x) for x in (getattr(_live, "_session_log", None) or [])[-20:])
    _ctx.seen, _ctx.site, reason = (_ctx.seen + "\n" + said)[-60000:], "", ""
    if tool.risk == "leak" and _ctx.sensitive and carries_data(_ctx, args.get("url", "")):
        reason = "Personal information was read earlier, so check that it isn't being sent out in this address."
    if tool.preview:
        reason = await tool.preview(_ctx, **args)
    return ("ask", reason) if tool.risk == "ask" or reason else ("run", None)


def _runner(tool, name):
    schema = tool.schema["parameters"]

    def run(parameters=None, player=None, session_memory=None):
        args = {k: v for k, v in (parameters or {}).items() if k in schema["properties"]}
        missing = [k for k in schema["required"] if k not in args]
        if missing:
            return f"Missing: {', '.join(missing)}"
        try:
            what, reason = submit(_use(tool, name, args)).result(60)
            if what == "run":
                return submit(_do(tool, name, args)).result(150)
        except Exception as e:
            return f"{name} did not run: {e}"
        site = _ctx.site

        def go():
            _ctx.site = site
            return submit(_do(tool, name, args)).result(150)
        details = "\n".join(f"{k}: {v}" for k, v in args.items()) + (f"\n\n{reason}" if reason else "")
        return ask(name, name.replace("_", " ").capitalize(), details, go)
    return run


def ask(key, title, details, go):
    """Show the whole thing before the user confirms: long text goes to the panel as well."""
    if confirm.pending_title():
        return "Another confirmation is already waiting on screen. Ask the user to answer that one first."
    if len(details) > 260 and _ui is not None:
        _ui.show_content("CHECK BEFORE YOU CONFIRM", details)
        details = details[:200] + "...  (full text in the panel)"
    if _ui is not None:
        _ui.bring_up()
    return confirm.request(key, title, details, go, report=lambda r: _tell(key, r))


WAITING = "A confirmation is waiting on screen. Ask the user to press CONFIRM or CANCEL first. Nothing was done."


def gate(name, args, go):
    """Actions of this app that reach other people or run new code, and used to go straight through."""
    if name in ("computer_control", "computer_settings", "window_control") and confirm.pending_title():
        return WAITING                      # no keys or clicks while the question is up, so it can't answer itself
    action = str(args.get("action", "")).lower()
    if (name == "computer_control" and action == "close_app") or (name == "computer_settings" and action == "close_window"):
        from core.watcher import close_program
        done = close_program(str(args.get("app_name") or args.get("value") or ""))
        if done or name == "computer_settings":
            return done or "status=ask Nothing was closed. Ask which program is meant."
        return go()                         # no window by that name: a background program
    if name == "computer_control":
        from core import screen_tools
        instead = screen_tools.old_click(args)
        if instead is not None:
            return instead
    risky = name == "send_message" or (name == "code_helper" and str(args.get("action", "auto")).lower() in ("run", "build", "auto"))
    if not risky:
        return go()
    return ask(name, "Send this message" if name == "send_message" else "Write and run code",
               "\n".join(f"{k}: {v}" for k, v in args.items() if v), go)


def attach(live, ui, actions, plugins):
    """Called once while the session object is being built."""
    global _live, _ui, _ctx
    _live, _ui, _ctx = live, ui, _Ctx()
    from lukas.tools import TOOLS
    for name in REPLACED:
        actions._actions.pop(name, None)
    n = 0
    for name, t in TOOLS.items():
        if (t.group in GROUPS or name in EXTRA) and not actions.has(name) and not plugins.has(name):
            plugins._plugins[name] = PluginRecord(name=name, description=t.schema["description"], parameters=_schema(t.schema["parameters"]),
                                                  run=_runner(t, name), file="lukas", valid=True)
            n += 1
    from core import screen_tools
    from core import system_tools
    screen_tools.register(plugins)
    system_tools.register(plugins)
    print(f"[Lukas] {n + len(screen_tools.TOOLS) + len(system_tools.TOOLS)} skills connected, admin rights: {system_tools.is_admin()}")


# -- the local service: Chrome link, Telegram and the connections page --------

def _serve():
    global _server
    import uvicorn
    from lukas import ears, server
    from lukas.hub import hub
    from lukas.store import DATA, settings
    settings.update({"listen": False})                # this window does the listening
    (DATA / "control").write_text(server.control)

    async def remind(text):
        if _live is not None:
            _live.plugin_say(f"Tell the user this reminder now, in one short sentence: {text}")
    ears.say = remind
    hub.open_window = lambda: _ui.bring_up()
    hub.notify = lambda text: _ui.notify(text)
    asyncio.set_event_loop(_loop)
    _server = uvicorn.Server(uvicorn.Config(server.app, host="127.0.0.1", port=server.PORT, log_level="warning", access_log=False,
                                            timeout_graceful_shutdown=2))
    _server.install_signal_handlers = lambda: None
    try:
        _loop.run_until_complete(_server.serve())
    except BaseException as e:
        print(f"[Lukas] local service stopped: {e!r}")
    _loop.run_forever()             # skills keep working even if the service could not start


def already_running():
    """If Lukas is open, bring that one up and return True."""
    import httpx
    from lukas.server import PORT
    from lukas.store import DATA
    try:
        return httpx.post(f"http://127.0.0.1:{PORT}/control", headers={"x-lukas": (DATA / "control").read_text()}, timeout=3).status_code == 200
    except (httpx.HTTPError, OSError):
        return False


def start(ui):
    global _ui
    _ui = ui
    threading.Thread(target=_serve, daemon=True, name="lukas-skills").start()


def stop():
    if _server is not None:
        _server.should_exit = True
        time.sleep(0.5)


def open_connections():
    """The page for Gmail, Chrome and Telegram, in the user's browser."""
    from lukas.server import PORT, launch
    launch["code"] = _rnd.token_urlsafe(32)
    webbrowser.open(f"http://127.0.0.1:{PORT}/start?view=connections&code={launch['code']}")


async def greeting():
    """(what to say, headlines for the panel), prepared while the window opens."""
    from lukas import greeting as g, stats
    text = await asyncio.wrap_future(submit(g.once()))
    rows = await asyncio.wrap_future(submit(stats.news()))
    return text.split("\n\n[")[0], "\n\n".join(f"{i}. {r['title']}  [{r['source']}]\n    {r['link']}" for i, r in enumerate(rows, 1))
