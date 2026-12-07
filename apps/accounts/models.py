from django.conf import settings
from django.contrib.auth.models import AbstractBaseUser, PermissionsMixin
from django.contrib.gis.db import models
from django.contrib.postgres.indexes import GistIndex
from django.db.models import Q

from apps.accounts.managers import UserManager
from apps.core.models import BaseModel
from apps.core.validators import validate_in_phone


class User(AbstractBaseUser, PermissionsMixin, BaseModel):
    """Custom Med Kerala user identified by E.164 phone (or email for staff/admin)."""

    class Role(models.TextChoices):
        CITIZEN = "citizen", "Citizen"
        AMBULANCE_DRIVER = "ambulance_driver", "Ambulance driver"
        HOSPITAL_STAFF = "hospital_staff", "Hospital staff"
        PROVIDER_STAFF = "provider_staff", "Provider staff"
        ADMIN = "admin", "Platform admin"

    class Gender(models.TextChoices):
        MALE = "male", "Male"
        FEMALE = "female", "Female"
        OTHER = "other", "Other"
        PREFER_NOT = "prefer_not", "Prefer not to say"

    class Language(models.TextChoices):
        EN = "en", "English"
        ML = "ml", "Malayalam"

    phone = models.CharField(
        max_length=16,
        unique=True,
        null=True,
        blank=True,
        validators=[validate_in_phone],
    )
    email = models.EmailField(unique=True, null=True, blank=True)
    full_name = models.CharField(max_length=120, blank=True)
    role = models.CharField(max_length=24, choices=Role.choices, default=Role.CITIZEN)
    gender = models.CharField(max_length=16, choices=Gender.choices, null=True, blank=True)
    date_of_birth = models.DateField(null=True, blank=True)
    district = models.ForeignKey(
        "locations.District",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="users",
    )
    preferred_language = models.CharField(
        max_length=4,
        choices=Language.choices,
        default=Language.EN,
    )
    avatar = models.ImageField(upload_to="avatars/%Y/%m/", null=True, blank=True)
    firebase_uid = models.CharField(max_length=128, unique=True, null=True, blank=True)
    device_id = models.CharField(max_length=128, unique=True, null=True, blank=True)
    is_guest = models.BooleanField(default=False)
    is_phone_verified = models.BooleanField(default=False)
    is_profile_complete = models.BooleanField(default=False)
    last_known_location = models.PointField(geography=True, srid=4326, null=True, blank=True)
    last_location_at = models.DateTimeField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)
    is_sos_blocked = models.BooleanField(default=False)
    deleted_at = models.DateTimeField(null=True, blank=True)
    date_joined = models.DateTimeField(auto_now_add=True)

    objects = UserManager()

    USERNAME_FIELD = "phone"
    REQUIRED_FIELDS = []

    class Meta:
        indexes = [
            models.Index(fields=["role"], name="accounts_user_role_idx"),
            GistIndex(fields=["last_known_location"], name="accounts_user_loc_gist"),
        ]

    def __str__(self) -> str:
        if self.full_name:
            return self.full_name
        if self.phone:
            return self.phone
        if self.email:
            return self.email
        if self.device_id:
            return f"Guest ({self.device_id[:8]})"
        return str(self.id)

    @property
    def is_driver(self) -> bool:
        return self.role == self.Role.AMBULANCE_DRIVER

    @property
    def is_hospital_staff(self) -> bool:
        return self.role == self.Role.HOSPITAL_STAFF

    @property
    def is_provider_staff(self) -> bool:
        return self.role == self.Role.PROVIDER_STAFF

    @property
    def is_platform_admin(self) -> bool:
        return self.role == self.Role.ADMIN or self.is_superuser

    @property
    def is_donor(self) -> bool:
        donor = getattr(self, "donor_profile", None)
        return donor is not None and donor.consent_given_at is not None


class EmergencyContact(BaseModel):
    """User emergency contacts notified on SOS (max 5 per user)."""

    class Relation(models.TextChoices):
        PARENT = "parent", "Parent"
        SPOUSE = "spouse", "Spouse"
        SIBLING = "sibling", "Sibling"
        CHILD = "child", "Child"
        FRIEND = "friend", "Friend"
        RELATIVE = "relative", "Relative"
        OTHER = "other", "Other"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="emergency_contacts",
    )
    name = models.CharField(max_length=120)
    phone = models.CharField(max_length=16, validators=[validate_in_phone])
    relation = models.CharField(max_length=16, choices=Relation.choices, default=Relation.OTHER)
    is_primary = models.BooleanField(default=False)

    class Meta:
        ordering = ["-is_primary", "created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["user"],
                condition=Q(is_primary=True),
                name="unique_primary_emergency_contact_per_user",
            )
        ]

    def __str__(self) -> str:
        return f"{self.name} ({self.phone})"


class Device(BaseModel):
    """Registered FCM device token for push notifications."""

    class Platform(models.TextChoices):
        ANDROID = "android", "Android"
        IOS = "ios", "iOS"
        WEB = "web", "Web"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="devices",
    )
    fcm_token = models.TextField(unique=True)
    device_id = models.CharField(max_length=128, blank=True, db_index=True)
    platform = models.CharField(max_length=12, choices=Platform.choices)
    app_version = models.CharField(max_length=20, blank=True)
    device_model = models.CharField(max_length=80, blank=True)
    is_active = models.BooleanField(default=True)
    last_seen_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-last_seen_at"]

    def __str__(self) -> str:
        return f"{self.platform}:{self.user_id}"
