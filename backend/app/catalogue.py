"""The read-only catalogue: 120 restaurants and 3,000 dishes, loaded from JSON into memory (D20).

Also holds the geography we agreed on:
- each city's default address = midpoint of its restaurants (D5)
- 3-5 preset neighbourhoods per city for the profile dropdown (D5)
- straight-line distance, the 10 km delivery radius (D6) and the ETA formula (D7)
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from functools import lru_cache

from .config import settings


@dataclass(frozen=True)
class Restaurant:
    id: str
    name: str
    city: str
    cuisine: str
    description: str
    lat: float
    lng: float
    rating: float
    open_hours: str
    is_open: bool
    price_band: int


@dataclass(frozen=True)
class Dish:
    id: str
    restaurant_id: str
    name: str
    veg_type: str  # veg | egg | nonveg
    jain_friendly: bool
    spice_level: int  # 0-5 (README says 1-5, data has 0s)
    allergens: tuple[str, ...]
    price: int
    prep_minutes: int
    rating: float
    kind: str = "meal"  # meal | snack | dessert (D39): what kind of food it is, for honest alternatives

    @property
    def base_name(self) -> str:
        """'Masala Dosa (Large)' -> 'Masala Dosa'."""
        return self.name.split(" (")[0]


# D39: the one "taste profile" tag. 46 base dishes, hand-checked; anything not listed is a meal.
KINDS = ("meal", "snack", "dessert")
DESSERTS = {"Gulab Jamun", "Rasmalai", "Chocolate Brownie", "Fruit Custard", "Peanut Chikki"}
SNACKS = {"Pani Puri", "Bhel Puri", "Dabeli", "Vada Pav", "Pav Bhaji", "Chicken Kathi Roll", "Medu Vada",
          "Sprouts Chaat", "Chilli Paneer", "Veg Manchurian", "Idli Sambar", "Rava Upma"}


def kind_of(base_name: str) -> str:
    return "dessert" if base_name in DESSERTS else "snack" if base_name in SNACKS else "meal"


@dataclass(frozen=True)
class Place:
    """A delivery address: a label plus coordinates."""

    label: str
    city: str
    lat: float
    lng: float


# D5: preset neighbourhoods per city (approximate real coordinates). The city
# midpoint is added in front of these at load time and is the default.
NEIGHBOURHOODS: dict[str, list[tuple[str, float, float]]] = {
    "Bengaluru": [
        ("Koramangala", 12.9352, 77.6245),
        ("Indiranagar", 12.9784, 77.6408),
        ("Jayanagar", 12.9250, 77.5938),
        ("Malleshwaram", 13.0035, 77.5710),
    ],
    "Mumbai": [
        ("Bandra West", 19.0596, 72.8295),
        ("Andheri East", 19.1136, 72.8697),
        ("Dadar", 19.0178, 72.8478),
        ("Powai", 19.1176, 72.9060),
    ],
    "Delhi": [
        ("Connaught Place", 28.6315, 77.2167),
        ("Karol Bagh", 28.6519, 77.1909),
        ("Lajpat Nagar", 28.5677, 77.2433),
        ("Mayur Vihar", 28.6090, 77.2950),
    ],
    "Hyderabad": [
        ("Banjara Hills", 17.4156, 78.4347),
        ("Ameerpet", 17.4375, 78.4482),
        ("Secunderabad", 17.4399, 78.4983),
        ("Charminar", 17.3616, 78.4747),
    ],
    "Chennai": [
        ("T. Nagar", 13.0418, 80.2341),
        ("Mylapore", 13.0368, 80.2676),
        ("Anna Nagar", 13.0850, 80.2101),
        ("Adyar", 13.0012, 80.2565),
    ],
    "Pune": [
        ("Koregaon Park", 18.5362, 73.8940),
        ("Kothrud", 18.5074, 73.8077),
        ("Shivajinagar", 18.5308, 73.8475),
        ("Viman Nagar", 18.5679, 73.9143),
    ],
}


@dataclass
class Catalogue:
    restaurants: dict[str, Restaurant]
    dishes: dict[str, Dish]
    dishes_by_restaurant: dict[str, list[Dish]]
    city_midpoints: dict[str, Place]
    neighbourhoods: dict[str, list[Place]] = field(default_factory=dict)

    @property
    def cities(self) -> list[str]:
        return sorted(self.city_midpoints)

    def city_named(self, name: str) -> str | None:
        """Case-insensitive city lookup ('bangalore' and 'bengaluru' both work)."""
        aliases = {"bangalore": "Bengaluru", "bombay": "Mumbai", "new delhi": "Delhi", "madras": "Chennai"}
        key = (name or "").strip().lower()
        key = aliases.get(key, key)
        for city in self.city_midpoints:
            if city.lower() == key:
                return city
        return None

    def place(self, city: str, label: str | None = None) -> Place:
        """A preset place in a city by label; the midpoint if label is missing/unknown."""
        for p in self.neighbourhoods.get(city, []):
            if label and p.label.lower() == label.lower():
                return p
        return self.city_midpoints[city]


def _load_json(name: str):
    with open(settings.data_dir / name, encoding="utf-8") as f:
        return json.load(f)


@lru_cache(maxsize=1)
def get_catalogue() -> Catalogue:
    restaurants = {
        r["id"]: Restaurant(
            id=r["id"], name=r["name"], city=r["city"], cuisine=r["cuisine"],
            description=r["description"], lat=float(r["lat"]), lng=float(r["lng"]),
            rating=float(r["rating"]), open_hours=r["open_hours"], is_open=bool(r["is_open"]),
            price_band=int(r["price_band"]),
        )
        for r in _load_json("restaurants.json")
    }
    dishes: dict[str, Dish] = {}
    by_rest: dict[str, list[Dish]] = {rid: [] for rid in restaurants}
    for d in _load_json("dishes.json"):
        dish = Dish(
            id=d["id"], restaurant_id=d["restaurant_id"], name=d["name"], veg_type=d["veg_type"],
            jain_friendly=bool(d["jain_friendly"]), spice_level=int(d["spice_level"]),
            allergens=tuple(sorted(a.strip().lower() for a in d["allergens"])), price=int(d["price"]),
            prep_minutes=int(d["prep_minutes"]), rating=float(d["rating"]),
            kind=kind_of(d["name"].split(" (")[0]),
        )
        dishes[dish.id] = dish
        by_rest[dish.restaurant_id].append(dish)

    midpoints: dict[str, Place] = {}
    for city in sorted({r.city for r in restaurants.values()}):
        rs = [r for r in restaurants.values() if r.city == city]
        midpoints[city] = Place(
            label=f"{city} city centre", city=city,
            lat=round(sum(r.lat for r in rs) / len(rs), 5), lng=round(sum(r.lng for r in rs) / len(rs), 5),
        )
    neighbourhoods = {
        city: [midpoints[city]] + [Place(label=n, city=city, lat=la, lng=lo) for n, la, lo in NEIGHBOURHOODS.get(city, [])]
        for city in midpoints
    }
    return Catalogue(restaurants, dishes, by_rest, midpoints, neighbourhoods)


# ---------------------------------------------------------------- geography

def distance_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Straight-line (haversine) distance in km. No maps API (D7)."""
    p = math.pi / 180
    a = (math.sin((lat2 - lat1) * p / 2) ** 2
         + math.cos(lat1 * p) * math.cos(lat2 * p) * math.sin((lng2 - lng1) * p / 2) ** 2)
    return 6371.0 * 2 * math.asin(math.sqrt(a))


def travel_minutes(km: float) -> float:
    return km / settings.rider_speed_kmph * 60


def eta_minutes(prep_minutes: int, km: float) -> int:
    """D7: ETA = prep time + travel time at the average rider speed, rounded up to a whole minute."""
    return math.ceil(prep_minutes + travel_minutes(km))


def eta_range(minutes: int) -> tuple[int, int]:
    """The 5-minute window shown to users: 42 -> (40, 45), 28 -> (25, 30), 30 -> (25, 30).

    The upper end is the ETA rounded UP to a multiple of 5, so the real ETA is
    never later than what we display, and a 'within 30 minutes' filter can check
    the upper end (D7).
    """
    hi = max(5, math.ceil(minutes / 5) * 5)
    return hi - 5, hi


def eta_label(minutes: int) -> str:
    lo, hi = eta_range(minutes)
    return f"{lo}-{hi} min"
