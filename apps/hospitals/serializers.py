from django.utils.translation import get_language
from rest_framework import serializers

from apps.core.serializers import BloodGroupField, LocationField
from apps.core.validators import validate_in_phone
from apps.hospitals.models import (
    BedAvailability,
    BloodStock,
    Facility,
    Hospital,
    HospitalFacility,
    Specialty,
)
from apps.hospitals.selectors import list_key_facility_codes
from apps.locations.serializers import DistrictMiniSerializer


class SpecialtySerializer(serializers.ModelSerializer):
    name = serializers.SerializerMethodField()

    class Meta:
        model = Specialty
        fields = ("id", "slug", "name", "icon")

    def get_name(self, obj: Specialty) -> str:
        lang = (get_language() or "en")[:2]
        return obj.localized_name(lang)


class FacilitySerializer(serializers.ModelSerializer):
    name = serializers.SerializerMethodField()

    class Meta:
        model = Facility
        fields = ("id", "code", "name", "category", "is_stock_tracked", "icon")

    def get_name(self, obj: Facility) -> str:
        lang = (get_language() or "en")[:2]
        return obj.localized_name(lang)


class HospitalMiniSerializer(serializers.ModelSerializer):
    name = serializers.SerializerMethodField()
    location = LocationField(read_only=True)
    distance_km = serializers.SerializerMethodField()

    class Meta:
        model = Hospital
        fields = (
            "id",
            "name",
            "hospital_type",
            "phone",
            "emergency_phone",
            "location",
            "distance_km",
            "address_line",
        )

    def get_name(self, obj: Hospital) -> str:
        lang = (get_language() or "en")[:2]
        return obj.localized_name(lang)

    def get_distance_km(self, obj: Hospital) -> float | None:
        dist = getattr(obj, "distance", None)
        if dist is None:
            return None
        return round(float(dist.km), 1)


class HospitalFacilityReadSerializer(serializers.ModelSerializer):
    code = serializers.CharField(source="facility.code", read_only=True)
    name = serializers.SerializerMethodField()
    category = serializers.CharField(source="facility.category", read_only=True)

    class Meta:
        model = HospitalFacility
        fields = ("code", "name", "category", "is_available", "quantity", "notes", "updated_at")

    def get_name(self, obj: HospitalFacility) -> str:
        lang = (get_language() or "en")[:2]
        return obj.facility.localized_name(lang)


class BedAvailabilitySerializer(serializers.ModelSerializer):
    class Meta:
        model = BedAvailability
        fields = ("bed_type", "total", "available", "updated_at")


class BloodStockSerializer(serializers.ModelSerializer):
    blood_group = BloodGroupField()

    class Meta:
        model = BloodStock
        fields = ("blood_group", "component", "units", "updated_at")


class HospitalListSerializer(serializers.ModelSerializer):
    name = serializers.SerializerMethodField()
    district = DistrictMiniSerializer(read_only=True)
    location = LocationField(read_only=True)
    distance_km = serializers.SerializerMethodField()
    key_facilities = serializers.SerializerMethodField()
    icu_beds_available = serializers.SerializerMethodField()
    photo_url = serializers.SerializerMethodField()

    class Meta:
        model = Hospital
        fields = (
            "id",
            "name",
            "name_ml",
            "hospital_type",
            "ownership",
            "address_line",
            "locality",
            "district",
            "location",
            "distance_km",
            "phone",
            "emergency_phone",
            "is_24x7",
            "has_emergency_dept",
            "key_facilities",
            "icu_beds_available",
            "photo_url",
            "data_updated_at",
        )

    def get_name(self, obj: Hospital) -> str:
        lang = (get_language() or "en")[:2]
        return obj.localized_name(lang)

    def get_distance_km(self, obj: Hospital) -> float | None:
        dist = getattr(obj, "distance", None)
        if dist is None:
            return None
        return round(float(dist.km), 1)

    def get_key_facilities(self, obj: Hospital) -> list[str]:
        return list_key_facility_codes(obj)

    def get_icu_beds_available(self, obj: Hospital) -> int:
        return int(getattr(obj, "icu_beds_available", 0) or 0)

    def get_photo_url(self, obj: Hospital) -> str | None:
        if not obj.photo:
            return None
        request = self.context.get("request")
        return request.build_absolute_uri(obj.photo.url) if request else obj.photo.url


class HospitalDetailSerializer(HospitalListSerializer):
    specialties = SpecialtySerializer(many=True, read_only=True)
    facilities = HospitalFacilityReadSerializer(many=True, read_only=True)
    beds = BedAvailabilitySerializer(many=True, read_only=True)
    has_blood_bank = serializers.SerializerMethodField()
    blood_stock = serializers.SerializerMethodField()

    class Meta(HospitalListSerializer.Meta):
        fields = HospitalListSerializer.Meta.fields + (
            "pincode",
            "alt_phones",
            "email",
            "website",
            "specialties",
            "facilities",
            "beds",
            "has_blood_bank",
            "blood_stock",
        )

    def get_has_blood_bank(self, obj: Hospital) -> bool:
        return any(
            hf.facility.code == "BLOOD_BANK" and hf.is_available for hf in obj.facilities.all()
        )

    def get_blood_stock(self, obj: Hospital) -> list[dict]:
        if not self.get_has_blood_bank(obj):
            return []
        return BloodStockSerializer(obj.blood_stock.all(), many=True).data


class BloodBankListSerializer(serializers.ModelSerializer):
    name = serializers.SerializerMethodField()
    district = DistrictMiniSerializer(read_only=True)
    location = LocationField(read_only=True)
    distance_km = serializers.SerializerMethodField()
    blood_stock = serializers.SerializerMethodField()

    class Meta:
        model = Hospital
        fields = (
            "id",
            "name",
            "hospital_type",
            "ownership",
            "address_line",
            "locality",
            "district",
            "location",
            "distance_km",
            "phone",
            "is_24x7",
            "blood_stock",
            "data_updated_at",
        )

    def get_name(self, obj: Hospital) -> str:
        lang = (get_language() or "en")[:2]
        return obj.localized_name(lang)

    def get_distance_km(self, obj: Hospital) -> float | None:
        dist = getattr(obj, "distance", None)
        if dist is None:
            return None
        return round(float(dist.km), 1)

    def get_blood_stock(self, obj: Hospital) -> list[dict]:
        rows = getattr(obj, "filtered_blood_stock", None)
        if rows is None:
            rows = obj.blood_stock.filter(units__gt=0)
        return BloodStockSerializer(rows, many=True).data


class HospitalUpdateSerializer(serializers.Serializer):
    phone = serializers.CharField(max_length=16, required=False, validators=[validate_in_phone])
    emergency_phone = serializers.CharField(max_length=16, required=False, allow_blank=True)
    alt_phones = serializers.ListField(
        child=serializers.CharField(max_length=16),
        required=False,
    )
    email = serializers.EmailField(required=False, allow_blank=True)
    website = serializers.URLField(required=False, allow_blank=True)
    is_24x7 = serializers.BooleanField(required=False)
    specialty_slugs = serializers.ListField(
        child=serializers.SlugField(max_length=80),
        required=False,
    )


class BedInputSerializer(serializers.Serializer):
    bed_type = serializers.ChoiceField(choices=BedAvailability.BedType.choices)
    total = serializers.IntegerField(min_value=0)
    available = serializers.IntegerField(min_value=0)


class FacilityInputSerializer(serializers.Serializer):
    code = serializers.CharField(max_length=32)
    is_available = serializers.BooleanField()
    quantity = serializers.IntegerField(min_value=0, required=False, allow_null=True)
    notes = serializers.CharField(max_length=255, required=False, allow_blank=True)


class BloodStockInputSerializer(serializers.Serializer):
    blood_group = BloodGroupField()
    component = serializers.ChoiceField(choices=BloodStock.Component.choices)
    units = serializers.IntegerField(min_value=0)


class HospitalRegisterSerializer(serializers.Serializer):
    name_en = serializers.CharField(max_length=200)
    name_ml = serializers.CharField(max_length=200, required=False, allow_blank=True)
    hospital_type = serializers.ChoiceField(
        choices=Hospital.HospitalType.choices,
        default=Hospital.HospitalType.PRIVATE,
    )
    ownership = serializers.ChoiceField(
        choices=Hospital.Ownership.choices,
        default=Hospital.Ownership.PRIVATE,
    )
    district_code = serializers.CharField(max_length=8)
    address_line = serializers.CharField(max_length=255)
    locality = serializers.CharField(max_length=120, required=False, allow_blank=True)
    pincode = serializers.CharField(max_length=6, required=False, allow_blank=True)
    phone = serializers.CharField(max_length=16, validators=[validate_in_phone])
    emergency_phone = serializers.CharField(max_length=16, required=False, allow_blank=True)
    email = serializers.EmailField(required=False, allow_blank=True)
    location = LocationField(required=False)
    is_24x7 = serializers.BooleanField(default=True)
    has_emergency_dept = serializers.BooleanField(default=True)
    facility_codes = serializers.ListField(
        child=serializers.CharField(max_length=32),
        required=False,
        default=list,
    )
