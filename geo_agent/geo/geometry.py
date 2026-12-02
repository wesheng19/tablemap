"""Small geometry helpers (lon/lat degrees, distances in meters)."""

import math

from shapely.geometry import Polygon

EARTH_M = 6_371_000
M_PER_DEG_LAT = 111_320

# Straight-line meters covered per minute, for radius fallbacks and travel scoring.
SPEED_M_PER_MIN = {"walk": 80, "bicycle": 250, "drive": 500}


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_M * math.asin(math.sqrt(a))


def deg_offsets(lat: float, meters: float) -> tuple[float, float]:
    """(dlon, dlat) in degrees for `meters` at latitude `lat`."""
    dlat = meters / M_PER_DEG_LAT
    dlon = meters / (M_PER_DEG_LAT * math.cos(math.radians(lat)))
    return dlon, dlat


def circle(lat: float, lon: float, radius_m: float, n: int = 64) -> Polygon:
    dlon, dlat = deg_offsets(lat, radius_m)
    return Polygon(
        [(lon + dlon * math.cos(2 * math.pi * k / n), lat + dlat * math.sin(2 * math.pi * k / n)) for k in range(n)]
    )


def expand_bbox(bounds: tuple[float, float, float, float], meters: float) -> tuple[float, float, float, float]:
    minx, miny, maxx, maxy = bounds
    dlon, dlat = deg_offsets((miny + maxy) / 2, meters)
    return minx - dlon, miny - dlat, maxx + dlon, maxy + dlat
