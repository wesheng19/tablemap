"""Build step 1: data probe.

Checks what the free Geoapify (OpenStreetMap) data can support before we fix the spec:
geocode an anchor, get a walking isochrone, fetch all food places in it, report tag coverage.

Usage: uv run scripts/probe_geoapify.py ["Millbrae Caltrain Station, Millbrae, CA"] [minutes]
Raw responses are saved to scripts/out/ (gitignored).
"""

import json
import os
import sys
from collections import Counter
from pathlib import Path

import httpx
from dotenv import load_dotenv
from shapely.geometry import Point, shape

load_dotenv()
KEY = os.environ["GEOAPIFY_API_KEY"]
BASE = "https://api.geoapify.com"
OUT = Path(__file__).parent / "out"
OUT.mkdir(exist_ok=True)

COMPANION_HINTS = ("ice_cream", "dessert", "bubble_tea", "bakery", "confectionery", "pastry", "tea", "frozen_yogurt", "donut")


def get(path: str, params: dict, save_as: str) -> dict:
    """GET a Geoapify endpoint. Never prints the URL (it contains the key)."""
    r = httpx.get(f"{BASE}{path}", params={**params, "apiKey": KEY}, timeout=30)
    if r.status_code != 200:
        sys.exit(f"{path} failed: HTTP {r.status_code}: {r.text[:300]}")
    data = r.json()
    (OUT / save_as).write_text(json.dumps(data, indent=2))
    return data


def pct(n: int, total: int) -> str:
    return f"{n}/{total} ({100 * n / total:.0f}%)" if total else "0/0"


def main() -> None:
    anchor = sys.argv[1] if len(sys.argv) > 1 else "Millbrae Caltrain Station, Millbrae, CA"
    minutes = int(sys.argv[2]) if len(sys.argv) > 2 else 15

    # 1. Geocode (or take "lat,lon" directly)
    try:
        lat, lon = (float(x) for x in anchor.split(","))
        print(f"\n== Anchor given as coordinates: {lat},{lon}")
    except ValueError:
        geo = get("/v1/geocode/search", {"text": anchor, "filter": "countrycode:us", "format": "json", "limit": 3}, "geocode.json")
        print(f"\n== Geocode: {anchor!r}")
        for res in geo.get("results", []):
            print(f"  {res.get('formatted')}  [{res.get('result_type')}]  {res['lat']:.5f},{res['lon']:.5f}  conf={res.get('rank', {}).get('confidence')}")
        top = geo["results"][0]
        lat, lon = top["lat"], top["lon"]

    # 2. Walking isochrone
    iso = get("/v1/isoline", {"lat": lat, "lon": lon, "type": "time", "mode": "walk", "range": minutes * 60}, "isoline.json")
    poly = shape(iso["features"][0]["geometry"])
    minx, miny, maxx, maxy = poly.bounds
    print(f"\n== Isochrone: {minutes}-min walk")
    print(f"  geometry={poly.geom_type}  area≈{poly.area * 111_000 * 88_000 / 1e6:.2f} km²  bbox=({minx:.4f},{miny:.4f})–({maxx:.4f},{maxy:.4f})")

    # 3. All food places in the isochrone's bounding box (one request, like the area cache would do)
    places = get(
        "/v2/places",
        {"categories": "catering,commercial.food_and_drink", "filter": f"rect:{minx},{miny},{maxx},{maxy}", "limit": 500},
        "places.json",
    )
    feats = places.get("features", [])
    inside = [f for f in feats if poly.contains(Point(f["geometry"]["coordinates"][:2]))]
    print(f"\n== Places: {len(feats)} in bbox (limit 500{' — HIT, needs paging' if len(feats) >= 500 else ''}), {len(inside)} inside the isochrone")

    cats = Counter(c for f in inside for c in f["properties"].get("categories", []) if c.count(".") >= 1)
    print("  top categories:")
    for c, n in cats.most_common(25):
        print(f"    {n:4d}  {c}")

    raws = [f["properties"].get("datasource", {}).get("raw", {}) for f in inside]
    n = len(inside)
    restaurants = [(f, r) for f, r in zip(inside, raws) if r.get("amenity") in ("restaurant", "fast_food")]
    nr = len(restaurants)
    print(f"\n== OSM tag coverage (restaurants + fast food: {nr})")
    print(f"  name:           {pct(sum(1 for _, r in restaurants if r.get('name')), nr)}")
    print(f"  cuisine:        {pct(sum(1 for _, r in restaurants if r.get('cuisine')), nr)}")
    print(f"  opening_hours:  {pct(sum(1 for _, r in restaurants if r.get('opening_hours')), nr)}")
    print(f"  any diet:*:     {pct(sum(1 for _, r in restaurants if any(k.startswith('diet:') for k in r)), nr)}")
    print(f"  price-ish tags: {pct(sum(1 for _, r in restaurants if any(k in r for k in ('price', 'price_range', 'charge', 'price:range'))), nr)}")
    print(f"  website/phone:  {pct(sum(1 for _, r in restaurants if r.get('website') or r.get('phone') or r.get('contact:phone')), nr)}")

    cuisines = Counter(c.strip() for _, r in restaurants for c in r.get("cuisine", "").split(";") if c.strip())
    print("  cuisine values:")
    for c, k in cuisines.most_common(30):
        print(f"    {k:4d}  {c}")

    print("\n== Chinese / Sichuan check (cuisine tag or name)")
    for f, r in restaurants:
        name = r.get("name", "")
        cu = r.get("cuisine", "")
        blob = f"{name} {cu}".lower()
        if any(w in blob for w in ("chinese", "sichuan", "szechuan", "hunan", "dumpling", "noodle", "dim sum", "cantonese", "taiwanese")):
            print(f"    {name!r:45}  cuisine={cu!r}")

    print("\n== Companion candidates (dessert / boba / bakery / ice cream)")
    comp = Counter()
    for r in raws:
        tags = " ".join(str(r.get(k, "")) for k in ("amenity", "shop", "cuisine")).lower()
        for h in COMPANION_HINTS:
            if h in tags:
                comp[h] += 1
    for h, k in comp.most_common():
        print(f"    {k:4d}  {h}")
    print(f"  places with any companion hint: {sum(1 for r in raws if any(h in ' '.join(str(r.get(k, '')) for k in ('amenity', 'shop', 'cuisine')).lower() for h in COMPANION_HINTS))}/{n}")

    print("\n== Example raw tags (first restaurant)")
    if restaurants:
        print(json.dumps(restaurants[0][1], indent=2)[:1200])


if __name__ == "__main__":
    main()
