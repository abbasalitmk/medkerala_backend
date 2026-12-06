from rest_framework import serializers

from apps.ambulances.models import Ambulance, AmbulanceTrip, TripOffer
from apps.core.serializers import LocationField
from apps.hospitals.models import Hospital
from apps.hospitals.serializers import HospitalMiniSerializer


class NearbyAmbulanceSerializer(serializers.ModelSerializer):
    """Public/citizen nearby ambulance listing (no driver phone)."""

    provider_name = serializers.CharField(source="provider.name", read_only=True)
    location = LocationField(source="current_location", read_only=True)
    distance_km = serializers.SerializerMethodField()
    eta_minutes = serializers.SerializerMethodField()

    class Meta:
        model = Ambulance
        fields = (
            "id",
            "vehicle_type",
            "provider_name",
            "location",
            "heading",
            "distance_km",
            "eta_minutes",
        )

    def get_distance_km(self, obj: Ambulance) -> float:
        dist = getattr(obj, "distance", None)
        return round(float(dist.km), 1) if dist is not None else 0.0

    def get_eta_minutes(self, obj: Ambulance) -> int:
        km = self.get_distance_km(obj)
        return max(2, int(round((km * 1.4 / 35.0) * 60)))


class AmbulanceMiniSerializer(serializers.ModelSerializer):
    provider_name = serializers.CharField(source="provider.name", read_only=True)
    driver = serializers.SerializerMethodField()
    location = LocationField(source="current_location", read_only=True)

    class Meta:
        model = Ambulance
        fields = (
            "id",
            "registration_number",
            "vehicle_type",
            "provider_name",
            "driver",
            "location",
            "heading",
            "last_location_at",
        )

    def get_driver(self, obj: Ambulance) -> dict | None:
        if obj.driver is None:
            return None
        return {
            "full_name": obj.driver.full_name or "Driver",
            "phone": obj.driver.phone,
        }


class TripCreateSerializer(serializers.Serializer):
    pickup_location = LocationField()
    pickup_address = serializers.CharField(max_length=255, required=False, allow_blank=True)
    vehicle_type = serializers.ChoiceField(
        choices=AmbulanceTrip.VehicleRequestType.choices,
        default=AmbulanceTrip.VehicleRequestType.ANY,
    )
    destination_hospital_id = serializers.PrimaryKeyRelatedField(
        source="destination_hospital",
        queryset=Hospital.objects.all(),
        required=False,
        allow_null=True,
    )
    destination_location = LocationField(required=False, allow_null=True)
    destination_address = serializers.CharField(max_length=255, required=False, allow_blank=True)
    patient_name = serializers.CharField(max_length=120, required=False, allow_blank=True)
    patient_phone = serializers.CharField(max_length=16, required=False, allow_blank=True)
    patient_condition = serializers.CharField(max_length=255, required=False, allow_blank=True)


class TripDetailSerializer(serializers.ModelSerializer):
    pickup_location = LocationField(read_only=True)
    destination_hospital = HospitalMiniSerializer(read_only=True)
    ambulance = AmbulanceMiniSerializer(read_only=True)
    timeline = serializers.SerializerMethodField()
    ws_url = serializers.SerializerMethodField()

    class Meta:
        model = AmbulanceTrip
        fields = (
            "id",
            "status",
            "vehicle_type",
            "pickup_location",
            "pickup_address",
            "destination_hospital",
            "destination_address",
            "patient_name",
            "patient_condition",
            "ambulance",
            "eta_seconds",
            "distance_km",
            "fare_estimate",
            "dispatch_round",
            "timeline",
            "emergency_id",
            "rating",
            "ws_url",
            "created_at",
        )

    def get_timeline(self, obj: AmbulanceTrip) -> list[dict]:
        steps = [{"status": "searching", "at": obj.created_at.isoformat()}]
        if obj.accepted_at:
            steps.append({"status": "accepted", "at": obj.accepted_at.isoformat()})
        if obj.arrived_pickup_at:
            steps.append({"status": "arrived_pickup", "at": obj.arrived_pickup_at.isoformat()})
        if obj.picked_up_at:
            steps.append({"status": "en_route_destination", "at": obj.picked_up_at.isoformat()})
        if obj.completed_at:
            steps.append({"status": "completed", "at": obj.completed_at.isoformat()})
        if obj.cancelled_at:
            steps.append({"status": "cancelled", "at": obj.cancelled_at.isoformat()})
        return steps

    def get_ws_url(self, obj: AmbulanceTrip) -> str:
        return f"/ws/v1/trips/{obj.id}/"


class TripOfferSerializer(serializers.ModelSerializer):
    trip_id = serializers.UUIDField(source="trip.id", read_only=True)
    pickup_location = LocationField(source="trip.pickup_location", read_only=True)
    pickup_address = serializers.CharField(source="trip.pickup_address", read_only=True)
    patient_condition = serializers.CharField(source="trip.patient_condition", read_only=True)
    vehicle_type = serializers.CharField(source="trip.vehicle_type", read_only=True)
    destination = HospitalMiniSerializer(source="trip.destination_hospital", read_only=True)
    emergency_type = serializers.SerializerMethodField()

    class Meta:
        model = TripOffer
        fields = (
            "id",
            "trip_id",
            "pickup_location",
            "pickup_address",
            "patient_condition",
            "vehicle_type",
            "distance_km",
            "destination",
            "expires_at",
            "emergency_type",
        )

    def get_emergency_type(self, obj: TripOffer) -> str | None:
        if obj.trip.emergency_id and obj.trip.emergency:
            return obj.trip.emergency.emergency_type.code
        return None


class DriverStatusSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=[Ambulance.Status.AVAILABLE, Ambulance.Status.OFFLINE])
    location = LocationField(required=False, allow_null=True)


class DriverLocationSerializer(serializers.Serializer):
    location = LocationField()
    heading = serializers.IntegerField(min_value=0, max_value=359, required=False, allow_null=True)
    speed_kmh = serializers.FloatField(min_value=0, required=False, allow_null=True)
    recorded_at = serializers.DateTimeField(required=False, allow_null=True)


class DriverTripStatusSerializer(serializers.Serializer):
    status = serializers.ChoiceField(
        choices=[
            AmbulanceTrip.Status.EN_ROUTE_PICKUP,
            AmbulanceTrip.Status.ARRIVED_PICKUP,
            AmbulanceTrip.Status.EN_ROUTE_DESTINATION,
            AmbulanceTrip.Status.COMPLETED,
        ]
    )
    destination_hospital_id = serializers.PrimaryKeyRelatedField(
        source="destination_hospital",
        queryset=Hospital.objects.all(),
        required=False,
        allow_null=True,
    )


class TripCancelSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=255, required=False, allow_blank=True)


class TripRateSerializer(serializers.Serializer):
    rating = serializers.IntegerField(min_value=1, max_value=5)
    comment = serializers.CharField(max_length=500, required=False, allow_blank=True)
