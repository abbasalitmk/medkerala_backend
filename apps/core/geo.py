import math

from django.conf import settings
from django.contrib.gis.geos import Point
from rest_framework import status

from apps.core.exceptions import DomainError

KERALA_LAT_MIN = 8.0
KERALA_LAT_MAX = 13.0
KERALA_LNG_MIN = 74.5
KERALA_LNG_MAX = 77.6


def validate_kerala_bounds(lat: float, lng: float) -> None:
    """Validate coordinates lie within Kerala service bounds when enabled."""
    if not (-90.0 <= lat <= 90.0 and -180.0 <= lng <= 180.0):
        raise DomainError(
            "VALIDATION_ERROR",
            "Invalid coordinates.",
            status.HTTP_400_BAD_REQUEST,
            {"location": ["Latitude must be in [-90, 90] and longitude in [-180, 180]."]},
        )

    if getattr(settings, "ENFORCE_KERALA_BOUNDS", True):
        in_lat = KERALA_LAT_MIN <= lat <= KERALA_LAT_MAX
        in_lng = KERALA_LNG_MIN <= lng <= KERALA_LNG_MAX
        if not (in_lat and in_lng):
            raise DomainError(
                "VALIDATION_ERROR",
                "Location is outside Kerala service bounds.",
                status.HTTP_400_BAD_REQUEST,
                {
                    "location": [
                        "Coordinates must be within Kerala service bounds "
                        f"(lat {KERALA_LAT_MIN}-{KERALA_LAT_MAX}, "
                        f"lng {KERALA_LNG_MIN}-{KERALA_LNG_MAX})."
                    ]
                },
            )


def point_from_latlng(lat: float, lng: float, *, check_bounds: bool = True) -> Point:
    """Create a WGS84 Point(lng, lat) from latitude and longitude."""
    lat_f = float(lat)
    lng_f = float(lng)
    if check_bounds:
        validate_kerala_bounds(lat_f, lng_f)
    return Point(x=lng_f, y=lat_f, srid=4326)


def latlng_dict(point: Point | None) -> dict[str, float] | None:
    """Convert a GEOS Point to {'lat': ..., 'lng': ...} dict."""
    if point is None:
        return None
    return {
        "lat": round(float(point.y), 6),
        "lng": round(float(point.x), 6),
    }


def parse_location_query(request, *, required: bool = False) -> Point | None:
    """Parse lat/lng query parameters from a DRF or Django request."""
    params = getattr(request, "query_params", request.GET)
    raw_lat = params.get("lat")
    raw_lng = params.get("lng")

    if raw_lat in (None, "") and raw_lng in (None, ""):
        if required:
            raise DomainError(
                "VALIDATION_ERROR",
                "Location coordinates are required.",
                status.HTTP_400_BAD_REQUEST,
                {"location": ["Both lat and lng query parameters are required."]},
            )
        return None

    if raw_lat in (None, "") or raw_lng in (None, ""):
        raise DomainError(
            "VALIDATION_ERROR",
            "Both lat and lng must be provided together.",
            status.HTTP_400_BAD_REQUEST,
            {"location": ["Provide both lat and lng query parameters."]},
        )

    try:
        lat = float(raw_lat)
        lng = float(raw_lng)
    except (TypeError, ValueError) as exc:
        raise DomainError(
            "VALIDATION_ERROR",
            "Invalid lat/lng query parameters.",
            status.HTTP_400_BAD_REQUEST,
            {"location": ["lat and lng must be valid numbers."]},
        ) from exc

    return point_from_latlng(lat, lng)


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Return great-circle distance in kilometres between two coordinates."""
    earth_radius_km = 6371.0
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lng2 - lng1)

    a = math.sin(d_phi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    return earth_radius_km * c


def distance_band(km: float | None) -> str:
    """Map an exact distance in km to a privacy-safe distance band."""
    if km is None:
        return "unknown"
    if km < 1.0:
        return "< 1 km"
    if km < 3.0:
        return "1-3 km"
    if km < 5.0:
        return "3-5 km"
    if km < 10.0:
        return "5-10 km"
    if km < 25.0:
        return "10-25 km"
    return "25+ km"
