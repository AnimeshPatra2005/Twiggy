"""Bonus: suggestions based on time of day (IST) and live weather (D33).

Weather comes from Open-Meteo (free, no API key). If it is unreachable we fall
back to time-of-day only, so this can never break ordering.
"""

from __future__ import annotations

import re
import time
from datetime import datetime
from zoneinfo import ZoneInfo

import httpx

from .commerce import search_restaurants
from .db import User

IST = ZoneInfo("Asia/Kolkata")
_weather_cache: dict[str, tuple[float, dict | None]] = {}

# WMO weather codes that mean rain / drizzle / thunderstorm.
_RAIN_CODES = set(range(51, 68)) | set(range(80, 83)) | {95, 96, 99}


def get_weather(lat: float, lng: float) -> dict | None:
    key = f"{lat:.2f},{lng:.2f}"
    cached = _weather_cache.get(key)
    if cached and time.time() - cached[0] < 900:
        return cached[1]
    try:
        r = httpx.get("https://api.open-meteo.com/v1/forecast",
                      params={"latitude": lat, "longitude": lng, "current": "temperature_2m,weather_code"},
                      timeout=4)
        cur = r.json()["current"]
        out = {"temperature_c": cur["temperature_2m"], "raining": int(cur["weather_code"]) in _RAIN_CODES}
    except Exception:  # network trouble must never block ordering
        out = None
    _weather_cache[key] = (time.time(), out)
    return out


def _time_slot(hour: int) -> tuple[str, dict, str]:
    if 6 <= hour < 11:
        return "breakfast", {"cuisine": "South Indian", "max_spice": 2}, "a light South Indian breakfast"
    if 11 <= hour < 16:
        return "lunch", {"query": "thali" if hour < 13 else "biryani"}, "a filling lunch"
    if 16 <= hour < 19:
        return "evening snack", {"cuisine": "Street Food"}, "an evening street-food snack"
    if 19 <= hour < 23:
        return "dinner", {"cuisine": "North Indian"}, "a hearty dinner"
    return "late night", {"sort": "eta"}, "something quick from a late-night kitchen"


def get_suggestions(user: User, now: datetime | None = None) -> dict:
    now = now or datetime.now(IST)
    slot, filters, why = _time_slot(now.hour)
    weather = get_weather(user.lat, user.lng)
    reason = f"It's {now.strftime('%I:%M %p').lstrip('0')} in {user.city}, so {why}"
    if weather:
        if weather["raining"]:
            filters = {"cuisine": "Street Food", "min_spice": 3}
            reason = f"It's raining in {user.city}: hot, spicy street food is the classic choice"
        elif weather["temperature_c"] >= 33:
            filters = {"cuisine": "Desserts"}
            reason = f"It's {weather['temperature_c']:.0f}°C in {user.city}: something cool and sweet"
        elif weather["temperature_c"] <= 16:
            filters = {"min_spice": 3, "sort": "eta"}
            reason = f"It's a chilly {weather['temperature_c']:.0f}°C in {user.city}: something hot and spicy"
    res = search_restaurants(user, limit=3, dishes_per_restaurant=2, **filters)
    if not res.results:  # suggestions must never be empty: fall back to top-rated
        res = search_restaurants(user, limit=3, dishes_per_restaurant=2, sort="rating")
    picks, seen = [], set()
    for r in res.results:
        for d in r.matching_dishes if r.can_order else []:
            base = re.sub(r"\s*\([^)]*\)$", "", d.name)  # one size variant per dish
            if base in seen:
                continue
            seen.add(base)
            picks.append({"restaurant_id": r.id, "restaurant_name": r.name, "dish_id": d.id, "dish_name": d.name,
                          "price": d.price, "eta_label": d.eta_label})
    picks = picks[:5]
    return {"time_slot": slot, "local_time": now.strftime("%H:%M"), "weather": weather, "reason": reason,
            "suggestions": picks}
