from datetime import timedelta

from django.utils import timezone
from rest_framework import serializers

from apps.core.geo import distance_band
from apps.core.serializers import BloodGroupField, LocationField
from apps.core.validators import validate_in_phone
from apps.donors.eligibility import check_eligibility
from apps.donors.models import BloodRequest, Donation, DonorProfile, DonorResponse
from apps.hospitals.models import Hospital
from apps.hospitals.serializers import HospitalMiniSerializer
from apps.locations.models import District
from apps.locations.serializers import DistrictMiniSerializer


class DonorProfileSerializer(serializers.ModelSerializer):
    blood_group = BloodGroupField()
    is_eligible = serializers.SerializerMethodField()

    class Meta:
        model = DonorProfile
        fields = (
            "id",
            "blood_group",
            "weight_kg",
            "last_donation_date",
            "next_eligible_date",
            "is_eligible",
            "is_available",
            "availability_note",
            "total_donations",
            "is_verified",
            "consent_given_at",
        )

    def get_is_eligible(self, obj: DonorProfile) -> bool:
        return check_eligibility(
            obj.user,
            weight_kg=obj.weight_kg,
            last_donation_date=obj.last_donation_date,
        ).is_eligible


class DonorRegisterSerializer(serializers.Serializer):
    blood_group = BloodGroupField()
    weight_kg = serializers.DecimalField(
        max_digits=5,
        decimal_places=1,
        min_value=20,
        max_value=250,
    )
    last_donation_date = serializers.DateField(required=False, allow_null=True)
    consent = serializers.BooleanField()
    location = LocationField(required=False, allow_null=True)


class DonorUpdateSerializer(serializers.Serializer):
    is_available = serializers.BooleanField(required=False)
    availability_note = serializers.CharField(max_length=160, required=False, allow_blank=True)
    weight_kg = serializers.DecimalField(
        max_digits=5,
        decimal_places=1,
        min_value=20,
        max_value=250,
        required=False,
    )
    last_donation_date = serializers.DateField(required=False, allow_null=True)
    location = LocationField(required=False, allow_null=True)


class DonationSerializer(serializers.ModelSerializer):
    hospital_id = serializers.PrimaryKeyRelatedField(
        source="hospital",
        queryset=Hospital.objects.all(),
        required=False,
        allow_null=True,
        write_only=True,
    )

    class Meta:
        model = Donation
        fields = (
            "id",
            "donated_on",
            "hospital_id",
            "hospital_name",
            "units",
            "is_verified",
            "created_at",
        )
        read_only_fields = ("id", "is_verified", "created_at")


class PublicDonorSearchSerializer(serializers.ModelSerializer):
    """Privacy-safe donor result (no phone, no last name, no exact coordinates)."""

    first_name = serializers.SerializerMethodField()
    blood_group = BloodGroupField()
    distance_band = serializers.SerializerMethodField()
    last_active = serializers.SerializerMethodField()

    class Meta:
        model = DonorProfile
        fields = ("id", "first_name", "blood_group", "distance_band", "is_verified", "last_active")

    def get_first_name(self, obj: DonorProfile) -> str:
        full_name = (obj.user.full_name or "").strip()
        return full_name.split()[0] if full_name else "Donor"

    def get_distance_band(self, obj: DonorProfile) -> str:
        dist = getattr(obj, "distance", None)
        return distance_band(float(dist.km) if dist is not None else None)

    def get_last_active(self, obj: DonorProfile) -> str:
        ref = obj.user.last_location_at or obj.user.last_login or obj.updated_at
        now = timezone.now()
        if ref >= now - timedelta(days=1):
            return "today"
        if ref >= now - timedelta(days=7):
            return "this_week"
        return "earlier"


class BloodRequestCreateSerializer(serializers.Serializer):
    patient_name = serializers.CharField(max_length=120)
    patient_age = serializers.IntegerField(
        min_value=0,
        max_value=120,
        required=False,
        allow_null=True,
    )
    blood_group = BloodGroupField()
    component = serializers.ChoiceField(
        choices=BloodRequest.Component.choices,
        default=BloodRequest.Component.WHOLE_BLOOD,
    )
    units_needed = serializers.IntegerField(min_value=1, max_value=20)
    urgency = serializers.ChoiceField(
        choices=BloodRequest.Urgency.choices,
        default=BloodRequest.Urgency.URGENT,
    )
    hospital_id = serializers.PrimaryKeyRelatedField(
        source="hospital",
        queryset=Hospital.objects.all(),
        required=False,
        allow_null=True,
    )
    hospital_name = serializers.CharField(max_length=200, required=False, allow_blank=True)
    location = LocationField(required=False, allow_null=True)
    address = serializers.CharField(max_length=255, required=False, allow_blank=True)
    district_id = serializers.PrimaryKeyRelatedField(
        source="district",
        queryset=District.objects.all(),
        required=False,
        allow_null=True,
    )
    contact_name = serializers.CharField(max_length=120)
    contact_phone = serializers.CharField(max_length=16, validators=[validate_in_phone])
    needed_by = serializers.DateTimeField(required=False, allow_null=True)
    notes = serializers.CharField(required=False, allow_blank=True)


class BloodRequestDetailSerializer(serializers.ModelSerializer):
    blood_group = BloodGroupField()
    hospital = HospitalMiniSerializer(read_only=True)
    location = LocationField(read_only=True)
    district = DistrictMiniSerializer(read_only=True)
    accepted_count = serializers.SerializerMethodField()
    is_mine = serializers.SerializerMethodField()
    my_response = serializers.SerializerMethodField()
    contact_name = serializers.SerializerMethodField()
    contact_phone = serializers.SerializerMethodField()

    class Meta:
        model = BloodRequest
        fields = (
            "id",
            "patient_name",
            "patient_age",
            "blood_group",
            "component",
            "units_needed",
            "units_fulfilled",
            "urgency",
            "status",
            "hospital",
            "hospital_name",
            "location",
            "address",
            "district",
            "contact_name",
            "contact_phone",
            "needed_by",
            "expires_at",
            "notes",
            "notified_count",
            "accepted_count",
            "search_radius_km",
            "is_mine",
            "my_response",
            "created_at",
        )

    def _can_see_contact(self, obj: BloodRequest) -> bool:
        request = self.context.get("request")
        user = getattr(request, "user", None)
        if user is None or not user.is_authenticated:
            return False
        if obj.requester_id == user.id or getattr(user, "is_platform_admin", False):
            return True
        my_resp = self.get_my_response(obj)
        return my_resp in (DonorResponse.Status.ACCEPTED, DonorResponse.Status.DONATED)

    def get_contact_name(self, obj: BloodRequest) -> str | None:
        return obj.contact_name if self._can_see_contact(obj) else None

    def get_contact_phone(self, obj: BloodRequest) -> str | None:
        return obj.contact_phone if self._can_see_contact(obj) else None

    def get_accepted_count(self, obj: BloodRequest) -> int:
        if hasattr(obj, "accepted_count_annotated"):
            return int(obj.accepted_count_annotated)
        return obj.responses.filter(
            status__in=[DonorResponse.Status.ACCEPTED, DonorResponse.Status.DONATED]
        ).count()

    def get_is_mine(self, obj: BloodRequest) -> bool:
        request = self.context.get("request")
        user = getattr(request, "user", None)
        return bool(user and user.is_authenticated and obj.requester_id == user.id)

    def get_my_response(self, obj: BloodRequest) -> str | None:
        if hasattr(obj, "my_response"):
            return obj.my_response
        request = self.context.get("request")
        user = getattr(request, "user", None)
        donor = getattr(user, "donor_profile", None) if user else None
        if donor is None:
            return None
        resp = obj.responses.filter(donor=donor).values_list("status", flat=True).first()
        return resp


class BloodRequestRespondSerializer(serializers.Serializer):
    action = serializers.ChoiceField(choices=["accept", "decline"])
    reason = serializers.CharField(max_length=160, required=False, allow_blank=True)


class BloodRequestCancelSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=255, required=False, allow_blank=True)


class BloodRequestFulfilSerializer(serializers.Serializer):
    units_fulfilled = serializers.IntegerField(min_value=1, max_value=20)
    donor_response_ids = serializers.ListField(
        child=serializers.UUIDField(),
        required=False,
        default=list,
    )


class DonorResponseItemSerializer(serializers.ModelSerializer):
    donor = serializers.SerializerMethodField()

    class Meta:
        model = DonorResponse
        fields = ("id", "status", "donor", "distance_km", "responded_at")

    def get_donor(self, obj: DonorResponse) -> dict:
        include_phone = obj.status in (
            DonorResponse.Status.ACCEPTED,
            DonorResponse.Status.DONATED,
        )
        return {
            "full_name": obj.donor.user.full_name or "Donor",
            "phone": obj.donor.user.phone if include_phone else None,
            "blood_group": BloodGroupField().to_representation(obj.donor.blood_group),
            "is_verified": obj.donor.is_verified,
        }
