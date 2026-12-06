from django.contrib.gis.db.models.functions import Distance
from django.contrib.gis.geos import Point
from django.contrib.gis.measure import D
from django.db.models import OuterRef, Prefetch, Subquery, Value
from django.db.models.functions import Coalesce

from apps.emergencies.models import EmergencyType
from apps.hospitals.models import BedAvailability, Hospital, HospitalFacility


def suitable_hospitals(
    emergency_type: EmergencyType,
    point: Point,
    *,
    radius_km: int = 25,
    limit: int = 20,
) -> tuple[list[Hospital], bool]:
    """Find suitable hospitals matching required facilities, with partial fallback."""
    required_codes = set(emergency_type.required_facilities.values_list("code", flat=True))
    preferred_spec_ids = set(emergency_type.preferred_specialties.values_list("id", flat=True))
    radius = min(max(int(radius_km), 1), 100)

    icu_sq = BedAvailability.objects.filter(
        hospital_id=OuterRef("pk"),
        bed_type=BedAvailability.BedType.ICU,
    ).values("available")[:1]

    candidates = list(
        Hospital.objects.filter(
            is_active=True,
            is_verified=True,
            has_emergency_dept=True,
            location__dwithin=(point, D(km=radius)),
        )
        .select_related("district")
        .annotate(
            distance=Distance("location", point),
            icu_beds_available=Coalesce(Subquery(icu_sq), Value(0)),
        )
        .prefetch_related(
            "specialties",
            Prefetch(
                "facilities",
                queryset=HospitalFacility.objects.select_related("facility").filter(
                    is_available=True
                ),
                to_attr="available_facilities_list",
            ),
        )
        .order_by("distance")[:100]
    )

    full_matches: list[Hospital] = []
    partial_matches: list[Hospital] = []

    for hosp in candidates:
        avail_codes = {hf.facility.code for hf in hosp.available_facilities_list}
        matched = sorted(required_codes & avail_codes)
        missing = sorted(required_codes - avail_codes)
        hosp.matched_facilities = matched
        hosp.missing_facilities = missing

        hosp_spec_ids = {s.id for s in hosp.specialties.all()}
        spec_bonus = 0 if (preferred_spec_ids & hosp_spec_ids) else 1
        dist_val = float(hosp.distance.km) if getattr(hosp, "distance", None) else 999.0
        hosp._rank_key = (len(missing), round(dist_val, 1), spec_bonus)

        if not missing:
            full_matches.append(hosp)
        else:
            partial_matches.append(hosp)

    if full_matches:
        full_matches.sort(key=lambda h: (round(float(h.distance.km), 1), h._rank_key[2]))
        return full_matches[:limit], False

    partial_matches.sort(key=lambda h: h._rank_key)
    return partial_matches[:limit], True
