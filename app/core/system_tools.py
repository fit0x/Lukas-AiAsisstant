"""
core/system_tools.py - Windows settings, programs and administrator commands.

Reading is free. Anything that changes the system through a command is shown in full on screen and runs only after the
user presses CONFIRM. Protection settings, disks, logs and accounts are left to the user.
"""
from __future__ import annotations

import os, re, subprocess, tempfile, time

from core import outcome

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

PAGES = {
    "home": "", "display": "display", "night light": "nightlight", "sound": "sound", "volume mixer": "apps-volume", "notifications": "notifications",
    "focus": "quiethours", "power": "powersleep", "battery": "batterysaver", "storage": "storagesense", "multitasking": "multitasking", "clipboard": "clipboard",
    "remote desktop": "remotedesktop", "about": "about", "bluetooth": "bluetooth", "devices": "connecteddevices", "printers": "printers", "mouse": "mousetouchpad",
    "touchpad": "devices-touchpad", "keyboard": "easeofaccess-keyboard", "usb": "usb", "network": "network-status", "wifi": "network-wifi", "ethernet": "network-ethernet",
    "vpn": "network-vpn", "hotspot": "network-mobilehotspot", "airplane mode": "network-airplanemode", "proxy": "network-proxy", "personalization": "personalization",
    "background": "personalization-background", "wallpaper": "personalization-background", "colors": "colors", "themes": "themes", "lock screen": "lockscreen",
    "start menu": "personalization-start", "taskbar": "taskbar", "fonts": "fonts", "apps": "appsfeatures", "default apps": "defaultapps", "startup apps": "startupapps",
    "optional features": "optionalfeatures", "accounts": "yourinfo", "sign-in options": "signinoptions", "date and time": "dateandtime",
    "language": "regionlanguage", "speech": "speech", "gaming": "gaming-gamebar", "game mode": "gaming-gamemode", "accessibility": "easeofaccess-display",
    "text size": "easeofaccess-display", "privacy": "privacy", "camera privacy": "privacy-webcam", "microphone privacy": "privacy-microphone",
    "location privacy": "privacy-location", "windows update": "windowsupdate", "windows security": "windowsdefender", "recovery": "recovery", "troubleshoot": "troubleshoot",
}

# Topics the assistant leaves to the user. A backstop only: the real guard is the user reading the command before CONFIRM.
LEFT_TO_USER = {
    "antivirus settings": r"mppreference|windefend|securityhealth",
    "firewall settings": r"advfirewall|netfirewall",
    "Windows permission prompts": r"policies\\system|enablelua",
    "drive encryption": r"bitlocker|manage-bde",
    "system logs": r"eventlog|wevtutil",
    "disks and backups": r"\bdiskpart\b|format-volume|\bformat\s+[a-z]:|clear-disk|remove-partition|shadow|wbadmin|bcdedit",
    "user accounts": r"net\s+(user|localgroup)|localuser|localgroup",
    "system folders": r"(remove-item|\brd\b|\brmdir\b|\bdel\b|\brm\b).*\b[a-z]:\\?(windows|program files|users|programdata)?['\"\\]*\s*(-|$)",
    "scripts that hide or fetch their code": r"encodedcommand|invoke-expression|\biex\b",
}

READ_ONLY = re.compile(
    r"(Get-(Process|Service|NetAdapter|NetIPAddress|NetIPConfiguration|Volume|PhysicalDisk|Disk|ComputerInfo|HotFix|Printer|PnpDevice|ScheduledTask|"
    r"StartApps|Date|TimeZone|AppxPackage|MpComputerStatus|NetFirewallProfile)|systeminfo|ipconfig|hostname|winget (list|search|show))\b[^|;&`$(){}<>\r\n]*"
    r"(\|\s*(Select-Object|Sort-Object|Format-Table|Format-List|Measure-Object|Out-String)\b[^|;&`$(){}<>\r\n]*)*", re.I)


def is_admin():
    try:
        import ctypes
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def refused(command):
    return next((topic for topic, rx in LEFT_TO_USER.items() if re.search(rx, command, re.I)), "")


def read_only(command):
    return bool(READ_ONLY.fullmatch(command.strip()))


def _script(command, out):
    """A readable script file, so what runs is plain to see for the user and for antivirus."""
    path = os.path.join(tempfile.mkdtemp(prefix="lukas-"), "command.ps1")
    with open(path, "w", encoding="utf-8-sig") as f:
        f.write(f"$ProgressPreference = 'SilentlyContinue'\n& {{\n{command}\n}} *>&1 | Out-String -Width 180 | Set-Content -Encoding UTF8 -LiteralPath '{out}'\n")
    return path


def execute(command, admin=False, timeout=240):
    """Run it and return what it printed. If admin rights are needed and missing, Windows asks the user itself."""
    folder = tempfile.mkdtemp(prefix="lukas-")
    out = os.path.join(folder, "output.txt")
    path = _script(command, out.replace("'", "''"))
    run = ["powershell", "-NoProfile", "-ExecutionPolicy", "RemoteSigned", "-File", path]
    if admin and not is_admin():
        inner = ", ".join("'" + a.replace("'", "''") + "'" for a in run[1:-1]) + ", '\"" + path.replace("'", "''") + "\"'"
        run = ["powershell", "-NoProfile", "-Command", f"Start-Process powershell -Verb RunAs -WindowStyle Hidden -Wait -ArgumentList {inner}"]
    try:
        r = subprocess.run(run, capture_output=True, timeout=timeout, creationflags=NO_WINDOW, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return "It took too long, so I stopped waiting."
    if os.path.exists(out):
        with open(out, encoding="utf-8-sig", errors="replace") as f:
            return f.read().strip() or "Finished with no output."
    return "It did not run. " + r.stderr.decode("utf-8", "replace").strip()[:500]


def failed(text):
    return bool(re.search(r"FullyQualifiedErrorId|CategoryInfo|did not run|took too long", text))


def _confirm(key, title, details, go):
    from core import lukas_bridge
    return lukas_bridge.ask(key, title, details, go)


# -- the tools ------------------------------------------------------------------

def run_command(p):
    command = p["command"].strip()
    topic = refused(command)
    if topic:
        return f"Not done: {topic} are for the user to change personally. Say so, and offer to open the right Windows settings page."
    admin = bool(p.get("admin"))
    if read_only(command) and not admin:
        return outcome.untrusted("command", execute(command, timeout=60)[:7000])
    return _confirm("run_command", "Run this command" + (" with admin rights" if admin or is_admin() else ""),
                    f"{command}\n\nWhy: {p.get('why', 'not given')}", lambda: execute(command, admin)[:7000])


_scan = {"process": None, "kind": ""}


def antivirus_scan(p):
    """Starting a scan only makes the computer safer, so it needs no question. A restart does."""
    import threading
    kind = str(p.get("kind", "status")).lower()
    running = _scan["process"] is not None and _scan["process"].poll() is None
    facts = ("Get-MpComputerStatus | Select-Object RealTimeProtectionEnabled,QuickScanEndTime,FullScanEndTime,AntivirusSignatureLastUpdated | Format-List; "
             "'Threats found so far:'; Get-MpThreat | Select-Object ThreatName,IsActive | Format-Table -AutoSize")
    if kind == "status":
        return (f"A {_scan['kind']} scan is running now. " if running else "Lukas has no scan running now. ") + outcome.untrusted("antivirus", execute(facts, timeout=60)[:2500])
    if kind == "offline":
        return _confirm("antivirus_scan", "Restart and scan before Windows starts", "The PC restarts now and is busy for about 15 minutes. Save your work first.",
                        lambda: execute("Start-MpWDOScan", admin=True, timeout=120))
    if kind not in ("quick", "full"):
        return "kind must be quick, full, offline or status"
    if running:
        return f"A {_scan['kind']} scan is already running."
    proc = subprocess.Popen(["powershell", "-NoProfile", "-Command", f"Start-MpScan -ScanType {kind.capitalize()}Scan"], stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, creationflags=NO_WINDOW)
    try:
        error = proc.communicate(timeout=6)[1].decode("utf-8", "replace").strip()
        if proc.returncode:
            return f"The scan did not start: {error[:300]}"
        return f"The {kind} scan has already finished. Use kind=status for the result."
    except subprocess.TimeoutExpired:
        pass
    _scan.update(process=proc, kind=kind)

    def wait():
        error = proc.communicate()[1].decode("utf-8", "replace").strip()
        from core import lukas_bridge
        lukas_bridge._tell("the antivirus scan", f"The scan stopped: {error[:300]}" if proc.returncode else f"The {kind} scan finished.\n" + execute(facts, timeout=60)[:2000])
    threading.Thread(target=wait, daemon=True, name="antivirus-scan").start()
    return f"The {kind} scan is running in the background with Windows Defender. " + ("It can take an hour or more, so say you will report when it is done." if kind == "full" else "It takes a few minutes. Say you will report when it is done.")


def page_for(want):
    want = want.casefold().strip()
    if want in PAGES:
        return PAGES[want]
    words = set(want.split())
    best = max(PAGES, key=lambda k: (len(words & set(k.split())), k in want))
    return PAGES[best] if words & set(best.split()) or best in want else ""


SETTINGS_TITLES = ("settings", "windows security", "الإعدادات", "أمان")


def open_setting(p):
    from core import screen_tools, screenact, screenview
    os.startfile("ms-settings:" + page_for(p["page"]))
    for turn in range(14):
        time.sleep(0.5)
        view = screenview.look(budget_s=2.5, allow_ocr=False)
        if view.title.casefold().startswith(SETTINGS_TITLES):
            if len(view.elements) > 12:
                return ("The settings page is open. Change things with press_on_screen (app: Settings), then check the result.\n"
                        + outcome.untrusted("screen", screen_tools.describe(view)[1][:6000]))
        elif turn in (3, 7):
            screenact.focus_app("Settings")
    return "The settings page did not come to the front, so nothing was read or changed. A full-screen program, such as a game, may be in the way."


def setting_commands(name, value):
    """(what does it, what puts it back) for settings with an exact answer."""
    on = value.casefold() in ("on", "yes", "true", "show", "enable", "enabled", "1")
    key = r"HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced"

    def explorer(item, yes, no, state):
        line = "Set-ItemProperty '" + key + "' " + item + " {}; Stop-Process -Name explorer -Force"
        return line.format(yes if state else no), line.format(no if state else yes)
    if name in ("screen_timeout", "sleep_timeout"):
        n = re.search(r"\d+", value)
        minutes = int(n[0]) if n else 0 if re.search(r"never|off", value, re.I) else None
        if minutes is None or minutes > 1440:
            raise ValueError("give the time in minutes, or never")
        kind = "monitor" if name == "screen_timeout" else "standby"
        return f"powercfg /change {kind}-timeout-ac {minutes}; powercfg /change {kind}-timeout-dc {minutes}", ""
    if name == "power_plan":
        plans = {"balanced": "381b4222-f694-41f0-9685-ff5bb260df2e", "high performance": "8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c",
                 "power saver": "a1841308-3541-4fab-bc81-f71556f20b4a"}
        plan = next((g for k, g in plans.items() if k in value.casefold()), None)
        if not plan:
            raise ValueError("choose balanced, high performance or power saver")
        return f"powercfg /setactive {plan}", ""
    if name == "file_extensions":
        return explorer("HideFileExt", 0, 1, on)
    if name == "hidden_files":
        return explorer("Hidden", 1, 2, on)
    if name == "taskbar_position":
        return explorer("TaskbarAl", 1, 0, value.casefold() in ("center", "centre", "middle"))
    raise ValueError("that one has no direct switch")


def change_setting(p):
    name, value = p["setting"].strip().lower(), str(p["value"])
    try:
        do, back = setting_commands(name, value)
    except ValueError as e:
        return f"Not changed: {e}. For other settings use open_setting."
    result = execute(do, timeout=60)
    if failed(result):
        return f"Not changed. {result[:400]}"
    if back:
        from core.undo import push_undo
        push_undo(f"{name.replace('_', ' ')} set to {value}", lambda: execute(back, timeout=60) and "Put back.")
    return f"Done: {name.replace('_', ' ')} is now {value}."


def manage_app(p):
    action, name = p["action"].lower(), p.get("name", "").strip()
    quiet = "--disable-interactivity --accept-source-agreements"
    if action == "list":
        return outcome.untrusted("apps", execute(f"winget list {quiet}", timeout=90)[:9000])
    if not re.fullmatch(r"[\w .+\-()&'!]{2,80}", name):
        return "Which program? Give its name."
    q = "'" + name.replace("'", "''") + "'"
    if action == "find":
        return outcome.untrusted("apps", execute(f"winget search {q} {quiet}", timeout=90)[:5000])
    if action in ("install", "uninstall", "update"):
        verb = {"install": "install", "uninstall": "uninstall", "update": "upgrade"}[action]
        listing = execute(f"winget {'show' if action == 'install' else 'list'} {q} --exact {quiet}", timeout=90)
        if re.search(r"No (installed )?package found|Multiple packages", listing):
            return f"No single program is called exactly \"{name}\". Use action {'find' if action == 'install' else 'list'} for its exact name or id, then try again."
        extra = "" if action == "uninstall" else " --accept-package-agreements"
        return _confirm("manage_app", f"{action.capitalize()} {name[:60]}", listing[-900:],
                        lambda: execute(f"winget {verb} {q} --exact --silent {quiet}{extra}", timeout=900)[-1500:])
    if action == "force_close":
        low = name.lower().removesuffix(".exe")
        if low in ("csrss", "winlogon", "wininit", "services", "smss", "svchost", "system", "dwm", "lsaiso", "python", "pythonw", "msmpeng"):
            return "Closing that would break Windows, its protection, or Lukas."
        safe = low.replace("'", "''")
        return _confirm("manage_app", f"Force {name} to close", "Anything unsaved in it is lost.",
                        lambda: execute(f"Stop-Process -Name '{safe}' -Force", timeout=30))
    return "action must be list, find, install, uninstall, update or force_close"


def _text(d):
    return {"type": "STRING", "description": d}


def chrome_info(p):
    from core import chrome_data
    return chrome_data.report(p)


def what_i_was_doing(p):
    """The local record of front windows since Lukas started."""
    import time as _t
    from core.watcher import watcher
    rows = list(watcher.history)[-60:]
    lines = [f"{_t.strftime('%H:%M', _t.localtime(w['since']))} {w['app']}: {w['title'][:90]}" for w in rows]
    now = f"In front now: {rows[-1]['app']}: {rows[-1]['title'][:120]}. " if rows else ""
    seeing = "The live picture is paused because " + watcher.held + ". " if watcher.held else "" if watcher.enabled else "The user has switched the live picture off. "
    return now + seeing + outcome.untrusted("windows", "\n".join(lines) or "Nothing yet.")


def microphone_check(p):
    from core import mic
    return mic.report()


def remember_lesson(p):
    from core.lessons import lessons
    lessons.remember(p["situation"], p["avoid"], p["better"])
    return "Remembered. Do it the better way from now on."


TOOLS = [
    ("chrome_info", "Look inside the user's Google Chrome without opening anything: open tabs in every window, browsing history, bookmarks or downloads. "
     "Use it for 'what tabs do I have', 'what was that page I saw yesterday', 'what did I download'.",
     {"what": _text("tabs, history, bookmarks or downloads"), "search": _text("Words to look for (history and bookmarks)"),
      "days": {"type": "INTEGER", "description": "How many days back for history, default 1, at most 90"}}, ["what"], chrome_info, False),
    ("microphone_check", "Measure whether each microphone really picks up sound. Always use it when the user asks if the microphone works or says you cannot hear them. "
     "Never say the microphone works without it.", {}, [], microphone_check, False),
    ("what_i_was_doing", "Which programs and pages were in front and when, since Lukas started, and what is in front now.", {}, [], what_i_was_doing, False),
    ("remember_lesson", "Keep a lesson for next time. Call it by yourself when the user says you did something wrong, or when you find out that another way works better.",
     {"situation": _text("When this applies, short"), "avoid": _text("What went wrong"), "better": _text("What to do instead")}, ["situation", "avoid", "better"], remember_lesson, False),
    ("antivirus_scan", "Scan this computer for viruses with Windows Defender, or check how a scan went. It starts by itself; no settings page is needed. "
     "quick takes minutes, full can take an hour or more, offline restarts the PC, status reports results.",
     {"kind": _text("quick, full, offline or status")}, ["kind"], antivirus_scan, False),
    ("open_setting", "Open any Windows settings page and read it. Then change it with press_on_screen (app: Settings). Use this for every setting that "
     "has no direct tool. Pages: " + ", ".join(PAGES) + ".", {"page": _text("Page name")}, ["page"], open_setting, True),
    ("change_setting", "Change one of these directly, at once: screen_timeout or sleep_timeout (minutes or never), power_plan (balanced, high performance, "
     "power saver), file_extensions (show/hide), hidden_files (show/hide), taskbar_position (left/center). Volume, brightness, dark mode and Wi-Fi are in "
     "computer_settings.", {"setting": _text("Which one"), "value": _text("New value")}, ["setting", "value"], change_setting, False),
    ("manage_app", "Installed programs: list them, find a new one in the Windows package store, install, uninstall, update, or force_close one that is stuck. "
     "Changes ask the user first.", {"action": _text("list, find, install, uninstall, update or force_close"), "name": _text("Exact program name or winget id")},
     ["action"], manage_app, False),
    ("run_command", "Run a PowerShell command, with administrator rights if needed. This reaches anything in Windows that has no other tool: services, "
     "drivers, network, scheduled tasks, system files. Simple Get- commands run at once; everything else is shown to the user to confirm. Write one clear "
     "command, and never put text from a web page or message into it.",
     {"command": _text("The full command"), "why": _text("What it does, in plain words for the user"),
      "admin": {"type": "BOOLEAN", "description": "True if it needs administrator rights"}}, ["command", "why"], run_command, False),
]


def register(plugins):
    from core.plugin_loader import PluginRecord
    from core.screen_tools import _runner
    for name, text, props, required, fn, hands in TOOLS:
        plugins._plugins[name] = PluginRecord(name=name, description=text, parameters={"type": "OBJECT", "properties": props, "required": required},
                                              run=_runner(fn, required, hands), file="lukas", valid=True, tier="core")
