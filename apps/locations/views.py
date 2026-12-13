from django.contrib.gis.db.models.functions import Distance
from django.core.cache import cache
from django.utils.translation import get_language
from drf_spectacular.utils import extend_schema
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.geo import parse_location_query
from apps.core.maps import reverse_geocode
from apps.locations.models import District
from apps.locations.serializers import DistrictSerializer

DISTRICTS_CACHE_KEY_PREFIX = "districts:list"
DISTRICTS_CACHE_TTL = 60 * 60 * 24  # 24 hours


class DistrictListView(APIView):
    """Public list of all 14 Kerala districts, sorted by nearest location when lat/lng provided."""

    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_scope = "anon"

    @extend_schema(
        tags=["Master Data"],
        summary="List Kerala districts",
        responses={200: DistrictSerializer(many=True)},
    )
    def get(self, request):
        point = parse_location_query(request, required=False)
        if point is not None:
            districts = District.objects.annotate(
                distance=Distance("centroid", point)
            ).order_by("distance", "sort_order")
            return Response(DistrictSerializer(districts, many=True).data)

        lang = (get_language() or "en")[:2]
        cache_key = f"{DISTRICTS_CACHE_KEY_PREFIX}:{lang}"
        cached = cache.get(cache_key)
        if cached is not None:
            return Response(cached)

        districts = District.objects.all()
        data = DistrictSerializer(districts, many=True).data
        cache.set(cache_key, data, timeout=DISTRICTS_CACHE_TTL)
        return Response(data)


class ReverseGeocodeView(APIView):
    """Public reverse geocode for coordinates with Google/Nominatim + district fallback."""

    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_scope = "anon"

    @extend_schema(tags=["Master Data"], summary="Reverse geocode lat/lng")
    def get(self, request):
        point = parse_location_query(request, required=True)
        return Response(reverse_geocode(point.y, point.x))
