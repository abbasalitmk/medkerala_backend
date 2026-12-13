from django.contrib.gis.db.models.functions import Distance
from django.contrib.gis.geos import Point
from django.contrib.gis.measure import D
from django.db.models import Case, Exists, IntegerField, OuterRef, QuerySet, Subquery, Value, When
from django.utils import timezone

from apps.accounts.models import Device
from apps.donors.compatibility import compatible_donor_groups, compatible_recipient_groups
from apps.donors.models import BloodRequest, DonorProfile, DonorResponse


def find_matching_donors(
    blood_request: BloodRequest,
    radius_km: int,
    limit: int = 50,
) -> QuerySet[DonorProfile]:
    """Find eligible available donors with active devices within radius_km."""
    today = timezone.localdate()
    compat_groups = compatible_donor_groups(blood_request.blood_group, blood_request.component)

    active_device_exists = Exists(
        Device.objects.filter(user_id=OuterRef("user_id"), is_active=True)
    )

    return (
        DonorProfile.objects.filter(
            is_available=True,
            consent_given_at__isnull=False,
            user__is_active=True,
            user__deleted_at__isnull=True,
            blood_group__in=compat_groups,
            next_eligible_date__lte=today,
            location__isnull=False,
            location__dwithin=(blood_request.location, D(km=radius_km)),
        )
        .exclude(user_id=blood_request.requester_id)
        .filter(active_device_exists)
        .select_related("user", "user__notification_preference")
        .annotate(
            is_exact_match=Case(
                When(blood_group=blood_request.blood_group, then=Value(0)),
                default=Value(1),
                output_field=IntegerField(),
            ),
            distance=Distance("location", blood_request.location),
        )
        .order_by("is_exact_match", "distance")[:limit]
    )


def search_public_donors(
    blood_group: str | None,
    point: Point | None,
    radius_km: int | None = None,
) -> QuerySet[DonorProfile]:
    """Privacy-safe donor search returning all matching eligible donors sorted by location."""
    today = timezone.localdate()
    qs = DonorProfile.objects.filter(
        is_available=True,
        consent_given_at__isnull=False,
        user__is_active=True,
        user__deleted_at__isnull=True,
        next_eligible_date__lte=today,
        location__isnull=False,
    ).select_related("user")

    if blood_group:
        qs = qs.filter(blood_group=blood_group)

    if point is not None:
        qs = qs.annotate(distance=Distance("location", point)).order_by("distance")
    else:
        qs = qs.order_by("-updated_at")
    return qs


def nearby_blood_requests_for_donor(
    donor: DonorProfile,
    point: Point,
    radius_km: int | None = None,
) -> QuerySet[BloodRequest]:
    """Return all open compatible requests sorted nearest-first by location."""
    compat_recipients = compatible_recipient_groups(donor.blood_group)
    my_resp_sq = DonorResponse.objects.filter(
        blood_request_id=OuterRef("pk"),
        donor=donor,
    ).values("status")[:1]

    return (
        BloodRequest.objects.filter(
            status__in=BloodRequest.OPEN_STATUSES,
            expires_at__gt=timezone.now(),
            blood_group__in=compat_recipients,
        )
        .exclude(requester_id=donor.user_id)
        .select_related("hospital", "district")
        .annotate(
            distance=Distance("location", point),
            my_response=Subquery(my_resp_sq),
        )
        .order_by("distance", "-created_at")
    )
