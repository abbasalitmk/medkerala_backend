from django.conf import settings
from django.db import models

from apps.core.models import BaseModel


class NotificationPreference(BaseModel):
    """Per-user push notification category preferences."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="notification_preference",
    )
    blood_requests = models.BooleanField(default=True)
    broadcasts = models.BooleanField(default=True)
    trip_updates = models.BooleanField(default=True)

    def __str__(self) -> str:
        return f"Prefs({self.user_id})"


class Notification(BaseModel):
    """In-app + push notification record per user."""

    class Type(models.TextChoices):
        BLOOD_REQUEST_MATCH = "blood_request_match", "Blood request match"
        BLOOD_REQUEST_RESPONSE = "blood_request_response", "Blood request response"
        BLOOD_REQUEST_CLOSED = "blood_request_closed", "Blood request closed"
        TRIP_OFFER = "trip_offer", "Trip offer"
        TRIP_STATUS = "trip_status", "Trip status"
        EMERGENCY_STATUS = "emergency_status", "Emergency status"
        EMERGENCY_HOSPITAL_RESPONSE = (
            "emergency_hospital_response",
            "Emergency hospital response",
        )
        EMERGENCY_CONTACT_ALERT = "emergency_contact_alert", "Emergency contact alert"
        BROADCAST = "broadcast", "Broadcast"
        SYSTEM = "system", "System"

    class Priority(models.TextChoices):
        CRITICAL = "critical", "Critical"
        HIGH = "high", "High"
        NORMAL = "normal", "Normal"

    class PushStatus(models.TextChoices):
        PENDING = "pending", "Pending"
        SENT = "sent", "Sent"
        FAILED = "failed", "Failed"
        SKIPPED = "skipped", "Skipped"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="notifications",
    )
    type = models.CharField(max_length=40, choices=Type.choices)
    title = models.CharField(max_length=160)
    body = models.CharField(max_length=500)
    data = models.JSONField(default=dict, blank=True)
    priority = models.CharField(max_length=12, choices=Priority.choices, default=Priority.NORMAL)
    is_read = models.BooleanField(default=False)
    read_at = models.DateTimeField(null=True, blank=True)
    push_status = models.CharField(
        max_length=12,
        choices=PushStatus.choices,
        default=PushStatus.PENDING,
    )

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(
                fields=["user", "is_read", "-created_at"],
                name="notif_user_read_created_idx",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.type} -> {self.user_id}"


class Broadcast(BaseModel):
    """Admin broadcast notification campaign."""

    class Audience(models.TextChoices):
        ALL = "all", "All active users"
        DISTRICT = "district", "Users in district"
        DONORS_GROUP = "donors_group", "Donors by blood group"
        DRIVERS = "drivers", "Ambulance drivers"
        HOSPITAL_STAFF = "hospital_staff", "Hospital staff"

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        SENDING = "sending", "Sending"
        SENT = "sent", "Sent"
        FAILED = "failed", "Failed"

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="broadcasts",
    )
    title = models.CharField(max_length=160)
    body = models.CharField(max_length=500)
    title_ml = models.CharField(max_length=160, blank=True)
    body_ml = models.CharField(max_length=500, blank=True)
    audience = models.CharField(max_length=24, choices=Audience.choices, default=Audience.ALL)
    district = models.ForeignKey(
        "locations.District",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    blood_group = models.CharField(max_length=8, blank=True)
    sent_count = models.PositiveIntegerField(default=0)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.DRAFT)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.title} ({self.audience})"
