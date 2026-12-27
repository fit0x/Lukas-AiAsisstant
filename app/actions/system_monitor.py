"""
System Monitor — background metric checks with voice alert support.
Zero subprocess calls on all platforms — uses ctypes/pynvml/psutil/wmi only.
"""
import ctypes
import json
import os
import platform
import time
from pathlib import Path

import psutil

_OS = platform.system()  # "Windows" | "Darwin" | "Linux"

DEFAULT_THRESHOLDS = {
    "cpu":     90.0,
    "ram":     90.0,
    "temp":    85.0,
    "gpu":     95.0,
    "disk":    90.0,        # percent of the system drive that is full
    "battery": 20.0,        # alert when this low and not charging
}
CONFIG = Path(__file__).resolve().parent.parent.parent / "data" / "guardian.json"


def load_config() -> dict:
    """The user's limits and whether alerts are on. A limit of 0 means never."""
    out = {"enabled": True, **DEFAULT_THRESHOLDS}
    try:
        saved = json.loads(CONFIG.read_text(encoding="utf-8"))
        out.update({k: type(out[k])(v) for k, v in saved.items() if k in out})
    except (OSError, ValueError, TypeError, AttributeError):
        pass
    return out


def save_config(config: dict) -> None:
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    CONFIG.write_text(json.dumps(config, indent=1), encoding="utf-8")


def readings() -> dict:
    """The numbers the alerts are judged on. battery is -1 on a machine without one."""
    battery = psutil.sensors_battery() if hasattr(psutil, "sensors_battery") else None
    drive = os.environ.get("SystemDrive", "") + os.sep
    return {"cpu": psutil.cpu_percent(interval=None), "ram": psutil.virtual_memory().percent,
            "disk": psutil.disk_usage(drive).percent,
            "battery": float(battery.percent) if battery else -1.0,
            "plugged": bool(battery.power_plugged) if battery else True,
            "temp": _get_cpu_temp(), "gpu": _get_gpu_usage()}


_COOLDOWN   = 300
_CPU_STREAK = 3

# ── NVML DLL cache (Windows: nvml.dll, Linux: libnvidia-ml.so.1) ─────────────
_nvml_lib: object = None
_nvml_ok:  object = None   # None=untested  True=works  False=unavailable


def _nvml_gpu() -> float:
    """GPU utilisation via NVML — zero subprocess on all platforms."""
    global _nvml_lib, _nvml_ok
    if _nvml_ok is False:
        return -1.0
    try:
        class _Util(ctypes.Structure):
            _fields_ = [("gpu", ctypes.c_uint), ("memory", ctypes.c_uint)]

        if _nvml_lib is None:
            if _OS == "Windows":
                candidates = ("nvml", r"C:\Windows\System32\nvml.dll")
                _load = ctypes.WinDLL
            else:
                candidates = (
                    "libnvidia-ml.so.1",
                    "libnvidia-ml.so",
                    "libnvidia-ml.dylib",
                )
                _load = ctypes.CDLL
            for name in candidates:
                try:
                    lib = _load(name)
                    lib.nvmlInit_v2()
                    _nvml_lib = lib
                    break
                except Exception:
                    continue

        if _nvml_lib is None:
            _nvml_ok = False
            return -1.0

        dev = ctypes.c_void_p()
        _nvml_lib.nvmlDeviceGetHandleByIndex_v2(0, ctypes.byref(dev))
        u = _Util()
        _nvml_lib.nvmlDeviceGetUtilizationRates(dev, ctypes.byref(u))
        _nvml_ok = True
        return float(u.gpu)
    except Exception:
        _nvml_ok = False
        return -1.0


def _get_gpu_usage() -> float:
    # pynvml — subprocess-free, works everywhere if installed
    try:
        import pynvml  # type: ignore
        pynvml.nvmlInit()
        h = pynvml.nvmlDeviceGetHandleByIndex(0)
        return float(pynvml.nvmlDeviceGetUtilizationRates(h).gpu)
    except Exception:
        pass

    return _nvml_gpu()


def _get_cpu_temp() -> float:
    # psutil — works on Linux; occasionally Windows with proper drivers
    try:
        temps = psutil.sensors_temperatures()
        for name in ["coretemp", "k10temp", "cpu_thermal", "acpitz",
                     "cpu-thermal", "zenpower", "it8688"]:
            if name in temps and temps[name]:
                return temps[name][0].current
        for entries in temps.values():
            if entries:
                return entries[0].current
    except Exception:
        pass

    # Windows: wmi module (pure Python COM, zero subprocess)
    if _OS == "Windows":
        try:
            import wmi  # type: ignore
            w = wmi.WMI(namespace="root/wmi")
            tz = w.MSAcpi_ThermalZoneTemperature()
            if tz:
                return (tz[0].CurrentTemperature / 10.0) - 273.15
        except Exception:
            pass

    return -1.0


def get_system_status() -> dict:
    """Snapshot of current system metrics for the system_status tool."""
    cpu  = psutil.cpu_percent(interval=0.2)
    ram  = psutil.virtual_memory()
    temp = _get_cpu_temp()
    gpu  = _get_gpu_usage()

    boot_time   = psutil.boot_time()
    uptime_secs = time.time() - boot_time
    uptime_h    = int(uptime_secs // 3600)
    uptime_m    = int((uptime_secs % 3600) // 60)

    return {
        "cpu_percent":   round(cpu, 1),
        "ram_percent":   round(ram.percent, 1),
        "ram_used_gb":   round(ram.used   / 1024 ** 3, 1),
        "ram_total_gb":  round(ram.total  / 1024 ** 3, 1),
        "cpu_temp_c":    round(temp, 1) if temp > 0 else None,
        "gpu_percent":   round(gpu,  1) if gpu  >= 0 else None,
        "uptime":        f"{uptime_h}h {uptime_m}m",
        "process_count": len(psutil.pids()),
    }


class SystemMonitor:
    """
    Stateful monitor — cooldown state persists across session reconnections.
    Call check() periodically; returns a [SYSTEM_ALERT] string or None, and
    leaves the same news in `plain` for the screen.
    """

    def __init__(self, thresholds: dict | None = None):
        self.fixed        = thresholds          # tests, or a caller that wants its own limits
        self.thresholds   = {**DEFAULT_THRESHOLDS, **(thresholds or {})}
        self._last_alert: dict[str, float] = {}
        self._cpu_streak  = 0
        self.plain        = ""

    def _can_alert(self, key: str) -> bool:
        return (time.monotonic() - self._last_alert.get(key, -_COOLDOWN * 2)) > _COOLDOWN

    def _record(self, key: str):
        self._last_alert[key] = time.monotonic()

    def check(self) -> str | None:
        self.plain = ""
        if self.fixed is None:
            config = load_config()
            if not config["enabled"]:
                return None
            self.thresholds = {k: config[k] for k in DEFAULT_THRESHOLDS}
        try:
            now = readings()
        except Exception:
            return None
        limit = self.thresholds
        alerts: list[str] = []
        news: list[str] = []

        def raise_alert(key, text, instruction):
            if self._can_alert(key):
                self._record(key)
                news.append(text)
                alerts.append(f"[SYSTEM_ALERT] {text}. {instruction}")

        if limit["cpu"] and now["cpu"] >= limit["cpu"]:
            self._cpu_streak += 1
            if self._cpu_streak >= _CPU_STREAK:
                raise_alert("cpu", f"CPU usage has been very high ({now['cpu']:.0f}%)",
                            "Warn the user in their language and suggest closing heavy applications.")
                self._cpu_streak = 0
        else:
            self._cpu_streak = 0
        if limit["ram"] and now["ram"] >= limit["ram"]:
            raise_alert("ram", f"Memory is at {now['ram']:.0f}%", "Warn the user and suggest freeing memory.")
        if limit["disk"] and now["disk"] >= limit["disk"]:
            raise_alert("disk", f"The system drive is {now['disk']:.0f}% full", "Warn the user and suggest freeing space.")
        if limit["battery"] and 0 <= now["battery"] <= limit["battery"] and not now["plugged"]:
            raise_alert("battery", f"Battery is down to {now['battery']:.0f}%", "Tell the user to plug in the charger.")
        if limit["temp"] and now["temp"] > 0 and now["temp"] >= limit["temp"]:
            raise_alert("temp", f"CPU temperature is {now['temp']:.0f}°C", "Warn the user and advise reducing load.")
        if limit["gpu"] and now["gpu"] >= 0 and now["gpu"] >= limit["gpu"]:
            raise_alert("gpu", f"Graphics card load is at {now['gpu']:.0f}%", "Briefly inform the user.")

        self.plain = "; ".join(news)
        return " ".join(alerts) if alerts else None
