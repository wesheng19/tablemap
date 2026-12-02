"""Per-place checks for step 4d/4e: cuisine, constraints, companions.

Every check returns a Verdict plus a short "why", so reasons and the "what I understood" view can
show how sure we are. With OpenStreetMap data most checks are tag lookups or name heuristics;
anything that needs real judgment returns "unknown" for now (an LLM judge plugs in later).
"""

import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal
from zoneinfo import ZoneInfo

from ..spec import Companion, Constraint

Verdict = Literal["pass", "likely", "unknown", "unlikely", "fail"]
VERDICT_SCORE: dict[str, float] = {"pass": 1.0, "likely": 0.6, "unknown": 0.0, "unlikely": -0.6, "fail": -1.0}
LOCAL_TZ = ZoneInfo("America/Los_Angeles")


# ---------- place ----------

@dataclass
class Place:
    id: str
    name: str
    lat: float
    lon: float
    categories: list[str]
    tags: dict                      # raw OSM tags
    address: str | None = None
    cuisines: list[str] = field(default_factory=list)

    @classmethod
    def from_geoapify(cls, p: dict) -> "Place":
        tags = (p.get("datasource") or {}).get("raw") or {}
        cats = p.get("categories") or []
        cuisines = [c.strip().lower() for c in str(tags.get("cuisine", "")).split(";") if c.strip()]
        for c in cats:  # e.g. catering.restaurant.chinese
            parts = c.split(".")
            if len(parts) == 3 and parts[0] == "catering" and parts[2] not in cuisines:
                cuisines.append(parts[2])
        return cls(
            id=p["place_id"],
            name=p.get("name") or tags.get("name") or "",
            lat=p["lat"],
            lon=p["lon"],
            categories=cats,
            tags=tags,
            address=p.get("address_line2") or p.get("formatted"),
            cuisines=cuisines,
        )

    @property
    def text(self) -> str:
        """Lowercased name + cuisines, for keyword heuristics."""
        return f"{self.name} {' '.join(self.cuisines)}".lower().replace("_", " ")

    @property
    def is_restaurant(self) -> bool:
        return self.tags.get("amenity") in ("restaurant", "fast_food", "food_court") or any(
            c.startswith(("catering.restaurant", "catering.fast_food", "catering.food_court")) for c in self.categories
        )


# ---------- opening hours ----------

DAY = r"(?:Mo|Tu|We|Th|Fr|Sa|Su)"
DAYS = ["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"]
DAYSPEC = rf"{DAY}(?:-{DAY})?(?:,{DAY}(?:-{DAY})?)*"
TIME_RANGE = r"(\d{1,2}):(\d{2})-(\d{1,2}):(\d{2})\+?"


def parse_opening_hours(s: str) -> dict[int, list[tuple[int, int]]] | None:
    """Common OSM opening_hours forms -> {weekday: [(start_min, end_min)]}; end may exceed 1440
    (open past midnight). Returns None for anything it doesn't understand: callers say "unknown"."""
    s = s.strip()
    if s == "24/7":
        return {d: [(0, 1440)] for d in range(7)}
    week: dict[int, list[tuple[int, int]]] = {}
    # rules are separated by ";" or by "," followed by a new day spec ("Mo-Fr 9:00-17:00, Sa 10:00-14:00")
    for rule in re.split(rf";|,\s*(?={DAY}\b)", s):
        rule = rule.strip()
        if not rule or rule.startswith("PH"):
            continue
        m = re.fullmatch(rf"(?:({DAYSPEC})\s+)?(.+)", rule)
        if not m:
            return None
        dayspec, times = m.group(1), m.group(2).strip()
        days = _expand_days(dayspec) if dayspec else list(range(7))
        if times.lower() in ("off", "closed"):
            ranges = []
        else:
            ranges = []
            for part in times.split(","):
                tm = re.fullmatch(TIME_RANGE, part.strip())
                if not tm:
                    return None
                h1, m1, h2, m2 = map(int, tm.groups())
                start, end = h1 * 60 + m1, h2 * 60 + m2
                if end <= start:
                    end += 1440
                ranges.append((start, end))
        for d in days:  # a later rule overrides earlier ones for the days it names
            week[d] = ranges
    return week


def _expand_days(spec: str) -> list[int]:
    out: list[int] = []
    for part in spec.split(","):
        a, _, b = part.partition("-")
        i, j = DAYS.index(a), DAYS.index(b or a)
        out += [k % 7 for k in range(i, (j if j >= i else j + 7) + 1)]
    return out


def is_open(opening_hours: str | None, when: datetime) -> bool | None:
    if not opening_hours:
        return None
    week = parse_opening_hours(opening_hours)
    if week is None:
        return None
    if when.tzinfo is not None:
        when = when.astimezone(LOCAL_TZ)
    d, t = when.weekday(), when.hour * 60 + when.minute
    if any(a <= t < b for a, b in week.get(d, [])):
        return True
    return any(b > 1440 and t < b - 1440 for _, b in week.get((d - 1) % 7, []))


# ---------- cuisine ----------

SPECIFIC_CUISINE_WORDS = {
    "sichuan": ("sichuan", "szechuan", "szechwan", "chongqing", "chengdu", "mala", "spicy", "川"),
    "hunan": ("hunan", "xiang", "湘"),
    "cantonese": ("cantonese", "dim sum", "hong kong", "canton"),
    "shanghainese": ("shanghai", "xiao long bao", "xlb"),
    "taiwanese": ("taiwan",),
    "dim sum": ("dim sum", "dimsum"),
}


def broad_cuisine_match(place: Place, broad: list[str]) -> bool:
    wanted = {b.lower() for b in broad}
    if wanted & set(place.cuisines):
        return True
    return any(w.replace("_", " ") in place.name.lower() for w in wanted)


def specific_cuisine_verdict(place: Place, specific: str) -> tuple[Verdict, str]:
    words = SPECIFIC_CUISINE_WORDS.get(specific.lower(), (specific.lower(),))
    hit = next((w for w in words if w in place.text), None)
    if hit:
        return "likely", f"name or tags mention '{hit}'"
    return "unknown", f"no sign of {specific} in name or tags (OSM only tags broad cuisine)"


# ---------- constraints ----------

SPICY_WORDS = ("spicy", "sichuan", "szechuan", "szechwan", "hunan", "chongqing", "mala", "hot pot", "hotpot", "chengdu", "麻辣", "川", "湘")


def check_constraint(c: Constraint, place: Place) -> tuple[Verdict, str]:
    t = place.tags
    match c.key:
        case "open_at":
            when = c.value if isinstance(c.value, datetime) else datetime.fromisoformat(str(c.value))
            open_ = is_open(t.get("opening_hours"), when)
            if open_ is None:
                return "unknown", "no readable opening hours"
            return ("pass", "open then") if open_ else ("fail", f"closed then ({t.get('opening_hours')})")
        case "diet":
            v = str(c.value).lower()
            tag = t.get(f"diet:{v}")
            if tag in ("yes", "only"):
                return "pass", f"tagged diet:{v}={tag}"
            if tag == "no":
                return "fail", f"tagged diet:{v}=no"
            if v in place.cuisines:
                return "pass", f"cuisine is {v}"
            return "unknown", f"no {v} info in OSM"
        case "spice":
            if str(c.value).lower() == "mild":
                hit = next((w for w in SPICY_WORDS if w in place.text), None)
                if hit:
                    return "unlikely", f"name or cuisine suggests spicy food ('{hit}')"
            return "unknown", "no spice info in OSM"
        case "wheelchair":
            return {"yes": ("pass", "wheelchair=yes"), "limited": ("likely", "wheelchair=limited"),
                    "no": ("fail", "wheelchair=no")}.get(t.get("wheelchair"), ("unknown", "no wheelchair info"))
        case "outdoor_seating":
            return {"yes": ("pass", "outdoor_seating=yes"), "no": ("fail", "outdoor_seating=no")}.get(
                t.get("outdoor_seating"), ("unknown", "no outdoor seating info"))
        case "kid_friendly":
            if any(t.get(k) == "yes" for k in ("kids_area", "highchair", "changing_table")):
                return "likely", "has kids facilities tagged"
            return "unknown", "no kids info"
        case "price_max":
            return "unknown", "no price data in OSM"
        case _:
            return "unknown", "needs judgment (not checked yet)"


# ---------- companions ----------

COMPANION_RULES: dict[str, dict] = {
    "dessert": {
        "cats": ("catering.ice_cream", "catering.cafe.dessert", "catering.cafe.ice_cream", "catering.cafe.frozen_yogurt",
                 "catering.cafe.donut", "catering.cafe.cake", "catering.cafe.crepe", "commercial.food_and_drink.confectionery"),
        "amenity": ("ice_cream",), "shop": ("confectionery", "pastry", "chocolate"),
        "cuisine": ("dessert", "ice_cream", "frozen_yogurt", "donut", "cake", "crepe", "waffle", "pastry", "gelato"),
        "words": ("dessert", "gelato", "creamery", "sweets", "patisserie"),
    },
    "bubble_tea": {"cats": ("catering.cafe.bubble_tea",), "cuisine": ("bubble_tea",), "words": ("boba", "bubble tea", "milk tea")},
    "ice_cream": {"cats": ("catering.ice_cream", "catering.cafe.ice_cream", "catering.cafe.frozen_yogurt"),
                  "amenity": ("ice_cream",), "cuisine": ("ice_cream", "frozen_yogurt", "gelato"), "words": ("gelato", "creamery")},
    "bakery": {"cats": ("commercial.food_and_drink.bakery",), "shop": ("bakery", "pastry"), "cuisine": ("bakery",)},
    "cafe": {"cats": ("catering.cafe",), "amenity": ("cafe",)},
    "bar": {"cats": ("catering.bar", "catering.pub", "catering.biergarten"), "amenity": ("bar", "pub", "biergarten")},
}


def companion_supported(comp: Companion) -> bool:
    return comp.category in COMPANION_RULES


def is_companion(comp: Companion, place: Place) -> bool:
    rule = COMPANION_RULES.get(comp.category)
    if rule is None:
        return False
    t = place.tags
    return (
        any(c.startswith(rule.get("cats", ())) for c in place.categories)
        or t.get("amenity") in rule.get("amenity", ())
        or t.get("shop") in rule.get("shop", ())
        or t.get("leisure") in rule.get("leisure", ())
        or bool(set(place.cuisines) & set(rule.get("cuisine", ())))
        or any(w in place.name.lower() for w in rule.get("words", ()))
    )
