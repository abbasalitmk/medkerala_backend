import re

from django.conf import settings
from django.contrib.gis.db import models
from django.contrib.postgres.fields import ArrayField
from django.contrib.postgres.indexes import GistIndex

from apps.core.models import BaseModel, TimeStampedModel


def normalize_registration_number(value: str) -> str:
    """Normalize Kerala vehicle registration to uppercase hyphenated form."""
    cleaned = re.sub(r"[^A-Za-z0-9]+", "-", value.strip().upper()).strip("-")
    return cleaned[:20]


class AmbulanceProvider(BaseModel):
    """Organisation operating one or more ambulances."""

    class ProviderType(models.TextChoices):
        GOVERNMENT = "government", "Government"
        PRIVATE = "private", "Private"
        NGO = "ngo", "NGO"
        HOSPITAL = "hospital", "Hospital"

    name = models.CharField(max_length=200)
    provider_type = models.CharField(
        max_length=16,
        choices=ProviderType.choices,
        default=ProviderType.PRIVATE,
    )
    hospital = models.ForeignKey(
        "hospitals.Hospital",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="ambulance_providers",
    )
    phone = models.CharField(max_length=16)
    email = models.EmailField(blank=True)
    district = models.ForeignKey(
        "locations.District",
        on_delete=models.PROTECT,
        related_name="ambulance_providers",
    )
    address = models.CharField(max_length=255)
    license_number = models.CharField(max_length=80, blank=True)
    is_verified = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


class ProviderStaff(BaseModel):
    """Links provider_staff or ambulance_driver users to an AmbulanceProvider."""

    class StaffRole(models.TextChoices):
        PROVIDER_ADMIN = "provider_admin", "Provider Admin"
        DISPATCHER = "dispatcher", "Dispatcher"
        DRIVER = "driver", "Driver"

    provider = models.ForeignKey(
        AmbulanceProvider,
        on_delete=models.CASCADE,
        related_name="staff",
    )
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="provider_membership",
    )
    staff_role = models.CharField(
        max_length=20,
        choices=StaffRole.choices,
        default=StaffRole.DRIVER,
    )
    is_active = models.BooleanField(default=True)

    class Meta:
        verbose_name_plural = "provider staff"

    def __str__(self) -> str:
        return f"{self.user} @ {self.provider.name} ({self.staff_role})"


class Ambulance(BaseModel):
    """Individual ambulance vehicle tracked in realtime."""

    class VehicleType(models.TextChoices):
        BLS = "bls", "Basic Life Support (BLS)"
        ALS = "als", "Advanced Life Support (ALS)"
        PATIENT_TRANSPORT = "patient_transport", "Patient Transport"
        NEONATAL = "neonatal", "Neonatal"
        MORTUARY = "mortuary", "Mortuary"

    class Status(models.TextChoices):
        OFFLINE = "offline", "Offline"
        AVAILABLE = "available", "Available"
        ON_TRIP = "on_trip", "On trip"
        MAINTENANCE = "maintenance", "Maintenance"

    provider = models.ForeignKey(
        AmbulanceProvider,
        on_delete=models.CASCADE,
        related_name="ambulances",
    )
    registration_number = models.CharField(max_length=20, unique=True)
    vehicle_type = models.CharField(
        max_length=24,
        choices=VehicleType.choices,
        default=VehicleType.BLS,
    )
    equipment = ArrayField(models.CharField(max_length=40), default=list, blank=True)
    driver = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="assigned_ambulance",
    )
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.OFFLINE)
    current_location = models.PointField(geography=True, srid=4326, null=True, blank=True)
    heading = models.PositiveSmallIntegerField(null=True, blank=True)
    last_location_at = models.DateTimeField(null=True, blank=True)
    base_fare = models.DecimalField(max_digits=8, decimal_places=2, null=True, blank=True)
    per_km_fare = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    is_active = models.BooleanField(default=True)
    is_verified = models.BooleanField(default=False)

    class Meta:
        indexes = [
            GistIndex(fields=["current_location"], name="ambulance_loc_gist"),
            models.Index(fields=["status", "vehicle_type"], name="ambulance_status_type_idx"),
        ]

    def save(self, *args, **kwargs):
        self.registration_number = normalize_registration_number(self.registration_number)
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return f"{self.registration_number} ({self.vehicle_type})"


class AmbulanceTrip(BaseModel):
    """Booked ambulance dispatch trip with strict state machine."""

    class VehicleRequestType(models.TextChoices):
        BLS = "bls", "BLS"
        ALS = "als", "ALS"
        PATIENT_TRANSPORT = "patient_transport", "Patient Transport"
        NEONATAL = "neonatal", "Neonatal"
        MORTUARY = "mortuary", "Mortuary"
        ANY = "any", "Any"

    class Status(models.TextChoices):
        REQUESTED = "requested", "Requested"
        SEARCHING = "searching", "Searching"
        ACCEPTED = "accepted", "Accepted"
        EN_ROUTE_PICKUP = "en_route_pickup", "En route to pickup"
        ARRIVED_PICKUP = "arrived_pickup", "Arrived at pickup"
        EN_ROUTE_DESTINATION = "en_route_destination", "En route to destination"
        COMPLETED = "completed", "Completed"
        CANCELLED = "cancelled", "Cancelled"
        NO_AMBULANCE_FOUND = "no_ambulance_found", "No ambulance found"

    class CancelledBy(models.TextChoices):
        REQUESTER = "requester", "Requester"
        DRIVER = "driver", "Driver"
        SYSTEM = "system", "System"
        ADMIN = "admin", "Admin"

    ACTIVE_STATUSES = (
        Status.REQUESTED,
        Status.SEARCHING,
        Status.ACCEPTED,
        Status.EN_ROUTE_PICKUP,
        Status.ARRIVED_PICKUP,
        Status.EN_ROUTE_DESTINATION,
    )

    DRIVER_TRANSITIONS = {
        Status.ACCEPTED: {Status.EN_ROUTE_PICKUP},
        Status.EN_ROUTE_PICKUP: {Status.ARRIVED_PICKUP},
        Status.ARRIVED_PICKUP: {Status.EN_ROUTE_DESTINATION},
        Status.EN_ROUTE_DESTINATION: {Status.COMPLETED},
    }

    ALLOWED_TRANSITIONS = {
        Status.REQUESTED: {Status.SEARCHING, Status.CANCELLED},
        Status.SEARCHING: {Status.ACCEPTED, Status.CANCELLED, Status.NO_AMBULANCE_FOUND},
        Status.ACCEPTED: {Status.EN_ROUTE_PICKUP, Status.CANCELLED, Status.SEARCHING},
        Status.EN_ROUTE_PICKUP: {Status.ARRIVED_PICKUP, Status.CANCELLED, Status.SEARCHING},
        Status.ARRIVED_PICKUP: {Status.EN_ROUTE_DESTINATION, Status.CANCELLED, Status.SEARCHING},
        Status.EN_ROUTE_DESTINATION: {Status.COMPLETED},
        Status.COMPLETED: set(),
        Status.CANCELLED: set(),
        Status.NO_AMBULANCE_FOUND: set(),
    }

    requester = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="ambulance_trips",
    )
    ambulance = models.ForeignKey(
        Ambulance,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="trips",
    )
    driver = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="driven_trips",
    )
    emergency = models.ForeignKey(
        "emergencies.EmergencyRequest",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="trips",
    )
    vehicle_type = models.CharField(
        max_length=24,
        choices=VehicleRequestType.choices,
        default=VehicleRequestType.ANY,
    )
    pickup_location = models.PointField(geography=True, srid=4326)
    pickup_address = models.CharField(max_length=255)
    destination_hospital = models.ForeignKey(
        "hospitals.Hospital",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="incoming_trips",
    )
    destination_location = models.PointField(geography=True, srid=4326, null=True, blank=True)
    destination_address = models.CharField(max_length=255, blank=True)
    patient_name = models.CharField(max_length=120, blank=True)
    patient_phone = models.CharField(max_length=16, blank=True)
    patient_condition = models.CharField(max_length=255, blank=True)
    status = models.CharField(max_length=24, choices=Status.choices, default=Status.SEARCHING)
    dispatch_round = models.PositiveSmallIntegerField(default=0)
    accepted_at = models.DateTimeField(null=True, blank=True)
    arrived_pickup_at = models.DateTimeField(null=True, blank=True)
    picked_up_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)
    cancelled_by = models.CharField(
        max_length=16,
        choices=CancelledBy.choices,
        null=True,
        blank=True,
    )
    cancel_reason = models.CharField(max_length=255, blank=True)
    distance_km = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    eta_seconds = models.PositiveIntegerField(null=True, blank=True)
    fare_estimate = models.DecimalField(max_digits=8, decimal_places=2, null=True, blank=True)
    rating = models.PositiveSmallIntegerField(null=True, blank=True)
    rating_comment = models.CharField(max_length=500, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["status"], name="trip_status_idx"),
            models.Index(fields=["requester", "created_at"], name="trip_req_created_idx"),
            models.Index(fields=["ambulance", "status"], name="trip_amb_status_idx"),
        ]

    def can_transition_to(self, target_status: str) -> bool:
        return target_status in self.ALLOWED_TRANSITIONS.get(self.status, set())

    def __str__(self) -> str:
        return f"Trip({self.id}, {self.status})"


class TripOffer(BaseModel):
    """Time-limited dispatch offer sent to an available ambulance driver."""

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        ACCEPTED = "accepted", "Accepted"
        REJECTED = "rejected", "Rejected"
        EXPIRED = "expired", "Expired"
        SUPERSEDED = "superseded", "Superseded"

    trip = models.ForeignKey(AmbulanceTrip, on_delete=models.CASCADE, related_name="offers")
    ambulance = models.ForeignKey(Ambulance, on_delete=models.CASCADE, related_name="offers")
    round_no = models.PositiveSmallIntegerField(default=1)
    distance_km = models.DecimalField(max_digits=6, decimal_places=2, default=0)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PENDING)
    expires_at = models.DateTimeField()
    responded_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        unique_together = ("trip", "ambulance")
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"Offer({self.trip_id} -> {self.ambulance.registration_number}: {self.status})"


class TripLocationLog(TimeStampedModel):
    """Breadcrumbs logged during an active ambulance trip (purged after 90 days)."""

    trip = models.ForeignKey(
        AmbulanceTrip,
        on_delete=models.CASCADE,
        related_name="location_logs",
    )
    location = models.PointField(geography=True, srid=4326)
    speed_kmh = models.DecimalField(max_digits=5, decimal_places=1, null=True, blank=True)
    heading = models.PositiveSmallIntegerField(null=True, blank=True)
    recorded_at = models.DateTimeField()

    class Meta:
        ordering = ["recorded_at"]
        indexes = [
            models.Index(fields=["trip", "recorded_at"], name="trip_loc_log_idx"),
        ]
