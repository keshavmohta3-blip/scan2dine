import math

EARTH_M = 6_371_000
MAX_GPS_SLACK_M = 100  # indoors a phone is often 20-50 m off; never forgive more than this


def distance_m(lat1, lon1, lat2, lon2):
    """Straight-line distance over the ground in metres (haversine)."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    return 2 * EARTH_M * math.asin(math.sqrt(a))


def read_point(payload):
    """(lat, lon, accuracy_m) from the browser's JSON, or None if it is missing or not a real place."""
    try:
        lat, lon = float(payload.get("lat")), float(payload.get("lng"))
        accuracy = float(payload.get("accuracy") or 0)
    except (TypeError, ValueError):
        return None
    if not (math.isfinite(lat) and math.isfinite(lon) and math.isfinite(accuracy)):
        return None
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None
    return lat, lon, max(0.0, accuracy)
