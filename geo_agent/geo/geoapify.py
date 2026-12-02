"""Geoapify client with a local SQLite cache (DESIGN.md section 1, steps 4a-4c).

- Geocodes and isochrones: cached by key, TTL 30 days.
- Places: cached per grid cell (0.01 deg, about 1.1 x 0.9 km), TTL 7 days. A missing or expired
  cell triggers one request for ALL food categories, so later requests in the same area,
  for any cuisine, cost no calls.

Never put a request URL in an error or log: it contains the API key.
"""

import json
import math
import os
import sqlite3
import threading
import time
from pathlib import Path

import httpx
from dotenv import load_dotenv

load_dotenv()

BASE = "https://api.geoapify.com"
DEFAULT_DB = Path(__file__).resolve().parents[2] / "data" / "cache.sqlite"
PLACE_TTL = 7 * 86400
GEO_TTL = 30 * 86400
CELL_DEG = 0.01
# Note: adding "leisure.park" here makes Geoapify return far fewer places (20 -> 1 in a test cell).
# Parks need their own fetch if we support them.
PLACE_CATEGORIES = "catering,commercial.food_and_drink"
PAGE = 500
# Default geocoding bias: the Bay Area Peninsula (DESIGN.md step 0 scope). Overridden by the user's location.
DEFAULT_BIAS = "proximity:-122.39,37.58"


class GeoapifyError(RuntimeError):
    pass


# ---------- grid cells ----------

def cells_for_bbox(minx: float, miny: float, maxx: float, maxy: float) -> list[str]:
    """Grid cells (as "row:col") covering a lon/lat bounding box."""
    rows = range(math.floor(miny / CELL_DEG), math.floor(maxy / CELL_DEG) + 1)
    cols = range(math.floor(minx / CELL_DEG), math.floor(maxx / CELL_DEG) + 1)
    return [f"{r}:{c}" for r in rows for c in cols]


def cell_rect(cell: str) -> tuple[float, float, float, float]:
    """(lon1, lat1, lon2, lat2) of a cell."""
    r, c = map(int, cell.split(":"))
    return (round(c * CELL_DEG, 6), round(r * CELL_DEG, 6), round((c + 1) * CELL_DEG, 6), round((r + 1) * CELL_DEG, 6))


# ---------- client ----------

class Geoapify:
    def __init__(self, api_key: str | None = None, db_path: Path = DEFAULT_DB, http: httpx.Client | None = None):
        self.key = api_key or os.environ["GEOAPIFY_API_KEY"]
        db_path.parent.mkdir(parents=True, exist_ok=True)
        # one connection shared across threads (web requests, background work), serialized by a lock
        self.db = sqlite3.connect(db_path, check_same_thread=False)
        self.lock = threading.RLock()
        self.db.executescript(
            """
            CREATE TABLE IF NOT EXISTS kv (key TEXT PRIMARY KEY, value TEXT, fetched_at REAL);
            CREATE TABLE IF NOT EXISTS cells (cell TEXT PRIMARY KEY, fetched_at REAL);
            CREATE TABLE IF NOT EXISTS places (place_id TEXT PRIMARY KEY, cell TEXT, lat REAL, lon REAL, props TEXT);
            CREATE INDEX IF NOT EXISTS places_latlon ON places(lat, lon);
            """
        )
        self.http = http or httpx.Client(timeout=30)
        self.calls = 0       # API requests made by this client
        self.cache_hits = 0

    def _get(self, path: str, params: dict) -> dict:
        return self._request("GET", path, params=params)

    def _post(self, path: str, body: dict) -> dict:
        return self._request("POST", path, json=body)

    def _request(self, method: str, path: str, params: dict | None = None, json: dict | None = None) -> dict:
        for attempt in (1, 2):  # one retry on connection errors (seen intermittently)
            try:
                r = self.http.request(method, f"{BASE}{path}", params={**(params or {}), "apiKey": self.key}, json=json)
                break
            except httpx.HTTPError as e:
                if attempt == 2:
                    raise GeoapifyError(f"{path}: {type(e).__name__}") from None
                time.sleep(0.5)
        self.calls += 1
        if r.status_code != 200:
            raise GeoapifyError(f"{path}: HTTP {r.status_code}: {r.text[:200]}")
        return r.json()

    def _cached(self, key: str, ttl: float, fetch):
        with self.lock:
            row = self.db.execute("SELECT value, fetched_at FROM kv WHERE key = ?", (key,)).fetchone()
        if row and time.time() - row[1] < ttl:
            self.cache_hits += 1
            return json.loads(row[0])
        value = fetch()
        with self.lock, self.db:
            self.db.execute("INSERT OR REPLACE INTO kv VALUES (?, ?, ?)", (key, json.dumps(value), time.time()))
        return value

    # 4a
    def geocode(self, text: str, bias: str = DEFAULT_BIAS, limit: int = 5) -> list[dict]:
        key = f"geocode:{text.strip().lower()}:{bias}:{limit}"
        params = {"text": text, "filter": "countrycode:us", "bias": bias, "format": "json", "limit": limit}
        return self._cached(key, GEO_TTL, lambda: self._get("/v1/geocode/search", params).get("results", []))

    # step 2: label the user's current location ("near Millbrae Caltrain")
    def reverse_geocode(self, lat: float, lon: float) -> dict | None:
        key = f"reverse:{lat:.3f}:{lon:.3f}"  # ~100 m: nearby positions share a label
        params = {"lat": lat, "lon": lon, "format": "json"}
        results = self._cached(key, GEO_TTL, lambda: self._get("/v1/geocode/reverse", params).get("results", []))
        return results[0] if results else None

    # 4b
    def isoline(self, lat: float, lon: float, mode: str, kind: str, value: int) -> dict:
        """GeoJSON geometry of the area reachable within `value` seconds (kind="time") or meters (kind="distance")."""
        key = f"isoline:{lat:.4f}:{lon:.4f}:{mode}:{kind}:{value}"

        def fetch():
            data = self._get("/v1/isoline", {"lat": lat, "lon": lon, "mode": mode, "type": kind, "range": value})
            for _ in range(10):  # large isolines can be computed asynchronously: poll by id
                if data.get("features"):
                    return data["features"][0]["geometry"]
                iso_id = (data.get("properties") or {}).get("id")
                if not iso_id:
                    break
                time.sleep(1)
                data = self._get("/v1/isoline", {"id": iso_id})
            raise GeoapifyError("/v1/isoline: no geometry returned")

        return self._cached(key, GEO_TTL, fetch)

    # 4c
    def places_in_bbox(self, minx: float, miny: float, maxx: float, maxy: float) -> list[dict]:
        """All cached food places in the box, fetching missing or expired cells first."""
        with self.lock:
            return self._places_in_bbox(minx, miny, maxx, maxy)

    def _places_in_bbox(self, minx: float, miny: float, maxx: float, maxy: float) -> list[dict]:
        now = time.time()
        for cell in cells_for_bbox(minx, miny, maxx, maxy):
            row = self.db.execute("SELECT fetched_at FROM cells WHERE cell = ?", (cell,)).fetchone()
            if row and now - row[0] < PLACE_TTL:
                self.cache_hits += 1
                continue
            self._fetch_cell(cell)
        rows = self.db.execute(
            "SELECT props FROM places WHERE lat BETWEEN ? AND ? AND lon BETWEEN ? AND ?", (miny, maxy, minx, maxx)
        ).fetchall()
        return [json.loads(r[0]) for r in rows]

    def _fetch_cell(self, cell: str) -> None:
        x1, y1, x2, y2 = cell_rect(cell)
        feats, offset = [], 0
        while True:
            data = self._get(
                "/v2/places",
                {"categories": PLACE_CATEGORIES, "filter": f"rect:{x1},{y1},{x2},{y2}", "limit": PAGE, "offset": offset},
            )
            batch = data.get("features", [])
            feats += batch
            if len(batch) < PAGE:
                break
            offset += PAGE
        with self.db:
            self.db.execute("DELETE FROM places WHERE cell = ?", (cell,))
            for f in feats:
                p = f["properties"]
                self.db.execute(
                    "INSERT OR REPLACE INTO places VALUES (?, ?, ?, ?, ?)",
                    (p["place_id"], cell, p["lat"], p["lon"], json.dumps(p)),
                )
            self.db.execute("INSERT OR REPLACE INTO cells VALUES (?, ?)", (cell, time.time()))

    # long-tail tools
    def route_matrix(self, sources: list[tuple[float, float]], targets: list[tuple[float, float]], mode: str) -> list[list[dict]]:
        """[source][target] -> {distance (m), time (s)} by road/path network."""
        key = "matrix:" + mode + ":" + ";".join(f"{a:.5f},{b:.5f}" for a, b in sources) + "|" + ";".join(f"{a:.5f},{b:.5f}" for a, b in targets)
        body = {"mode": mode, "sources": [{"location": [lon, lat]} for lat, lon in sources],
                "targets": [{"location": [lon, lat]} for lat, lon in targets]}
        return self._cached(key, GEO_TTL, lambda: self._post("/v1/routematrix", body).get("sources_to_targets", []))

    def place(self, place_id: str) -> dict | None:
        """Place properties: from the area cache if we have it, else the Place Details API."""
        with self.lock:
            row = self.db.execute("SELECT props FROM places WHERE place_id = ?", (place_id,)).fetchone()
        if row:
            return json.loads(row[0])
        feats = self._cached(f"place:{place_id}", PLACE_TTL,
                             lambda: self._get("/v2/place-details", {"id": place_id}).get("features", []))
        return feats[0]["properties"] if feats else None
