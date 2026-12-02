"""Offline Geoapify for evals: replays recorded responses, so only the model varies between runs.

The real find_restaurants pipeline runs on top (geocode choice, isochrone, filters, scoring, spice
exclusion), against a snapshot of real data recorded by evals/record.py.

- Geocode: exact query match, else the recorded query with the most word overlap (the model words
  places differently from run to run). No match = an error, as the real API would give no result.
- Isolines: recorded for the anchors and common limits; anything else raises, and find_restaurants
  falls back to a radius (with a warning), like it does when the real API fails.
- Places: a recorded area; cells outside it are empty.
- Route matrix: estimated from straight-line distance (travel_time inputs can't be predicted).
Every miss is counted, so the report shows how often a run left the snapshot.
"""

import gzip
import json
import re
import time
from collections import Counter
from pathlib import Path

from geo_agent.geo.geoapify import DEFAULT_BIAS, Geoapify, GeoapifyError
from geo_agent.geo.geometry import haversine_m

SNAPSHOT = Path(__file__).resolve().parent / "snapshots" / "geo.jsonl.gz"
SPEED_M_PER_S = {"walk": 1.3, "bicycle": 4.0, "drive": 9.0}
STOP = {"ca", "california", "usa", "the", "station", "near", "of", "in", "at"}


class ReplayGeoapify(Geoapify):
    def __init__(self, snapshot: Path = SNAPSHOT):
        super().__init__(api_key="offline", db_path=Path(":memory:"))
        self.misses: Counter = Counter()
        now = time.time()
        with self.lock, self.db, gzip.open(snapshot, "rt") as f:
            for line in f:
                row = json.loads(line)
                if row["t"] == "kv":
                    self.db.execute("INSERT OR REPLACE INTO kv VALUES (?, ?, ?)", (row["key"], row["value"], now))
                elif row["t"] == "cell":
                    self.db.execute("INSERT OR REPLACE INTO cells VALUES (?, ?)", (row["cell"], now))
                elif row["t"] == "place":
                    self.db.execute("INSERT OR REPLACE INTO places VALUES (?, ?, ?, ?, ?)",
                                    (row["place_id"], row["cell"], row["lat"], row["lon"], row["props"]))
        self._geocode_keys = [k for (k,) in self.db.execute("SELECT key FROM kv WHERE key LIKE 'geocode:%'")]

    # no network, ever
    def _request(self, method, path, params=None, json=None):
        self.misses[path] += 1
        raise GeoapifyError(f"{path}: not in the eval snapshot")

    def _cached(self, key, ttl, fetch):
        with self.lock:
            row = self.db.execute("SELECT value FROM kv WHERE key = ?", (key,)).fetchone()
        return json.loads(row[0]) if row else fetch()

    def _fetch_cell(self, cell):
        self.misses["cell outside snapshot"] += 1

    def geocode(self, text, bias=DEFAULT_BIAS, limit=5):
        try:
            return super().geocode(text, bias, limit)
        except GeoapifyError:
            pass
        want = _words(text)
        best, score = None, 0.0
        for key in self._geocode_keys:
            have = _words(key.split(":")[1])
            s = len(want & have) / max(1, len(want | have))
            if s > score:
                best, score = key, s
        if best and score >= 0.5:
            self.misses["geocode (fuzzy match)"] += 1
            with self.lock:
                return json.loads(self.db.execute("SELECT value FROM kv WHERE key = ?", (best,)).fetchone()[0])
        self.misses["geocode (no match)"] += 1
        return []

    def route_matrix(self, sources, targets, mode):
        self.misses["route matrix (estimated)"] += 1
        v = SPEED_M_PER_S.get(mode, 1.3)
        return [[{"distance": 1.3 * haversine_m(a, b, c, d), "time": 1.3 * haversine_m(a, b, c, d) / v}
                 for (c, d) in targets] for (a, b) in sources]


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in STOP}


def export_snapshot(geo: Geoapify, path: Path = SNAPSHOT) -> dict:
    """Write everything in a (recording) Geoapify cache to a snapshot file."""
    counts = Counter()
    with geo.lock, gzip.open(path, "wt") as f:
        for key, value, _ in geo.db.execute("SELECT key, value, fetched_at FROM kv"):
            f.write(json.dumps({"t": "kv", "key": key, "value": value}) + "\n")
            counts["kv"] += 1
        for (cell,) in geo.db.execute("SELECT cell FROM cells"):
            f.write(json.dumps({"t": "cell", "cell": cell}) + "\n")
            counts["cells"] += 1
        for pid, cell, lat, lon, props in geo.db.execute("SELECT place_id, cell, lat, lon, props FROM places"):
            f.write(json.dumps({"t": "place", "place_id": pid, "cell": cell, "lat": lat, "lon": lon, "props": props}) + "\n")
            counts["places"] += 1
    return dict(counts)
