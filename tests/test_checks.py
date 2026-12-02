"""Unit tests for the deterministic parts of find_restaurants (no network)."""

from datetime import datetime

from geo_agent.search.checks import Place, check_constraint, is_companion, is_open, parse_opening_hours, specific_cuisine_verdict
from geo_agent.search.find import choose_geocode
from geo_agent.geo.geoapify import cell_rect, cells_for_bbox
from geo_agent.spec import Companion, Constraint, Provenance

P = Provenance(source="stated")


def place(name="X", cuisine="", amenity="restaurant", cats=(), **tags):
    return Place.from_geoapify({
        "place_id": name, "name": name, "lat": 37.6, "lon": -122.39, "categories": list(cats),
        "datasource": {"raw": {"name": name, "amenity": amenity, "cuisine": cuisine, **tags}},
    })


# ---------- opening hours ----------

MON_NOON = datetime(2026, 11, 23, 12, 0)   # a Monday
SAT_1AM = datetime(2026, 11, 28, 1, 0)     # a Saturday


def test_opening_hours_simple_and_overrides():
    oh = "Mo-Sa 08:30-18:00; Su 09:00-17:30"
    assert is_open(oh, MON_NOON) is True
    assert is_open(oh, datetime(2026, 11, 23, 19, 0)) is False


def test_opening_hours_comma_separated_rules_and_split_times():
    oh = "Mo-Fr 11:00-14:30,17:00-21:00, Sa-Su 12:00-22:00"
    assert is_open(oh, MON_NOON) is True
    assert is_open(oh, datetime(2026, 11, 23, 15, 0)) is False
    assert is_open(oh, datetime(2026, 11, 29, 21, 30)) is True   # Sunday


def test_opening_hours_past_midnight():
    assert is_open("Fr 18:00-02:00", SAT_1AM) is True


def test_opening_hours_unknown_forms():
    assert is_open(None, MON_NOON) is None
    assert parse_opening_hours("Jan-Mar Mo 10:00-12:00") is None
    assert is_open("24/7", SAT_1AM) is True


# ---------- constraints ----------

def test_spice_mild_rejects_spicy_names_only():
    mild = Constraint(key="spice", value="mild", strength="hard", text="no spicy", provenance=P)
    assert check_constraint(mild, place("Easterly Hunan Cuisine", "chinese"))[0] == "unlikely"
    assert check_constraint(mild, place("Royal Feast", "chinese"))[0] == "unknown"


def test_diet_uses_tags_and_unknown_otherwise():
    veg = Constraint(key="diet", value="vegetarian", strength="hard", text="vegetarian", provenance=P)
    assert check_constraint(veg, place(**{"diet:vegetarian": "yes"}))[0] == "pass"
    assert check_constraint(veg, place(**{"diet:vegetarian": "no"}))[0] == "fail"
    assert check_constraint(veg, place())[0] == "unknown"


def test_price_is_unknown_with_osm():
    price = Constraint(key="price_max", value=2, strength="soft", text="not pricey", provenance=P)
    assert check_constraint(price, place())[0] == "unknown"


# ---------- cuisine and companions ----------

def test_specific_cuisine_from_name():
    assert specific_cuisine_verdict(place("Laka Spicy", "chinese"), "sichuan")[0] == "likely"
    assert specific_cuisine_verdict(place("Lai Lai", "chinese"), "sichuan")[0] == "unknown"


def test_companion_matching():
    dessert = Companion(category="dessert", provenance=P)
    boba = Companion(category="bubble_tea", provenance=P)
    assert is_companion(dessert, place("Scoops", amenity="ice_cream"))
    assert is_companion(boba, place("Boba Guys", amenity="cafe"))
    assert not is_companion(dessert, place("Lai Lai", "chinese"))


# ---------- geocoding and cells ----------

def test_choose_geocode_prefers_landmark_over_city():
    results = [
        {"formatted": "Millbrae, CA", "result_type": "city", "city": "Millbrae", "rank": {"confidence": 0.25}},
        {"formatted": "Millbrae station", "result_type": "amenity", "name": "Millbrae", "rank": {"confidence": 0}},
    ]
    assert choose_geocode("Millbrae Caltrain Station", results)["result_type"] == "amenity"
    assert choose_geocode("Millbrae", results)["result_type"] == "city"


def test_cells_cover_bbox():
    cells = cells_for_bbox(-122.3952, 37.5930, -122.3776, 37.6066)
    assert len(cells) == 6
    x1, y1, x2, y2 = cell_rect("3759:-12240")
    assert (x1, y1, x2, y2) == (-122.4, 37.59, -122.39, 37.6)
