# planet.py — "planet mode": show the globe on the HUD and fly it by voice.
#
# The globe itself is gui/globe.py; this is the tool the assistant calls. The
# model is asked to pass the latitude and longitude it knows for a place; only
# when it cannot is the name looked up online.

from __future__ import annotations

import json
import urllib.parse
import urllib.request

from core import outcome

# Zoom for a word: 1 shows the whole planet; 6400 / zoom is roughly the km across.
_ZOOM = {
    "world": 1.0, "globe": 1.0, "continent": 1.8, "country": 4.0, "region": 7.0,
    "city": 400.0, "town": 1500.0, "area": 3000.0, "district": 3000.0, "street": 16000.0,
    "building": 45000.0,
}
_PRECISE = {"area", "district", "street", "building"}     # here a remembered position is not good enough


def _geocode(place: str):
    """(lat, lng) for a place name via OpenStreetMap, or None. Only used when
    the model did not supply coordinates."""
    try:
        url = ("https://nominatim.openstreetmap.org/search?"
               + urllib.parse.urlencode({"q": place, "format": "json", "limit": 1}))
        req = urllib.request.Request(url, headers={"User-Agent": "LukasAssistant/1.0"})
        with urllib.request.urlopen(req, timeout=8) as r:
            data = json.loads(r.read().decode("utf-8", "replace"))
        if data:
            return float(data[0]["lat"]), float(data[0]["lon"])
    except Exception as e:
        print(f"[Planet] geocode failed: {e}")
    return None


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def planet(parameters: dict, player=None) -> str:
    p = parameters or {}
    action = str(p.get("action", "go")).strip().lower()

    if player is None:
        return outcome.failed("planet", "the globe can only run with the window open")

    if action in ("close", "off", "hide", "exit"):
        player.planet_close()
        return outcome.done("planet", result="closed")

    if action in ("open", "on", "show"):
        player.planet_open()
        return outcome.done("planet", result="opened")

    if action in ("satellite", "map", "street_map"):
        style = "satellite" if action == "satellite" else "map"
        player.planet_style(style)
        return outcome.done("planet", result=f"{style} view", note="it shows once zoomed in to a city or closer")

    if action in ("zoom_in", "zoom_out"):
        player.planet_zoom(3.0 if action == "zoom_in" else 1 / 3.0)
        return outcome.done("planet", result=action)

    # action == "go" (default): fly somewhere.
    place = str(p.get("place", "")).strip()
    lat, lng = _num(p.get("lat")), _num(p.get("lng"))
    level = str(p.get("zoom", "")).strip().lower()
    zoom = _ZOOM.get(level, 7.0)

    if level in _PRECISE and place:
        found = _geocode(place)                 # the map's own position for the street or building
        if found:
            lat, lng = found

    if lat is None or lng is None:
        if not place:
            player.planet_open()
            return outcome.done("planet", result="opened", note="give a place to fly to")
        found = _geocode(place)
        if not found:
            return outcome.failed("planet", f"could not find '{place}'",
                                  hint="pass lat and lng for the place")
        lat, lng = found

    player.planet_go(lat, lng, zoom, place)
    return outcome.done("planet", result="flying", place=place or f"{lat:.3f},{lng:.3f}")


TOOL = {
    "name": "planet",
    "description": (
        "Planet mode: our own 3D globe of the Earth on the HUD that zooms right down to streets and "
        "buildings (real satellite pictures with street names, or a drawn street map). "
        "The reactor core moves to the top-left while it is on. "
        "action='open' shows the globe, 'close' hides it, 'zoom_in' / 'zoom_out' move closer or away, "
        "'go' flies to a place. When flying, ALWAYS pass the latitude and longitude you know for the "
        "place in `lat` and `lng` plus a short `place` name — e.g. go to Japan -> place='Japan', "
        "lat=36.2, lng=138.25, zoom='country'. zoom: world, continent, country, region, city, district, "
        "street, building. For a street or a building, give its full name with the city in `place`. "
        "action='map' shows the drawn street map, 'satellite' the pictures. Flying opens the globe by itself."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING", "description": "open | close | go (default) | zoom_in | zoom_out | map | satellite"},
            "place": {"type": "STRING", "description": "Name of the place to fly to (shown on the globe)"},
            "lat": {"type": "NUMBER", "description": "Latitude of the place (pass the value you know)"},
            "lng": {"type": "NUMBER", "description": "Longitude of the place"},
            "zoom": {"type": "STRING", "description": "world | continent | country | region | city | district | street | building"},
        },
        "required": [],
    },
    "handler": planet,
}
