"""Private phone chat. Only the paired account, in a private chat, is ever answered."""
import asyncio, hmac, json, secrets as rnd
import httpx
from . import voice
from .agent import agent
from .hub import hub
from .store import secrets, settings


class Telegram:
    def __init__(self):
        self.code, self.tries, self.error, self.tasks = "", 0, "", set()

    def new_code(self):
        self.code, self.tries = f"{rnd.randbelow(10**8):08d}", 0
        return self.code

    async def api(self, method, timeout=30, **body):
        try:
            async with httpx.AsyncClient(timeout=timeout) as c:
                r = await c.post(f"https://api.telegram.org/bot{secrets.get('telegram_token')}/{method}", json=body)
            data = r.json()
        except (httpx.HTTPError, ValueError) as e:
            raise RuntimeError(f"Telegram connection problem ({type(e).__name__})") from None   # never expose the token
        if not data.get("ok"):
            raise RuntimeError(f"Telegram: {data.get('description')}")
        return data["result"]

    async def send(self, text, **extra):
        owner = settings.get("telegram_owner")
        if owner and secrets.get("telegram_token"):
            for i in range(0, len(text), 4000):
                await self.api("sendMessage", chat_id=owner, text=text[i:i + 4000], **(extra if i + 4000 >= len(text) else {}))

    async def on_event(self, e):
        if e["type"] == "approval" and e["channel"] == "telegram":
            text = f"Approve this?\n\n{e['tool']}\n{json.dumps(e['args'], ensure_ascii=False, indent=1)}\n\n{e['reason']}"
            if len(text) > 3900:
                await self.send("Something needs approval, but it is too long to show here in full. Please check it on the PC.")
                return
            await self.send(text, reply_markup={"inline_keyboard": [[{"text": "Approve", "callback_data": "y" + e["id"]},
                                                                     {"text": "Decline", "callback_data": "n" + e["id"]}]]})
        elif e["type"] == "reminder":
            await self.send("⏰ " + e["text"])

    async def handle(self, u):
        owner = settings.get("telegram_owner")
        if q := u.get("callback_query"):
            if owner and q["from"]["id"] == owner:
                ok = hub.answer(q["data"][1:], q["data"][0] == "y")
                await self.api("answerCallbackQuery", callback_query_id=q["id"], text="Got it" if ok else "Already handled or expired")
            return
        m = u.get("message") or {}
        if m.get("chat", {}).get("type") != "private":
            return
        who, text = m["from"]["id"], m.get("text", "")
        if not owner:
            if self.code and text.startswith("/pair "):
                self.tries += 1
                if hmac.compare_digest(text[6:].strip().encode(), self.code.encode()):
                    self.code = ""
                    settings.update({"telegram_owner": who})
                    await self.send("Paired. It's just you and me now. / تم الربط")
                    await hub.emit("settings")
                elif self.tries >= 5:
                    self.code = ""
            return
        if who != owner:
            return
        if m.get("voice"):
            if m["voice"].get("file_size", 0) > 5_000_000:
                return await self.send("That voice message is too long.")
            f = await self.api("getFile", file_id=m["voice"]["file_id"])
            async with httpx.AsyncClient(timeout=60) as c:
                audio = (await c.get(f"https://api.telegram.org/file/bot{secrets.get('telegram_token')}/{f['file_path']}")).content
            text = await voice.transcribe(audio)
        if text and not text.startswith("/"):
            await self.api("sendChatAction", chat_id=owner, action="typing")
            answer, _ = await agent.run(text, "telegram")
            await self.send(answer)

    async def guarded(self, u):
        try:
            await self.handle(u)
        except Exception as e:
            try:
                await self.send(f"That didn't work: {e}")
            except Exception:
                self.error = "Could not reply on Telegram"

    async def loop(self):
        hub.listeners.append(self.on_event)
        offset, token = 0, ""
        while True:
            now = secrets.get("telegram_token")
            if not now:
                await asyncio.sleep(3)
                continue
            if now != token:
                offset, token = 0, now
            try:
                for u in await self._updates(offset):
                    offset = u["update_id"] + 1
                    t = asyncio.create_task(self.guarded(u))
                    self.tasks.add(t)
                    t.add_done_callback(self.tasks.discard)
                self.error = ""
            except RuntimeError as e:
                self.error = str(e)
                await asyncio.sleep(10)

    async def _updates(self, offset):
        async with httpx.AsyncClient(timeout=40) as c:
            try:
                r = (await c.post(f"https://api.telegram.org/bot{secrets.get('telegram_token')}/getUpdates",
                                  json={"offset": offset, "timeout": 25, "allowed_updates": ["message", "callback_query"]})).json()
            except (httpx.HTTPError, ValueError) as e:
                raise RuntimeError(f"Telegram connection problem ({type(e).__name__})") from None
        if not r.get("ok"):
            raise RuntimeError(f"Telegram: {r.get('description')}")
        return r["result"]


telegram = Telegram()
