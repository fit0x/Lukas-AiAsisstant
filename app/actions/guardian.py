# guardian.py — switch the system alerts on or off and set where they trigger.
# The watching itself is actions/system_monitor.py, run by the main loop.

from __future__ import annotations

from actions import system_monitor as monitor
from core import outcome


def guardian(parameters: dict, player=None) -> str:
    p = parameters or {}
    action = str(p.get("action", "status")).strip().lower()
    config = monitor.load_config()
    if action in ("on", "off"):
        config["enabled"] = action == "on"
        monitor.save_config(config)
    elif action == "set":
        metric = str(p.get("metric", "")).strip().lower()
        if metric not in monitor.DEFAULT_THRESHOLDS:
            return outcome.failed("guardian", f"unknown measure '{metric}'", hint="cpu, ram, disk, battery, temp or gpu")
        try:
            value = float(p.get("value"))
        except (TypeError, ValueError):
            return outcome.failed("guardian", "give the percentage as a number")
        if not 0 <= value <= 110:
            return outcome.failed("guardian", "the value must be between 0 (never) and 110")
        config[metric] = value
        monitor.save_config(config)
    elif action != "status":
        return outcome.failed("guardian", f"unknown action '{action}'")
    now = monitor.readings()
    limits = ", ".join(f"{k} {'below' if k == 'battery' else 'above'} {config[k]:g}" if config[k] else f"{k} off"
                       for k in monitor.DEFAULT_THRESHOLDS)
    return outcome.done("guardian", result=f"alerts are {'on' if config['enabled'] else 'off'}. Limits: {limits}. "
                        f"Now: cpu {now['cpu']:.0f}%, ram {now['ram']:.0f}%, disk {now['disk']:.0f}% full, "
                        + (f"battery {now['battery']:.0f}%{' charging' if now['plugged'] else ''}" if now["battery"] >= 0 else "no battery"))


TOOL = {
    "name": "guardian",
    "description": (
        "System Guardian: spoken and on-screen alerts when the PC's CPU, memory, disk, temperature or graphics card "
        "goes over a limit, or the battery runs low. action='status' | 'on' | 'off' | 'set' with `metric` "
        "(cpu, ram, disk, battery, temp, gpu) and `value` (percent; 0 turns that one off)."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING", "description": "status | on | off | set"},
            "metric": {"type": "STRING"}, "value": {"type": "NUMBER"},
        },
        "required": ["action"],
    },
    "handler": guardian,
}
