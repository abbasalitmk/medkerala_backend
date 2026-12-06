from django.conf import settings
from django.contrib.gis.db import models
from django.contrib.postgres.indexes import GistIndex

from apps.core.models import BaseModel


class EmergencyType(BaseModel):
    """Categorised medical emergency type with required hospital facilities & first aid."""

    class VehicleRecommendation(models.TextChoices):
        BLS = "bls", "BLS"
        ALS = "als", "ALS"
        ANY = "any", "Any"

    code = models.CharField(max_length=32, unique=True)
    name_en = models.CharField(max_length=80)
    name_ml = models.CharField(max_length=80)
    description_en = models.TextField(blank=True)
    description_ml = models.TextField(blank=True)
    icon = models.CharField(max_length=40, default="emergency")
    color = models.CharField(max_length=7, default="#C62828")
    priority = models.PositiveSmallIntegerField(default=10)
    required_facilities = models.ManyToManyField(
        "hospitals.Facility",
        related_name="emergency_types",
        blank=True,
    )
    preferred_specialties = models.ManyToManyField(
        "hospitals.Specialty",
        related_name="emergency_types",
        blank=True,
    )
    recommended_vehicle_type = models.CharField(
        max_length=8,
        choices=VehicleRecommendation.choices,
        default=VehicleRecommendation.ANY,
    )
    first_aid_do_en = models.JSONField(default=list, blank=True)
    first_aid_do_ml = models.JSONField(default=list, blank=True)
    first_aid_dont_en = models.JSONField(default=list, blank=True)
    first_aid_dont_ml = models.JSONField(default=list, blank=True)
    content_version = models.PositiveIntegerField(default=1)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["priority", "name_en"]

    def __str__(self) -> str:
        return f"{self.code} – {self.name_en}"

    def localized_name(self, language: str = "en") -> str:
        return self.name_ml if language == "ml" and self.name_ml else self.name_en

    def localized_description(self, language: str = "en") -> str:
        if language == "ml" and self.description_ml:
            return self.description_ml
        return self.description_en


class EmergencyRequest(BaseModel):
    """One-tap SOS emergency alert submitted by a user."""

    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        ACKNOWLEDGED = "acknowledged", "Acknowledged"
        RESOLVED = "resolved", "Resolved"
        CANCELLED = "cancelled", "Cancelled"
        AUTO_CLOSED = "auto_closed", "Auto closed"

    ACTIVE_STATUSES = (Status.ACTIVE, Status.ACKNOWLEDGED)

    ALLOWED_TRANSITIONS = {
        Status.ACTIVE: {
            Status.ACKNOWLEDGED,
            Status.RESOLVED,
            Status.CANCELLED,
            Status.AUTO_CLOSED,
        },
        Status.ACKNOWLEDGED: {
            Status.RESOLVED,
            Status.CANCELLED,
            Status.AUTO_CLOSED,
        },
        Status.RESOLVED: set(),
        Status.CANCELLED: set(),
        Status.AUTO_CLOSED: set(),
    }

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="emergencies",
    )
    emergency_type = models.ForeignKey(
        EmergencyType,
        on_delete=models.PROTECT,
        related_name="requests",
    )
    location = models.PointField(geography=True, srid=4326)
    address = models.CharField(max_length=255, blank=True)
    district = models.ForeignKey(
        "locations.District",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="emergencies",
    )
    description = models.TextField(blank=True)
    photo = models.ImageField(upload_to="sos/%Y/%m/", null=True, blank=True)
    for_self = models.BooleanField(default=True)
    patient_name = models.CharField(max_length=120, blank=True)
    patient_count = models.PositiveSmallIntegerField(default=1)
    request_ambulance = models.BooleanField(default=True)
    notify_contacts = models.BooleanField(default=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.ACTIVE)
    acknowledged_by_hospital = models.ForeignKey(
        "hospitals.Hospital",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="acknowledged_emergencies",
    )
    resolved_at = models.DateTimeField(null=True, blank=True)
    cancel_reason = models.CharField(max_length=255, blank=True)
    is_flagged_false = models.BooleanField(default=False)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            GistIndex(fields=["location"], name="emergency_loc_gist"),
            models.Index(fields=["status", "created_at"], name="emergency_status_created_idx"),
            models.Index(fields=["user", "created_at"], name="emergency_user_created_idx"),
        ]

    def can_transition_to(self, target_status: str) -> bool:
        return target_status in self.ALLOWED_TRANSITIONS.get(self.status, set())

    def __str__(self) -> str:
        return f"SOS({self.emergency_type.code}, {self.status})"


class EmergencyHospitalAlert(BaseModel):
    """Alert sent to a suitable hospital for an EmergencyRequest."""

    class Status(models.TextChoices):
        SENT = "sent", "Sent"
        SEEN = "seen", "Seen"
        ACCEPTED = "accepted", "Accepted"
        DECLINED = "declined", "Declined"
        EXPIRED = "expired", "Expired"

    emergency = models.ForeignKey(
        EmergencyRequest,
        on_delete=models.CASCADE,
        related_name="alerts",
    )
    hospital = models.ForeignKey(
        "hospitals.Hospital",
        on_delete=models.CASCADE,
        related_name="emergency_alerts",
    )
    distance_km = models.DecimalField(max_digits=6, decimal_places=2, default=0)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.SENT)
    responded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    response_note = models.CharField(max_length=255, blank=True)
    seen_at = models.DateTimeField(null=True, blank=True)
    responded_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        unique_together = ("emergency", "hospital")
        ordering = ["distance_km"]

    def __str__(self) -> str:
        return f"Alert({self.emergency_id} -> {self.hospital.name_en}: {self.status})"


class Helpline(BaseModel):
    """Statewide or district emergency helpline numbers."""

    class Category(models.TextChoices):
        AMBULANCE = "ambulance", "Ambulance"
        POLICE = "police", "Police"
        FIRE = "fire", "Fire"
        HEALTH = "health", "Health"
        WOMEN = "women", "Women"
        CHILD = "child", "Child"
        DISASTER = "disaster", "Disaster"
        POISON = "poison", "Poison"
        OTHER = "other", "Other"

    name_en = models.CharField(max_length=80)
    name_ml = models.CharField(max_length=80)
    number = models.CharField(max_length=20)
    category = models.CharField(max_length=16, choices=Category.choices)
    district = models.ForeignKey(
        "locations.District",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="helplines",
    )
    priority = models.PositiveSmallIntegerField(default=10)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["priority", "name_en"]

    def __str__(self) -> str:
        return f"{self.name_en} ({self.number})"

    def localized_name(self, language: str = "en") -> str:
        return self.name_ml if language == "ml" and self.name_ml else self.name_en
