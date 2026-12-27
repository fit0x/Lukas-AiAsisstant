"""Real numbers for the dashboard. Nothing here is sent anywhere, except the city name to the weather service."""
import asyncio, datetime as dt, itertools, platform, time
from pathlib import Path
import httpx, psutil
from .store import db, settings
from .tools.web import CODES, find_city

_cache = {}


async def cached(key, seconds, make):
    old = _cache.get(key)
    if old and time.monotonic() - old[0] < seconds:
        return old[1]
    value = await make()
    _cache[key] = (time.monotonic(), value)
    return value


def programs():
    """Memory per program, with all windows and helpers of one program added together."""
    total = {}
    for p in psutil.process_iter(["name", "memory_info"]):
        if p.info["memory_info"] and p.info["name"]:
            n = total.setdefault(p.info["name"].removesuffix(".exe"), [0, 0])
            n[0] += p.info["memory_info"].rss
            n[1] += 1
    return [{"name": k, "mb": round(v[0] / 1e6), "count": v[1]} for k, v in sorted(total.items(), key=lambda x: -x[1][0])[:3]]


async def system():
    m, d, b, n = psutil.virtual_memory(), psutil.disk_usage(str(Path.home())), psutil.sensors_battery(), psutil.net_io_counters()
    return {"device": platform.node() or "This PC", "cores": psutil.cpu_percent(percpu=True), "memory": m.percent, "memory_used": m.used, "memory_total": m.total,
            "disk": d.percent, "disk_free": d.free, "battery": b and round(b.percent), "charging": bool(b and b.power_plugged),
            "down": n.bytes_recv, "up": n.bytes_sent, "time": time.time(), "uptime": time.time() - psutil.boot_time(),
            "programs": await cached("programs", 10, lambda: asyncio.to_thread(programs))}


def activity():
    today = dt.date.today()
    start = today - dt.timedelta(days=today.weekday() + 28)        # five full weeks, Monday first
    since = dt.datetime.combine(start, dt.time()).timestamp()
    counts = [0] * 35
    for r in db.rows("select ts from messages where role='user' and ts>=?", since):
        counts[(dt.date.fromtimestamp(r["ts"]) - start).days] += 1
    return {"start": start.isoformat(), "today": (today - start).days, "counts": counts,
            "reminders": db.rows("select due,text,repeat from reminders where done=0 order by due limit 4"),
            "actions": db.rows("select ts,tool,outcome from audit order by id desc limit 8")}


async def weather():
    city = settings.get("city")
    if not city:
        return {}

    async def fetch():
        async with httpx.AsyncClient(timeout=15) as c:
            g = await find_city(c, city)
            if not g:
                return {"error": f"Could not find {city}"}
            r = await c.get("https://api.open-meteo.com/v1/forecast", params={
                "latitude": g["latitude"], "longitude": g["longitude"], "timezone": "auto", "forecast_hours": 24,
                "current": "temperature_2m,apparent_temperature,relative_humidity_2m,wind_speed_10m,weather_code", "hourly": "temperature_2m"})
            r.raise_for_status()
            w = r.json()
        n = w["current"]
        return {"city": g["name"], "lat": g["latitude"], "lon": g["longitude"], "temp": n["temperature_2m"], "feels": n["apparent_temperature"],
                "humidity": n["relative_humidity_2m"], "wind": n["wind_speed_10m"], "sky": CODES.get(n["weather_code"], "mixed"),
                "hours": [x[11:16] for x in w["hourly"]["time"]], "temps": w["hourly"]["temperature_2m"]}
    try:
        return await cached("weather:" + city, 900, fetch)
    except (httpx.HTTPError, KeyError, ValueError):
        return {"error": "Weather is unavailable right now"}


async def news():
    """Top world headlines, alternating between the two outlets."""
    from .greeting import headlines

    async def fetch():
        by = {}
        for source, title, _, link, when in await headlines():
            if link.startswith("https://"):
                by.setdefault(source, []).append({"source": source, "title": title, "link": link, "time": when})
        rows = [x for pair in itertools.zip_longest(*by.values()) for x in pair if x][:5]
        if not rows:
            raise ValueError
        return rows
    try:
        return await cached("news", 600, fetch)
    except ValueError:
        return []
