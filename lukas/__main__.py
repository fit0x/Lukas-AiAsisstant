"""Starts Lukas in the background with a tray icon. Starting it again just opens the window."""
import os, secrets as rnd, shutil, socket, subprocess, sys, threading, time, webbrowser
from .store import DATA, settings

if sys.stdout is None or "--log" in sys.argv:       # no black window: keep messages in a file instead
    sys.stdout = sys.stderr = open(DATA / "lukas.log", "w", encoding="utf-8", buffering=1)
import httpx
import uvicorn
from .hub import hub
from .server import PORT, app, control, launch

CONTROL = DATA / "control"
STARTUP = os.path.join(os.environ.get("APPDATA", ""), r"Microsoft\Windows\Start Menu\Programs\Startup", "Lukas.lnk")


def open_window():
    for _ in range(100):
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", PORT)) == 0:
                break
        time.sleep(0.1)
    launch["code"] = rnd.token_urlsafe(32)
    url = f"http://127.0.0.1:{PORT}/start?code={launch['code']}"
    roots = [os.environ.get(k, "") for k in ("ProgramFiles", "ProgramFiles(x86)", "LocalAppData")]
    apps = [os.path.join(r, p) for p in (r"Google\Chrome\Application\chrome.exe", r"Microsoft\Edge\Application\msedge.exe") for r in roots if r]
    exe = next((a for a in apps if os.path.exists(a)), None) or shutil.which("msedge")
    if exe:
        subprocess.Popen([exe, f"--app={url}", f"--user-data-dir={DATA / 'window'}", "--autoplay-policy=no-user-gesture-required",
                          "--no-first-run", "--no-default-browser-check", "--start-maximized"])
    else:
        webbrowser.open(url)


def starts_with_windows():
    return os.path.exists(STARTUP)


def set_startup(on):
    if not on:
        if os.path.exists(STARTUP):
            os.remove(STARTUP)
        return
    exe = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    script = ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:L_LNK);$s.TargetPath=$env:L_EXE;"
              "$s.Arguments='-m lukas --background';$s.WorkingDirectory=$env:L_DIR;$s.Save()")
    subprocess.run(["powershell", "-NoProfile", "-Command", script], check=True, creationflags=subprocess.CREATE_NO_WINDOW,
                   env={**os.environ, "L_LNK": STARTUP, "L_EXE": exe, "L_DIR": str(DATA.parent)})


def picture():
    from PIL import Image, ImageDraw
    im = Image.new("RGBA", (64, 64))
    d = ImageDraw.Draw(im)
    d.ellipse((3, 3, 61, 61), fill="#1c1030", outline="#b98aff", width=5)
    d.line((24, 17, 24, 46, 43, 46), fill="#f1eaf9", width=7)
    return im


def tray(server):
    import pystray
    item = pystray.MenuItem

    def leave(icon, _):
        server.should_exit = True
        icon.stop()
    icon = pystray.Icon("Lukas", picture(), "Lukas", pystray.Menu(
        item("Open Lukas", lambda *_: open_window(), default=True),
        item("Listen when the window is closed", lambda *_: settings.update({"listen": not settings.get("listen")}), checked=lambda _: settings.get("listen")),
        item("Start with Windows", lambda *_: set_startup(not starts_with_windows()), checked=lambda _: starts_with_windows()),
        item("Quit Lukas", leave)))
    hub.notify = lambda text: icon.notify(text[:250], "Lukas")
    icon.run_detached()
    return icon


def main():
    with socket.socket() as s:
        running = s.connect_ex(("127.0.0.1", PORT)) == 0
    if running:
        try:
            httpx.post(f"http://127.0.0.1:{PORT}/control", headers={"x-lukas": CONTROL.read_text()}, timeout=10).raise_for_status()
        except (httpx.HTTPError, OSError):
            sys.exit("Something else is using Lukas's port, or an older Lukas is still open. Close it and try again.")
        return
    CONTROL.write_text(control)
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=PORT, log_level="warning", access_log=False, timeout_graceful_shutdown=3))
    hub.open_window = lambda: threading.Thread(target=open_window, daemon=True).start()
    icon = None
    if "--no-window" in sys.argv:
        print(f"http://127.0.0.1:{PORT}/start?code={launch['code']}", flush=True)
        hub.open_window = None
    else:
        icon = tray(server)
        if "--background" not in sys.argv:
            hub.open_window()
    server.run()
    if icon:
        icon.stop()


if __name__ == "__main__":
    main()
