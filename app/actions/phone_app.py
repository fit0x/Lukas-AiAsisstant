# phone_app.py — Lukas on the PC using the phone, through the Lukas app on it.
# Links directly on a shared network (the phone's hotspot), otherwise through an encrypted relay.
#
# The link itself is core/phone_link.py. Texts and calls are confirmed on the PC
# screen before they are sent to the phone.

from __future__ import annotations

import threading

from core import lukas_bridge, outcome, phone_link

# action -> (tool on the phone, the arguments it takes)
_ACTIONS = {
    "status": ("phone_status", ()), "notifications": ("phone_notifications", ()),
    "read_sms": ("phone_sms_read", ("limit",)), "send_sms": ("phone_sms_send", ("number", "text")),
    "contacts": ("phone_contacts", ("name",)), "call": ("phone_call", ("number",)),
    "open_app": ("phone_open_app", ("name",)), "open_url": ("phone_open_url", ("url",)),
    "screen": ("phone_screen", ()), "tap": ("phone_tap", ("x", "y", "label")),
    "type": ("phone_type", ("text",)), "scroll": ("phone_scroll", ("direction",)),
    "button": ("phone_button", ("button",)), "torch": ("phone_torch", ("on",)),
    "volume": ("phone_volume", ("percent",)), "location": ("phone_location", ()),
    "ring": ("phone_ring", ()), "files": ("phone_files", ("query",)),
}
_PRIVATE = {"notifications", "read_sms", "contacts", "screen", "location", "files"}


def _setup(player) -> str:
    """Show the download address and the pairing code."""
    link = phone_link.link(player.write_log if player else print)
    if not link.start():
        return outcome.failed("phone", "the phone link could not start")
    code = link.open_pairing()
    threading.Thread(target=_open_firewall, daemon=True).start()
    ips = phone_link.addresses()
    ip = ips[0] if ips else "this PC's address"
    text = ("GET THE APP (once)\n"
            "1. Turn on your phone's hotspot and connect this PC to it.\n"
            f"2. On the phone's browser open:   http://{ip}:{link.port}/lukas.apk\n"
            "3. Open the downloaded file and install it.\n"
            "   (Or copy phone\\Lukas.apk to the phone with a USB cable.)\n\n"
            "LINK IT (once)\n"
            f"4. Open Lukas on the phone, tap Setup (top right), Enter code, and type:   {code}\n\n"
            "After that they link by themselves, on the hotspot or over the internet.\n"
            "If Windows asks to allow Lukas through the firewall, press Yes.\n"
            "The download stays open for 10 minutes.")
    if player:
        player.show_content("LUKAS ON YOUR PHONE", text)
    return outcome.done("phone", result="setup shown on screen",
                        note="Tell the user the steps are on screen. Do not read the code aloud.")


def _open_firewall() -> None:
    try:
        from dashboard.server import fix_network_access
        fix_network_access(phone_link.PORT)
    except Exception as e:
        print(f"[Phone] firewall setup skipped: {e}")


def phone(parameters: dict, player=None) -> str:
    p = parameters or {}
    action = str(p.get("action", "status")).strip().lower()
    if action == "setup":
        return _setup(player)
    link = phone_link.link(player.write_log if player else print)
    if action == "unpair":
        link.forget()
        return outcome.done("phone", result="unpaired", note="the old code no longer works")
    if action in ("view", "close_view"):
        if not player:
            return outcome.failed("phone", "there is no screen to show it on")
        if action == "view" and link.channel is None:
            return outcome.failed("phone", "the phone is not connected: open Lukas on it and check it has internet")
        player.phone_view(action == "view")
        return outcome.done("phone", result="the phone's screen is shown" if action == "view" else "closed")
    if action not in _ACTIONS:
        return outcome.failed("phone", f"unknown action '{action}'")
    tool, wanted = _ACTIONS[action]
    args = {k: p[k] for k in wanted if p.get(k) not in (None, "")}

    def run() -> str:
        ok, result = link.call(tool, {**args, "confirmed": action in ("send_sms", "call")}, 60)
        if not ok:
            return outcome.failed("phone", result)
        return outcome.untrusted("phone", result) if action in _PRIVATE else outcome.done("phone", result=result)

    if action in ("send_sms", "call"):
        if link.channel is None:
            return outcome.failed("phone", "the phone is not connected: open Lukas on it and check it has internet")
        title = "Send a text from your phone" if action == "send_sms" else "Call from your phone"
        return lukas_bridge.ask(f"phone_{action}", title, "\n".join(f"{k}: {v}" for k, v in args.items()), run)
    return run()


TOOL = {
    "name": "phone",
    "description": (
        "The user's Android phone, through the Lukas app on it (hotspot or over the internet). action: status, notifications, read_sms, "
        "send_sms, contacts, call, open_app, open_url, screen (read what is on the phone screen, with tap positions), "
        "tap, type, scroll, button (back/home/recents/notifications), torch, volume, location, ring, files, "
        "view (show the phone's live screen inside Lukas on this PC, where the user controls it with mouse and "
        "keyboard: 'show my phone screen'), close_view, "
        "setup (install or connect the phone app: use when the user wants to connect their phone), unpair. "
        "Look a name up with contacts before texting or calling."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING"},
            "name": {"type": "STRING", "description": "contact or app name"},
            "number": {"type": "STRING"}, "text": {"type": "STRING"}, "url": {"type": "STRING"},
            "x": {"type": "INTEGER"}, "y": {"type": "INTEGER"},
            "label": {"type": "STRING", "description": "what is being tapped"},
            "direction": {"type": "STRING", "description": "up or down"},
            "button": {"type": "STRING"}, "on": {"type": "BOOLEAN"},
            "percent": {"type": "INTEGER", "description": "volume 0-100"},
            "limit": {"type": "INTEGER"}, "query": {"type": "STRING", "description": "file name to look for"},
        },
        "required": ["action"],
    },
    "handler": phone,
}
