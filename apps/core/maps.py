import logging
from dataclasses import dataclass

import httpx
from django.conf import settings
from django.contrib.gis.db.models.functions import Distance
from django.contrib.gis.geos import Point
from django.core.cache import cache

from apps.core.geo import haversine_km

logger = logging.getLogger(__name__)

ROUTE_CACHE_TTL = 60
GEOCODE_CACHE_TTL = 60 * 60 * 24
FALLBACK_ROAD_FACTOR = 1.4
FALLBACK_SPEED_KMH = 35.0


@dataclass(frozen=True)
class RouteResult:
    distance_km: float
    duration_s: int
    polyline: str = ""


def _haversine_route(origin: Point, dest: Point) -> RouteResult:
    straight_km = haversine_km(origin.y, origin.x, dest.y, dest.x)
    road_km = round(straight_km * FALLBACK_ROAD_FACTOR, 2)
    duration_s = max(60, int((road_km / FALLBACK_SPEED_KMH) * 3600))
    return RouteResult(distance_km=road_km, duration_s=duration_s, polyline="")


def compute_route(origin: Point, dest: Point) -> RouteResult:
    """Compute driving distance/duration via Google Routes API with haversine fallback."""
    cache_key = (
        f"route:{round(origin.y, 3)}:{round(origin.x, 3)}:{round(dest.y, 3)}:{round(dest.x, 3)}"
    )
    cached = cache.get(cache_key)
    if cached is not None:
        return RouteResult(**cached)

    api_key = getattr(settings, "GOOGLE_MAPS_SERVER_KEY", "")
    if not api_key:
        result = _haversine_route(origin, dest)
        cache.set(cache_key, result.__dict__, timeout=ROUTE_CACHE_TTL)
        return result

    try:
        resp = httpx.post(
            "https://routes.googleapis.com/directions/v2:computeRoutes",
            headers={
                "X-Goog-Api-Key": api_key,
                "X-Goog-FieldMask": (
                    "routes.duration,routes.distanceMeters,routes.polyline.encodedPolyline"
                ),
            },
            json={
                "origin": {
                    "location": {"latLng": {"latitude": origin.y, "longitude": origin.x}},
                },
                "destination": {
                    "location": {"latLng": {"latitude": dest.y, "longitude": dest.x}},
                },
                "travelMode": "DRIVE",
                "routingPreference": "TRAFFIC_AWARE",
            },
            timeout=3.0,
        )
        resp.raise_for_status()
        routes = resp.json().get("routes") or []
        if routes:
            first = routes[0]
            dist_m = float(first.get("distanceMeters", 0))
            raw_dur = str(first.get("duration", "0s")).rstrip("s")
            dur_s = int(float(raw_dur)) if raw_dur else 60
            poly = (first.get("polyline") or {}).get("encodedPolyline", "")
            result = RouteResult(
                distance_km=round(dist_m / 1000.0, 2),
                duration_s=max(60, dur_s),
                polyline=poly,
            )
            cache.set(cache_key, result.__dict__, timeout=ROUTE_CACHE_TTL)
            return result
    except Exception as exc:
        logger.warning("Google Routes API failed; using haversine fallback: %s", exc)

    result = _haversine_route(origin, dest)
    cache.set(cache_key, result.__dict__, timeout=ROUTE_CACHE_TTL)
    return result


def reverse_geocode(lat: float, lng: float) -> dict:
    """Reverse geocode coordinates via Google Geocoding API (cached 24h) + District lookup."""
    from apps.locations.models import District
    from apps.locations.serializers import DistrictMiniSerializer

    cache_key = f"rgeo:{round(lat, 4)}:{round(lng, 4)}"
    cached = cache.get(cache_key)
    if cached is not None:
        return cached

    pt = Point(x=lng, y=lat, srid=4326)
    nearest_district = (
        District.objects.annotate(dist=Distance("centroid", pt)).order_by("dist").first()
    )
    address = f"{lat:.4f}, {lng:.4f}"
    locality = nearest_district.name_en if nearest_district else ""

    api_key = getattr(settings, "GOOGLE_MAPS_SERVER_KEY", "")
    if api_key:
        try:
            resp = httpx.get(
                "https://maps.googleapis.com/maps/api/geocode/json",
                params={"latlng": f"{lat},{lng}", "key": api_key},
                timeout=2.0,
            )
            resp.raise_for_status()
            results = resp.json().get("results") or []
            if results:
                address = results[0].get("formatted_address", address)
                for comp in results[0].get("address_components", []):
                    if "locality" in comp.get("types", []):
                        locality = comp.get("long_name", locality)
                        break
        except Exception as exc:
            logger.warning("Reverse geocode API failed; using fallback: %s", exc)

    payload = {
        "address": address,
        "locality": locality,
        "district": DistrictMiniSerializer(nearest_district).data if nearest_district else None,
    }
    cache.set(cache_key, payload, timeout=GEOCODE_CACHE_TTL)
    return payload
