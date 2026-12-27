"""Websites: the user's own Chrome when the extension is connected, otherwise a separate Lukas window."""
import asyncio, re
from . import tool
from .web import check_public
from ..chrome_link import SOURCE, chrome
from ..store import DATA

_state, _lock = {}, asyncio.Lock()
PAY = re.compile(r"\b(pay|buy|purchase|checkout|place order|order now|subscribe|donate|transfer|withdraw|deposit|trade|bid)\b|ادفع|دفع|شراء|اشتر|تحويل|اشترك", re.I)
RISKY = re.compile(r"\b(send|submit|post|publish|reply|comment|tweet|delete|remove|discard|confirm|accept|agree|authori[sz]e|grant|install|book|reserve|"
                   r"deactivate|block|report|reset|restart|stop|kill|unsubscribe|leave)\b|ارسل|أرسل|إرسال|حذف|احذف|نشر|انشر|تأكيد|موافق|قبول", re.I)


class OwnWindow:
    """Fallback: a separate Chrome profile driven by Playwright."""
    async def page(self):
        async with _lock:
            if _state.get("page") and not _state["page"].is_closed():
                return _state["page"]
            from playwright.async_api import async_playwright
            if "pw" not in _state:
                _state["pw"] = await async_playwright().start()
            error = None
            for channel in ("chrome", "msedge"):
                try:
                    c = await _state["pw"].chromium.launch_persistent_context(str(DATA / "browser"), channel=channel, headless=False, no_viewport=True)
                    _state["page"], _state["context"] = (c.pages[0] if c.pages else await c.new_page()), c
                    c.on("page", lambda p: _state.update(page=p))
                    return _state["page"]
                except Exception as e:
                    error = e
            raise RuntimeError(f"Could not start Chrome or Edge: {str(error)[:200]}")

    async def run(self, name, *args):
        """Trying again if the page redirects while being read."""
        for attempt in range(4):
            p = await self.page()
            try:
                await p.evaluate((SOURCE / "page.js").read_text("utf-8"))
                return await p.evaluate("([n, a]) => lukasPage[n](...a)", [name, list(args)])
            except Exception as e:
                if attempt == 3 or "context was destroyed" not in str(e):
                    raise RuntimeError(str(e).split("\n")[0].removeprefix("Page.evaluate: Error: ")) from None
                await p.wait_for_load_state("domcontentloaded")
                await p.wait_for_timeout(1000)

    async def call(self, cmd, *args):
        if cmd in ("scan", "info"):
            return await self.run(cmd, *args)
        if cmd in ("tabs", "use", "close"):
            raise RuntimeError("That needs the user's own Chrome. They can connect it in Settings, Your Chrome")
        p = await self.page()
        if cmd == "open":
            await p.goto(args[0], wait_until="domcontentloaded", timeout=45000)
        elif cmd == "back":
            await p.go_back()
        else:
            await self.run(cmd, *args)
        await p.wait_for_timeout(1500)
        return await self.run("scan")


own = OwnWindow()
fallback = None        # the desktop app puts the user's default browser here, worked on screen


async def do(cmd, *args):
    return await (chrome if await chrome.ready() else fallback or own).call(cmd, *args)


async def close():
    if _state.get("context"):
        await _state["context"].close()
    if _state.get("pw"):
        await _state["pw"].stop()


async def check(ctx, number, enter=False, **_):
    """What the approval shows, from the real page. Empty means no need to ask: only steps that send, publish, delete or grant something do."""
    i = await do("info", int(number))
    what, ctx.site = f"\"{i['label'] or i['kind']}\" on {i['host']}", i["host"]
    if PAY.search(i["names"]):
        raise ValueError("This looks like a payment or purchase, so the user must do it personally")
    typing = i["kind"] in ("text", "email", "tel", "url", "number", "textarea", "textbox", "searchbox", "search", "combobox", "select", "date")
    if enter:
        return "" if i["search"] else f"Press Enter in {what}"
    if typing or i["search"] or (i["link"] and not RISKY.search(i["label"])):
        return ""
    return f"Real control: {what}" if RISKY.search(i["names"]) or not i["label"] else ""


@tool("browser", "Open a website in the browser and read it. The user is usually already signed in. Use this for any site or account that has no other tool.",
      {"url": "Full address"}, risk="leak", source="browser")
async def browser_open(ctx, url):
    if "://" not in url:
        url = "https://" + url
    await check_public(url)
    return await do("open", url)


@tool("browser", "List the open browser tabs", source="browser")
async def browser_tabs(ctx):
    return "\n".join(f"{t['id']}: {t['title']} ({t['url'][:90]}){' <- working here' if t['active'] else ''}" for t in await do("tabs")) or "No websites are open."


@tool("browser", "Switch to an open tab and read it", {"tab": ("integer", "Tab id from browser_tabs")}, source="browser")
async def browser_use_tab(ctx, tab):
    return await do("use", int(tab))


@tool("browser", "Read the current page and its numbered controls. Use it when the user says 'this page'.", source="browser")
async def browser_read(ctx):
    return await do("scan")


@tool("browser", "Click a numbered control. Returns the page afterwards.", {"number": ("integer", "Control number"), "why": "What clicking will do"},
      risk="site", source="browser", preview=check)
async def browser_click(ctx, number, why):
    return "Clicked.\n" + await do("click", int(number))


@tool("browser", "Type into a numbered field or choose a dropdown option. Replaces what is there. Returns the page afterwards.",
      {"number": ("integer", "Field number"), "text": "Text or option", "enter": ("boolean", "Press Enter afterwards, for example to search")},
      optional=("enter",), risk="site", source="browser", preview=check)
async def browser_type(ctx, number, text, enter=False):
    i = await do("info", int(number))
    if i["secret"] or re.search(r"passw|cvv|cvc|card.?num|\botp\b|iban|\bpin\b", i["names"], re.I):
        return "Passwords, codes and card details are for the user to type personally. Ask them to do that part, then continue."
    return "Typed.\n" + await do("type", int(number), text, bool(enter))


@tool("browser", "Scroll the page to see more", {"direction": "down, up or top"}, source="browser")
async def browser_scroll(ctx, direction):
    return await do("scroll", direction)


@tool("browser", "Go back to the previous page", source="browser")
async def browser_back(ctx):
    return await do("back")
