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


def _extract_google_address(first: dict, fallback_address: str, fallback_locality: str) -> dict:
    address = first.get("formatted_address") or fallback_address
    road = ""
    sublocality = ""
    locality = fallback_locality
    pincode = ""
    state = "Kerala"

    for comp in first.get("address_components", []):
        types = set(comp.get("types") or [])
        name = comp.get("long_name") or ""
        if "route" in types and not road:
            road = name
        elif (
            "sublocality_level_1" in types or "sublocality" in types or "neighborhood" in types
        ) and not sublocality:
            sublocality = name
        elif "locality" in types:
            locality = name
        elif "postal_code" in types and not pincode:
            pincode = name
        elif "administrative_area_level_1" in types and name:
            state = name

    return {
        "address": address,
        "road": road,
        "sublocality": sublocality,
        "locality": locality,
        "pincode": pincode,
        "state": state,
    }


def _extract_nominatim_address(data: dict, fallback_address: str, fallback_locality: str) -> dict:
    addr = data.get("address") or {}
    road = addr.get("road") or addr.get("pedestrian") or addr.get("residential") or ""
    sublocality = (
        addr.get("suburb")
        or addr.get("neighbourhood")
        or addr.get("quarter")
        or addr.get("village")
        or addr.get("hamlet")
        or ""
    )
    locality = (
        addr.get("city")
        or addr.get("town")
        or addr.get("municipality")
        or addr.get("county")
        or addr.get("state_district")
        or fallback_locality
    )
    pincode = addr.get("postcode") or ""
    state = addr.get("state") or "Kerala"

    parts = [p for p in [road, sublocality, locality, state, pincode] if p]
    deduped: list[str] = []
    for p in parts:
        if not any(p.lower() == existing.lower() for existing in deduped):
            deduped.append(p)
    address = ", ".join(deduped) if deduped else (data.get("display_name") or fallback_address)

    return {
        "address": address,
        "road": road,
        "sublocality": sublocality,
        "locality": locality,
        "pincode": pincode,
        "state": state,
    }


def reverse_geocode(lat: float, lng: float) -> dict:
    """Reverse geocode via Google/Nominatim (cached 24h) with district fallback."""
    from apps.locations.models import District
    from apps.locations.serializers import DistrictMiniSerializer

    cache_key = f"rgeo:v2:{round(lat, 4)}:{round(lng, 4)}"
    cached = cache.get(cache_key)
    if cached is not None:
        return cached

    pt = Point(x=lng, y=lat, srid=4326)
    nearest_district = (
        District.objects.annotate(dist=Distance("centroid", pt)).order_by("dist").first()
    )
    district_name = nearest_district.name_en if nearest_district else ""
    fallback_address = f"{district_name}, Kerala" if district_name else f"{lat:.4f}, {lng:.4f}"
    details = {
        "address": fallback_address,
        "road": "",
        "sublocality": "",
        "locality": district_name,
        "pincode": "",
        "state": "Kerala",
    }

    resolved = False
    api_key = getattr(settings, "GOOGLE_MAPS_SERVER_KEY", "")
    if api_key:
        try:
            resp = httpx.get(
                "https://maps.googleapis.com/maps/api/geocode/json",
                params={"latlng": f"{lat},{lng}", "key": api_key},
                timeout=2.5,
            )
            resp.raise_for_status()
            results = resp.json().get("results") or []
            if results:
                details = _extract_google_address(results[0], fallback_address, district_name)
                resolved = True
        except Exception as exc:
            logger.warning("Google reverse geocode failed; trying fallback: %s", exc)

    if not resolved:
        try:
            resp = httpx.get(
                "https://nominatim.openstreetmap.org/reverse",
                params={
                    "format": "jsonv2",
                    "lat": f"{lat:.6f}",
                    "lon": f"{lng:.6f}",
                    "addressdetails": 1,
                    "accept-language": "en",
                },
                headers={"User-Agent": "MedKerala/1.0 (https://medkerala.abbasali.cloud)"},
                timeout=2.5,
            )
            resp.raise_for_status()
            body = resp.json()
            if isinstance(body, dict) and (body.get("address") or body.get("display_name")):
                details = _extract_nominatim_address(body, fallback_address, district_name)
        except Exception as exc:
            logger.warning("Nominatim reverse geocode failed; using district fallback: %s", exc)

    short_parts = [
        p
        for p in [details["sublocality"] or details["road"], details["locality"] or district_name]
        if p
    ]
    short_deduped: list[str] = []
    for p in short_parts:
        if not any(p.lower() == existing.lower() for existing in short_deduped):
            short_deduped.append(p)
    short_address = ", ".join(short_deduped) if short_deduped else details["address"]

    payload = {
        "address": details["address"],
        "short_address": short_address,
        "road": details["road"],
        "sublocality": details["sublocality"],
        "locality": details["locality"] or district_name,
        "pincode": details["pincode"],
        "state": details["state"],
        "district": DistrictMiniSerializer(nearest_district).data if nearest_district else None,
        "lat": round(lat, 6),
        "lng": round(lng, 6),
    }
    cache.set(cache_key, payload, timeout=GEOCODE_CACHE_TTL)
    return payload
