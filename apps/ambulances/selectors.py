from datetime import timedelta

from django.contrib.gis.db.models.functions import Distance
from django.contrib.gis.geos import Point
from django.contrib.gis.measure import D
from django.db.models import Exists, OuterRef, QuerySet
from django.utils import timezone

from apps.ambulances.models import Ambulance, AmbulanceTrip, TripOffer

FRESH_LOCATION_SECONDS = 120


def find_nearby_ambulances(
    point: Point,
    *,
    radius_km: int | None = None,
    vehicle_type: str | None = None,
    exclude_with_pending_offer: bool = False,
    exclude_ambulance_ids: list | None = None,
    limit: int | None = None,
) -> QuerySet[Ambulance]:
    """Return available, verified, freshly-located ambulances ordered by distance."""
    fresh_cutoff = timezone.now() - timedelta(seconds=FRESH_LOCATION_SECONDS)

    qs = (
        Ambulance.objects.filter(
            status=Ambulance.Status.AVAILABLE,
            is_active=True,
            is_verified=True,
            provider__is_active=True,
            provider__is_verified=True,
            current_location__isnull=False,
            last_location_at__gte=fresh_cutoff,
        )
        .select_related("provider", "driver")
        .annotate(distance=Distance("current_location", point))
    )

    if radius_km is not None:
        radius = min(max(int(radius_km), 1), 100)
        qs = qs.filter(current_location__dwithin=(point, D(km=radius)))

    if vehicle_type and vehicle_type != AmbulanceTrip.VehicleRequestType.ANY:
        qs = qs.filter(vehicle_type=vehicle_type)

    if exclude_with_pending_offer:
        pending_exists = Exists(
            TripOffer.objects.filter(
                ambulance_id=OuterRef("pk"),
                status=TripOffer.Status.PENDING,
                expires_at__gt=timezone.now(),
            )
        )
        qs = qs.exclude(pending_exists)

    if exclude_ambulance_ids:
        qs = qs.exclude(id__in=exclude_ambulance_ids)

    qs = qs.order_by("distance")
    return qs[:limit] if limit is not None else qs
