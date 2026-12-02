"""Record the Geoapify snapshot the evals replay (real API calls, run once; re-run to refresh data).

For each area: several phrasings of the anchor (the model words them differently), isochrones for
common limits, and all food places in a box around it. Plus reverse geocodes for the locations
cases share as "current location".

Usage: uv run python -m evals.record
"""

import tempfile
from pathlib import Path

from geo_agent.geo.geoapify import Geoapify
from geo_agent.geo.geometry import deg_offsets
from geo_agent.search.find import choose_geocode

from .replay import SNAPSHOT, export_snapshot

AREAS = {
    "Millbrae Caltrain": ["Millbrae Caltrain", "Millbrae Caltrain Station", "Millbrae Caltrain, Millbrae, CA",
                          "Millbrae Caltrain Station, Millbrae, CA", "Millbrae station", "Millbrae BART"],
    "Burlingame Caltrain": ["Burlingame Caltrain", "Burlingame Caltrain Station", "Burlingame Caltrain, Burlingame, CA",
                            "Burlingame Caltrain Station, Burlingame, CA", "Burlingame Avenue, Burlingame, CA"],
    "Hillsdale": ["Hillsdale", "Hillsdale Shopping Center", "Hillsdale Shopping Center, San Mateo, CA",
                  "Hillsdale Caltrain", "Hillsdale Caltrain Station", "Hillsdale, San Mateo, CA"],
}
LOCATIONS = [(37.6003, -122.3867)]   # "current location" used by cases (Millbrae Caltrain)
ISOLINES = [("walk", m) for m in (5, 8, 10, 15)] + [("drive", m) for m in (5, 10, 15)] + [("bicycle", m) for m in (10, 15)]
BOX_M = 2500


def main() -> None:
    tmp = Path(tempfile.mkdtemp()) / "record.sqlite"
    geo = Geoapify(db_path=tmp)
    points = list(LOCATIONS)
    for area, queries in AREAS.items():
        for q in queries:
            results = geo.geocode(q)
            best = choose_geocode(q, results)
            if best:
                points.append((best["lat"], best["lon"]))
                print(f"{q!r:48} -> {best.get('formatted')} [{best.get('result_type')}]")
    points = sorted(set((round(a, 6), round(b, 6)) for a, b in points))
    print(f"\n{len(points)} distinct anchor points")
    for lat, lon in points:
        for mode, minutes in ISOLINES:
            try:
                geo.isoline(lat, lon, mode, "time", minutes * 60)
            except Exception as e:  # noqa: BLE001
                print(f"  isoline {mode} {minutes} at {lat},{lon}: {e}")
        dlon, dlat = deg_offsets(lat, BOX_M)
        geo.places_in_bbox(lon - dlon, lat - dlat, lon + dlon, lat + dlat)
    for lat, lon in LOCATIONS:
        geo.reverse_geocode(lat, lon)
    print(f"\nAPI calls: {geo.calls}")
    print("snapshot:", export_snapshot(geo, SNAPSHOT), "->", SNAPSHOT)


if __name__ == "__main__":
    main()
