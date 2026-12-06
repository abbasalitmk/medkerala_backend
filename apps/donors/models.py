from django.conf import settings
from django.contrib.gis.db import models
from django.contrib.postgres.indexes import GistIndex

from apps.core.models import BaseModel
from apps.core.serializers import BloodGroup
from apps.core.validators import validate_in_phone


class DonorProfile(BaseModel):
    """Registered blood donor profile for a user."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="donor_profile",
    )
    blood_group = models.CharField(max_length=8, choices=BloodGroup.choices)
    weight_kg = models.DecimalField(max_digits=5, decimal_places=1)
    last_donation_date = models.DateField(null=True, blank=True)
    next_eligible_date = models.DateField()
    is_available = models.BooleanField(default=True)
    availability_note = models.CharField(max_length=160, blank=True)
    location = models.PointField(geography=True, srid=4326, null=True, blank=True)
    district = models.ForeignKey(
        "locations.District",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="donors",
    )
    consent_given_at = models.DateTimeField(null=True, blank=True)
    total_donations = models.PositiveIntegerField(default=0)
    is_verified = models.BooleanField(default=False)
    last_notified_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [
            GistIndex(fields=["location"], name="donor_location_gist"),
            models.Index(
                fields=["blood_group", "is_available", "next_eligible_date"],
                name="donor_match_idx",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.user} ({self.blood_group})"


class Donation(BaseModel):
    """Logged blood donation record."""

    donor = models.ForeignKey(DonorProfile, on_delete=models.CASCADE, related_name="donations")
    donated_on = models.DateField()
    hospital = models.ForeignKey(
        "hospitals.Hospital",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="donations",
    )
    hospital_name = models.CharField(max_length=200, blank=True)
    blood_request = models.ForeignKey(
        "donors.BloodRequest",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="donations",
    )
    units = models.PositiveSmallIntegerField(default=1)
    is_verified = models.BooleanField(default=False)

    class Meta:
        ordering = ["-donated_on", "-created_at"]

    def __str__(self) -> str:
        return f"Donation({self.donor_id} on {self.donated_on})"


class BloodRequest(BaseModel):
    """Urgent or planned request for compatible blood donors."""

    class Component(models.TextChoices):
        WHOLE_BLOOD = "whole_blood", "Whole blood"
        PRBC = "prbc", "PRBC"
        PLATELETS = "platelets", "Platelets"
        FFP = "ffp", "FFP"
        CRYO = "cryo", "Cryoprecipitate"

    class Urgency(models.TextChoices):
        CRITICAL = "critical", "Critical (<6h)"
        URGENT = "urgent", "Urgent (<24h)"
        PLANNED = "planned", "Planned"

    class Status(models.TextChoices):
        OPEN = "open", "Open"
        PARTIALLY_FULFILLED = "partially_fulfilled", "Partially fulfilled"
        FULFILLED = "fulfilled", "Fulfilled"
        CANCELLED = "cancelled", "Cancelled"
        EXPIRED = "expired", "Expired"

    ALLOWED_TRANSITIONS = {
        Status.OPEN: {
            Status.PARTIALLY_FULFILLED,
            Status.FULFILLED,
            Status.CANCELLED,
            Status.EXPIRED,
        },
        Status.PARTIALLY_FULFILLED: {
            Status.PARTIALLY_FULFILLED,
            Status.FULFILLED,
            Status.CANCELLED,
            Status.EXPIRED,
        },
        Status.FULFILLED: set(),
        Status.CANCELLED: set(),
        Status.EXPIRED: set(),
    }

    OPEN_STATUSES = (Status.OPEN, Status.PARTIALLY_FULFILLED)

    requester = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="blood_requests",
    )
    patient_name = models.CharField(max_length=120)
    patient_age = models.PositiveSmallIntegerField(null=True, blank=True)
    blood_group = models.CharField(max_length=8, choices=BloodGroup.choices)
    component = models.CharField(
        max_length=16,
        choices=Component.choices,
        default=Component.WHOLE_BLOOD,
    )
    units_needed = models.PositiveSmallIntegerField()
    units_fulfilled = models.PositiveSmallIntegerField(default=0)
    urgency = models.CharField(max_length=16, choices=Urgency.choices, default=Urgency.URGENT)
    hospital = models.ForeignKey(
        "hospitals.Hospital",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="blood_requests",
    )
    hospital_name = models.CharField(max_length=200, blank=True)
    location = models.PointField(geography=True, srid=4326)
    address = models.CharField(max_length=255)
    district = models.ForeignKey(
        "locations.District",
        on_delete=models.PROTECT,
        related_name="blood_requests",
    )
    contact_name = models.CharField(max_length=120)
    contact_phone = models.CharField(max_length=16, validators=[validate_in_phone])
    needed_by = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True)
    status = models.CharField(max_length=24, choices=Status.choices, default=Status.OPEN)
    search_radius_km = models.PositiveSmallIntegerField(default=10)
    notified_count = models.PositiveIntegerField(default=0)
    expires_at = models.DateTimeField()
    closed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            GistIndex(fields=["location"], name="blood_req_loc_gist"),
            models.Index(fields=["status", "blood_group"], name="blood_req_stat_grp_idx"),
            models.Index(fields=["requester", "status"], name="blood_req_req_stat_idx"),
        ]

    def can_transition_to(self, target_status: str) -> bool:
        return target_status in self.ALLOWED_TRANSITIONS.get(self.status, set())

    def __str__(self) -> str:
        return f"{self.blood_group} ({self.units_needed}u) – {self.status}"


class DonorResponse(BaseModel):
    """Tracks notification and donor response to a BloodRequest."""

    class Status(models.TextChoices):
        NOTIFIED = "notified", "Notified"
        VIEWED = "viewed", "Viewed"
        ACCEPTED = "accepted", "Accepted"
        DECLINED = "declined", "Declined"
        DONATED = "donated", "Donated"
        NO_SHOW = "no_show", "No show"
        CANCELLED = "cancelled", "Cancelled"

    blood_request = models.ForeignKey(
        BloodRequest,
        on_delete=models.CASCADE,
        related_name="responses",
    )
    donor = models.ForeignKey(DonorProfile, on_delete=models.CASCADE, related_name="responses")
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.NOTIFIED)
    distance_km = models.DecimalField(max_digits=6, decimal_places=2, default=0)
    responded_at = models.DateTimeField(null=True, blank=True)
    decline_reason = models.CharField(max_length=160, blank=True)

    class Meta:
        unique_together = ("blood_request", "donor")
        ordering = ["-responded_at", "-created_at"]

    def __str__(self) -> str:
        return f"{self.donor_id} -> {self.blood_request_id} ({self.status})"
