import asyncio, ipaddress, re, socket
from urllib.parse import urljoin, urlparse
import httpx
from bs4 import BeautifulSoup
from . import tool
from ..store import settings

CODES = {0: "clear", 1: "mostly clear", 2: "partly cloudy", 3: "cloudy", 45: "fog", 48: "fog", 51: "light drizzle", 53: "drizzle",
         55: "heavy drizzle", 61: "light rain", 63: "rain", 65: "heavy rain", 71: "light snow", 73: "snow", 75: "heavy snow",
         80: "showers", 81: "showers", 82: "heavy showers", 95: "thunderstorm", 96: "thunderstorm with hail", 99: "thunderstorm with hail"}


async def check_public(url):
    """Refuse addresses on this PC or home network, including Lukas's own screen."""
    p = urlparse(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        raise ValueError("Only http and https addresses are allowed")
    infos = await asyncio.get_running_loop().getaddrinfo(p.hostname, p.port or 443, type=socket.SOCK_STREAM)
    if any(not ipaddress.ip_address(i[4][0].split("%")[0]).is_global for i in infos):
        raise ValueError("Addresses on the PC or home network are blocked")


async def find_city(client, text):
    """Accept "Doha", "Doha, Qatar" and "Qatar - Doha"."""
    parts = [p.strip() for p in re.split(r"[,،/|]|\s-\s", text) if p.strip()]
    hits = []
    for p in dict.fromkeys([text.strip(), *parts]):
        r = await client.get("https://geocoding-api.open-meteo.com/v1/search", params={"name": p, "count": 5})
        hits += r.json().get("results") or []
    towns = [h for h in hits if str(h.get("feature_code", "")).startswith("PPL")] or hits
    return max(towns, key=lambda h: (h.get("country", "").lower() in [p.lower() for p in parts], h.get("population") or 0), default=None)


@tool("web", "Current weather and a 3-day forecast. Leave city empty for the user's own city.", {"city": "City name in English"}, optional=("city",))
async def weather(ctx, city=""):
    city = city or settings.get("city")
    if not city:
        return "No city is saved. Ask the user which city."
    async with httpx.AsyncClient(timeout=20) as c:
        g = await find_city(c, city)
        if not g:
            return f"Could not find {city}."
        w = (await c.get("https://api.open-meteo.com/v1/forecast", params={
            "latitude": g["latitude"], "longitude": g["longitude"], "timezone": "auto", "forecast_days": 3,
            "current": "temperature_2m,apparent_temperature,relative_humidity_2m,wind_speed_10m,weather_code",
            "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max,weather_code"})).json()
    n, d = w["current"], w["daily"]
    days = "; ".join(f"{d['time'][i]}: {CODES.get(d['weather_code'][i], 'mixed')}, {d['temperature_2m_min'][i]} to {d['temperature_2m_max'][i]}°C, "
                     f"rain chance {d['precipitation_probability_max'][i]}%" for i in range(len(d["time"])))
    return (f"{g['name']}, {g.get('country', '')}: now {CODES.get(n['weather_code'], 'mixed')}, {n['temperature_2m']}°C, feels like "
            f"{n['apparent_temperature']}°C, humidity {n['relative_humidity_2m']}%, wind {n['wind_speed_10m']} km/h. {days}")


@tool("web", "Search the web for current or uncertain information", {"query": "Search words"})
async def web_search(ctx, query):
    from ddgs import DDGS
    rows = await asyncio.to_thread(lambda: list(DDGS(timeout=15).text(query, max_results=6)))
    return "\n\n".join(f"{r['title']}\n{r['href']}\n{r['body']}" for r in rows) or "No results."


@tool("web", "Read the text of a public web page", {"url": "Full address"}, risk="leak")
async def read_page(ctx, url):
    async with httpx.AsyncClient(timeout=20, headers={"User-Agent": "Mozilla/5.0 (compatible; PersonalAssistant/1.0)"}) as c:
        for _ in range(5):
            await check_public(url)
            async with c.stream("GET", url) as r:
                if r.is_redirect:
                    url = urljoin(url, r.headers["location"])
                    continue
                r.raise_for_status()
                body = b""
                async for part in r.aiter_bytes():
                    body += part
                    if len(body) > 3_000_000:
                        break
                break
        else:
            return "Too many redirects."
    soup = BeautifulSoup(body, "html.parser")
    for t in soup(["script", "style", "nav", "footer", "svg"]):
        t.decompose()
    return " ".join(soup.get_text(" ").split())[:8000] or "The page has no readable text."
