from django.utils.translation import get_language
from rest_framework import serializers

from apps.ambulances.serializers import TripDetailSerializer
from apps.core.serializers import LocationField
from apps.emergencies.models import (
    EmergencyHospitalAlert,
    EmergencyRequest,
    EmergencyType,
    Helpline,
)
from apps.hospitals.serializers import HospitalListSerializer, HospitalMiniSerializer
from apps.locations.serializers import DistrictMiniSerializer


class EmergencyTypeSerializer(serializers.ModelSerializer):
    name = serializers.SerializerMethodField()
    description = serializers.SerializerMethodField()
    required_facilities = serializers.SerializerMethodField()
    first_aid = serializers.SerializerMethodField()

    class Meta:
        model = EmergencyType
        fields = (
            "id",
            "code",
            "name",
            "name_ml",
            "description",
            "icon",
            "color",
            "priority",
            "required_facilities",
            "recommended_vehicle_type",
            "first_aid",
            "content_version",
        )

    def get_name(self, obj: EmergencyType) -> str:
        lang = (get_language() or "en")[:2]
        return obj.localized_name(lang)

    def get_description(self, obj: EmergencyType) -> str:
        lang = (get_language() or "en")[:2]
        return obj.localized_description(lang)

    def get_required_facilities(self, obj: EmergencyType) -> list[str]:
        return list(obj.required_facilities.values_list("code", flat=True))

    def get_first_aid(self, obj: EmergencyType) -> dict:
        lang = (get_language() or "en")[:2]
        if lang == "ml":
            return {"do": obj.first_aid_do_ml, "dont": obj.first_aid_dont_ml}
        return {"do": obj.first_aid_do_en, "dont": obj.first_aid_dont_en}

    def to_representation(self, instance: EmergencyType) -> dict:
        data = super().to_representation(instance)
        request = self.context.get("request")
        if request is not None and request.query_params.get("lang") == "all":
            data["first_aid_en"] = {
                "do": instance.first_aid_do_en,
                "dont": instance.first_aid_dont_en,
            }
            data["first_aid_ml"] = {
                "do": instance.first_aid_do_ml,
                "dont": instance.first_aid_dont_ml,
            }
        return data


class SuitableHospitalSerializer(HospitalListSerializer):
    matched_facilities = serializers.ListField(child=serializers.CharField(), read_only=True)
    missing_facilities = serializers.ListField(child=serializers.CharField(), read_only=True)

    class Meta(HospitalListSerializer.Meta):
        fields = HospitalListSerializer.Meta.fields + (
            "matched_facilities",
            "missing_facilities",
        )


class HelplineSerializer(serializers.ModelSerializer):
    name = serializers.SerializerMethodField()
    district = DistrictMiniSerializer(read_only=True)

    class Meta:
        model = Helpline
        fields = ("id", "name", "number", "category", "district")

    def get_name(self, obj: Helpline) -> str:
        lang = (get_language() or "en")[:2]
        return obj.localized_name(lang)


class EmergencyCreateSerializer(serializers.Serializer):
    emergency_type = serializers.CharField(max_length=32)
    location = LocationField()
    address = serializers.CharField(max_length=255, required=False, allow_blank=True)
    description = serializers.CharField(required=False, allow_blank=True)
    for_self = serializers.BooleanField(default=True)
    patient_name = serializers.CharField(max_length=120, required=False, allow_blank=True)
    patient_count = serializers.IntegerField(min_value=1, max_value=50, default=1)
    request_ambulance = serializers.BooleanField(default=True)
    notify_contacts = serializers.BooleanField(default=True)


class EmergencyHospitalAlertSerializer(serializers.ModelSerializer):
    hospital = HospitalMiniSerializer(read_only=True)

    class Meta:
        model = EmergencyHospitalAlert
        fields = (
            "id",
            "hospital",
            "status",
            "distance_km",
            "response_note",
            "seen_at",
            "responded_at",
        )


class EmergencyDetailSerializer(serializers.ModelSerializer):
    emergency_type = serializers.SerializerMethodField()
    location = LocationField(read_only=True)
    alerts = EmergencyHospitalAlertSerializer(many=True, read_only=True)
    trip = serializers.SerializerMethodField()
    helplines = serializers.SerializerMethodField()
    ws_url = serializers.SerializerMethodField()

    class Meta:
        model = EmergencyRequest
        fields = (
            "id",
            "status",
            "emergency_type",
            "location",
            "address",
            "description",
            "for_self",
            "patient_name",
            "patient_count",
            "alerts",
            "trip",
            "helplines",
            "ws_url",
            "created_at",
        )

    def get_emergency_type(self, obj: EmergencyRequest) -> dict:
        lang = (get_language() or "en")[:2]
        et = obj.emergency_type
        return {
            "code": et.code,
            "name": et.localized_name(lang),
            "first_aid": {
                "do": et.first_aid_do_ml if lang == "ml" else et.first_aid_do_en,
                "dont": et.first_aid_dont_ml if lang == "ml" else et.first_aid_dont_en,
            },
        }

    def get_trip(self, obj: EmergencyRequest) -> dict | None:
        trip = obj.trips.select_related(
            "ambulance__provider",
            "ambulance__driver",
            "destination_hospital",
        ).first()
        return TripDetailSerializer(trip).data if trip else None

    def get_helplines(self, obj: EmergencyRequest) -> list[dict]:
        return [
            {"name": "Ambulance", "number": "108"},
            {"name": "Emergency", "number": "112"},
        ]

    def get_ws_url(self, obj: EmergencyRequest) -> str:
        return f"/ws/v1/emergencies/{obj.id}/"


class AlertRespondSerializer(serializers.Serializer):
    action = serializers.ChoiceField(choices=["accept", "decline"])
    note = serializers.CharField(max_length=255, required=False, allow_blank=True)


class EmergencyCancelSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=255, required=False, allow_blank=True)


class EmergencyPhotoSerializer(serializers.Serializer):
    photo = serializers.ImageField()
