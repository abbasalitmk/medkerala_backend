from django.contrib.gis.db.models.functions import Distance
from django.contrib.gis.geos import Point
from django.contrib.gis.measure import D
from django.contrib.postgres.search import TrigramSimilarity
from django.db.models import Exists, OuterRef, Prefetch, Q, QuerySet, Subquery, Value
from django.db.models.functions import Coalesce

from apps.core.serializers import BLOOD_GROUP_DISPLAY_TO_DB
from apps.hospitals.models import (
    BedAvailability,
    BloodStock,
    Facility,
    Hospital,
    HospitalFacility,
)


def _parse_bool(raw: str | None) -> bool | None:
    if raw is None or raw == "":
        return None
    val = str(raw).strip().lower()
    if val in ("true", "1", "yes"):
        return True
    if val in ("false", "0", "no"):
        return False
    return None


def search_hospitals(params: dict, point: Point | None = None) -> QuerySet[Hospital]:
    """Geo + multi-criteria hospital search matching API spec §5."""
    qs = Hospital.objects.filter(is_active=True, is_verified=True).select_related("district")

    if point is not None:
        try:
            radius_km = int(params.get("radius_km") or 10)
        except (TypeError, ValueError):
            radius_km = 10
        radius_km = min(max(radius_km, 1), 100)
        qs = qs.filter(location__dwithin=(point, D(km=radius_km))).annotate(
            distance=Distance("location", point)
        )

    hospital_type_raw = params.get("hospital_type")
    if hospital_type_raw:
        types = [t.strip() for t in str(hospital_type_raw).split(",") if t.strip()]
        if types:
            qs = qs.filter(hospital_type__in=types)

    ownership = params.get("ownership")
    if ownership:
        qs = qs.filter(ownership=str(ownership).strip())

    district_code = params.get("district")
    if district_code:
        qs = qs.filter(district__code__iexact=str(district_code).strip())

    is_24x7 = _parse_bool(params.get("is_24x7"))
    if is_24x7 is not None:
        qs = qs.filter(is_24x7=is_24x7)

    has_emergency = _parse_bool(params.get("has_emergency_dept"))
    if has_emergency is not None:
        qs = qs.filter(has_emergency_dept=has_emergency)

    specialty_raw = params.get("specialty")
    if specialty_raw:
        slugs = [s.strip() for s in str(specialty_raw).split(",") if s.strip()]
        through = Hospital.specialties.through
        for slug in slugs:
            qs = qs.filter(
                Exists(through.objects.filter(hospital_id=OuterRef("pk"), specialty__slug=slug))
            )

    facility_raw = params.get("facility")
    if facility_raw:
        codes = [c.strip().upper() for c in str(facility_raw).split(",") if c.strip()]
        for code in codes:
            qs = qs.filter(
                Exists(
                    HospitalFacility.objects.filter(
                        hospital_id=OuterRef("pk"),
                        facility__code=code,
                        is_available=True,
                    )
                )
            )

    icu_available = _parse_bool(params.get("icu_available"))
    if icu_available is True:
        qs = qs.filter(
            Exists(
                BedAvailability.objects.filter(
                    hospital_id=OuterRef("pk"),
                    bed_type=BedAvailability.BedType.ICU,
                    available__gt=0,
                )
            )
        )

    search_term = (params.get("search") or "").strip()
    if search_term:
        qs = qs.annotate(similarity=TrigramSimilarity("name_en", search_term)).filter(
            Q(similarity__gte=0.2)
            | Q(name_en__icontains=search_term)
            | Q(name_ml__icontains=search_term)
            | Q(locality__icontains=search_term)
        )

    icu_subquery = BedAvailability.objects.filter(
        hospital_id=OuterRef("pk"),
        bed_type=BedAvailability.BedType.ICU,
    ).values("available")[:1]

    qs = qs.annotate(
        icu_beds_available=Coalesce(Subquery(icu_subquery), Value(0)),
    ).prefetch_related(
        Prefetch(
            "facilities",
            queryset=HospitalFacility.objects.select_related("facility").filter(is_available=True),
            to_attr="available_facilities_list",
        ),
    )

    ordering = (params.get("ordering") or "distance").strip().lower()
    if ordering == "name" or point is None:
        return qs.order_by("name_en")
    return qs.order_by("distance", "name_en")


def get_hospital_detail_queryset(point: Point | None = None) -> QuerySet[Hospital]:
    """Return prefetched queryset for single hospital detail."""
    qs = Hospital.objects.filter(is_active=True, is_verified=True).select_related("district")
    if point is not None:
        qs = qs.annotate(distance=Distance("location", point))

    icu_subquery = BedAvailability.objects.filter(
        hospital_id=OuterRef("pk"),
        bed_type=BedAvailability.BedType.ICU,
    ).values("available")[:1]

    return qs.annotate(
        icu_beds_available=Coalesce(Subquery(icu_subquery), Value(0)),
    ).prefetch_related(
        "specialties",
        Prefetch(
            "facilities",
            queryset=HospitalFacility.objects.select_related("facility").order_by(
                "facility__category", "facility__name_en"
            ),
        ),
        "beds",
        "blood_stock",
    )


def search_blood_banks(params: dict, point: Point | None = None) -> QuerySet[Hospital]:
    """Find hospitals with BLOOD_BANK facility and optional stock filtering."""
    qs = (
        Hospital.objects.filter(is_active=True, is_verified=True)
        .filter(
            Exists(
                HospitalFacility.objects.filter(
                    hospital_id=OuterRef("pk"),
                    facility__code="BLOOD_BANK",
                    is_available=True,
                )
            )
        )
        .select_related("district")
    )

    if point is not None:
        try:
            radius_km = int(params.get("radius_km") or 25)
        except (TypeError, ValueError):
            radius_km = 25
        radius_km = min(max(radius_km, 1), 100)
        qs = qs.filter(location__dwithin=(point, D(km=radius_km))).annotate(
            distance=Distance("location", point)
        )

    raw_group = (params.get("blood_group") or "").strip().upper()
    db_group = BLOOD_GROUP_DISPLAY_TO_DB.get(raw_group, raw_group)
    component = (params.get("component") or "").strip().lower()

    stock_filter = BloodStock.objects.filter(hospital_id=OuterRef("pk"), units__gt=0)
    if db_group:
        stock_filter = stock_filter.filter(blood_group=db_group)
    if component:
        stock_filter = stock_filter.filter(component=component)

    if db_group or component:
        qs = qs.filter(Exists(stock_filter))

    stock_prefetch_qs = BloodStock.objects.filter(units__gt=0)
    if db_group:
        stock_prefetch_qs = stock_prefetch_qs.filter(blood_group=db_group)
    if component:
        stock_prefetch_qs = stock_prefetch_qs.filter(component=component)

    qs = qs.prefetch_related(
        Prefetch("blood_stock", queryset=stock_prefetch_qs, to_attr="filtered_blood_stock")
    )

    return qs.order_by("distance", "name_en") if point is not None else qs.order_by("name_en")


def list_key_facility_codes(hospital: Hospital) -> list[str]:
    """Extract up to 6 key facility codes for HospitalListItem."""
    priority_cats = {
        Facility.Category.EMERGENCY,
        Facility.Category.ANTIDOTE,
        Facility.Category.CRITICAL_CARE,
    }
    if hasattr(hospital, "available_facilities_list"):
        items = hospital.available_facilities_list
    else:
        items = hospital.facilities.select_related("facility").filter(is_available=True)

    codes = [hf.facility.code for hf in items if hf.facility.category in priority_cats]
    return codes[:6]
