"""Events to every connected screen, and the approval gate."""
import asyncio, uuid


class Hub:
    def __init__(self):
        self.listeners = []      # async callables taking an event dict
        self.screens = 0         # open Lukas windows
        self.open_window = None  # set by the launcher
        self.notify = None       # tray message, set by the launcher
        self.pending = {}        # id -> (future, event)

    async def emit(self, kind, **data):
        event = {"type": kind, **data}
        for fn in list(self.listeners):
            try:
                await fn(event)
            except Exception:
                pass             # a closed screen must not stop the others

    async def approve(self, tool, args, reason="", channel="screen", timeout=300) -> bool:
        """Ask the owner. No answer counts as no."""
        key = uuid.uuid4().hex
        fut = asyncio.get_running_loop().create_future()
        event = dict(id=key, tool=tool, args=args, reason=reason, channel=channel)
        self.pending[key] = (fut, event)
        await self.emit("approval", **event)
        if channel != "telegram" and not self.screens and self.open_window:
            self.open_window()          # working in the background: bring the question up
        try:
            return await asyncio.wait_for(fut, timeout)
        except asyncio.TimeoutError:
            return False
        finally:
            self.pending.pop(key, None)
            await self.emit("approval_done", id=key)

    def answer(self, key, yes) -> bool:
        item = self.pending.get(key)
        if not item or item[0].done():
            return False
        item[0].set_result(yes is True)
        return True


hub = Hub()
