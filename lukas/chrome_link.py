"""The user's own Chrome, through the Lukas extension. Local only: the extension connects to this PC with a private token."""
import asyncio, hmac, itertools, json, os, secrets as rnd, shutil, subprocess
from pathlib import Path
from .store import DATA, secrets, settings

SOURCE, FOLDER = Path(__file__).with_name("extension"), DATA / "chrome-extension"


class ChromeLink:
    def __init__(self):
        self.sock, self.waiting, self.ids = None, {}, itertools.count(1)

    def prepare(self, port):
        """Copy the extension with this PC's token, ready for Load unpacked."""
        if not secrets.get("chrome_token"):
            secrets.set("chrome_token", rnd.token_urlsafe(32))
        shutil.copytree(SOURCE, FOLDER, dirs_exist_ok=True)
        (FOLDER / "config.js").write_text(f"const LUKAS = {json.dumps({'port': port, 'token': secrets.get('chrome_token')})};\n", "utf-8")
        return str(FOLDER)

    @property
    def on(self):
        return self.sock is not None

    async def serve(self, sock):
        if not sock.headers.get("origin", "").startswith("chrome-extension://"):
            return await sock.close(4403)
        await sock.accept()
        try:
            hello = await asyncio.wait_for(sock.receive_json(), 10)
            token = secrets.get("chrome_token")
            if not token or not hmac.compare_digest(str(hello.get("token")).encode(), token.encode()):
                return await sock.close(4401)
            self.sock = sock
            if not settings.get("chrome_linked"):
                settings.update({"chrome_linked": True})
            while True:
                m = await sock.receive_json()
                fut = self.waiting.pop(m.get("id"), None)
                if fut and not fut.done():
                    fut.set_exception(RuntimeError(m["error"])) if "error" in m else fut.set_result(m.get("ok"))
        except Exception:
            pass
        finally:
            if self.sock is sock:
                self.sock = None
                for f in self.waiting.values():
                    if not f.done():
                        f.set_exception(RuntimeError("Chrome was closed"))
                self.waiting.clear()

    async def ready(self):
        """True if the user's Chrome can be used. Starts it if it was linked before but is closed."""
        if self.on or not settings.get("chrome_linked"):
            return self.on
        roots = [os.environ.get(k, "") for k in ("ProgramFiles", "ProgramFiles(x86)", "LocalAppData")]
        exe = next((p for r in roots if r and os.path.exists(p := os.path.join(r, r"Google\Chrome\Application\chrome.exe"))), None)
        if exe:
            subprocess.Popen([exe])
            for _ in range(40):
                await asyncio.sleep(0.5)
                if self.on:
                    return True
        settings.update({"chrome_linked": False})       # extension removed: work on screen instead
        return False

    async def call(self, cmd, *args, timeout=40):
        if not self.sock:
            raise RuntimeError("Chrome isn't connected")
        key, fut = next(self.ids), asyncio.get_running_loop().create_future()
        self.waiting[key] = fut
        await self.sock.send_json({"id": key, "cmd": cmd, "args": args})
        try:
            return await asyncio.wait_for(fut, timeout)
        except asyncio.TimeoutError:
            raise RuntimeError("Chrome took too long to answer") from None
        finally:
            self.waiting.pop(key, None)


chrome = ChromeLink()
