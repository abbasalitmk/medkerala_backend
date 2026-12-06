from django.conf import settings
from django.contrib.gis.db import models
from django.contrib.postgres.fields import ArrayField
from django.contrib.postgres.indexes import GinIndex, GistIndex
from django.db.models import F, Q
from django.utils import timezone
from django.utils.text import slugify

from apps.core.models import BaseModel
from apps.core.serializers import BloodGroup
from apps.core.validators import validate_in_phone


class Specialty(BaseModel):
    """Medical specialty offered by hospitals."""

    name_en = models.CharField(max_length=80)
    name_ml = models.CharField(max_length=80)
    slug = models.SlugField(max_length=80, unique=True)
    icon = models.CharField(max_length=40, default="medical_services")
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name_en"]
        verbose_name_plural = "specialties"

    def __str__(self) -> str:
        return self.name_en

    def localized_name(self, language: str = "en") -> str:
        return self.name_ml if language == "ml" and self.name_ml else self.name_en


class Facility(BaseModel):
    """Hospital emergency/critical/diagnostic/antidote/blood capability."""

    class Category(models.TextChoices):
        EMERGENCY = "emergency", "Emergency"
        CRITICAL_CARE = "critical_care", "Critical care"
        DIAGNOSTIC = "diagnostic", "Diagnostic"
        ANTIDOTE = "antidote", "Antidote"
        BLOOD = "blood", "Blood"
        OTHER = "other", "Other"

    code = models.CharField(max_length=32, unique=True)
    name_en = models.CharField(max_length=80)
    name_ml = models.CharField(max_length=80)
    category = models.CharField(max_length=20, choices=Category.choices)
    is_stock_tracked = models.BooleanField(default=False)
    icon = models.CharField(max_length=40, default="local_hospital")

    class Meta:
        ordering = ["category", "name_en"]
        verbose_name_plural = "facilities"

    def __str__(self) -> str:
        return f"{self.code} – {self.name_en}"

    def localized_name(self, language: str = "en") -> str:
        return self.name_ml if language == "ml" and self.name_ml else self.name_en


class Hospital(BaseModel):
    """Registered and verified hospital in Kerala."""

    class HospitalType(models.TextChoices):
        MEDICAL_COLLEGE = "medical_college", "Medical College"
        GENERAL = "general", "General Hospital"
        DISTRICT = "district", "District Hospital"
        TALUK = "taluk", "Taluk Hospital"
        CHC = "chc", "Community Health Centre"
        PHC = "phc", "Primary Health Centre"
        FHC = "fhc", "Family Health Centre"
        ESI = "esi", "ESI Hospital"
        PRIVATE_MULTISPECIALITY = "private_multispeciality", "Private Multispeciality"
        PRIVATE = "private", "Private Hospital"
        COOPERATIVE = "cooperative", "Cooperative Hospital"
        CLINIC = "clinic", "Clinic"
        OTHER = "other", "Other"

    class Ownership(models.TextChoices):
        GOVERNMENT = "government", "Government"
        PRIVATE = "private", "Private"
        COOPERATIVE = "cooperative", "Cooperative"
        NGO = "ngo", "NGO"

    class Source(models.TextChoices):
        ADMIN = "admin", "Admin"
        CSV_IMPORT = "csv_import", "CSV import"
        HOSPITAL_PORTAL = "hospital_portal", "Hospital portal"

    name_en = models.CharField(max_length=200)
    name_ml = models.CharField(max_length=200, blank=True)
    slug = models.SlugField(max_length=220, unique=True, blank=True)
    hospital_type = models.CharField(max_length=32, choices=HospitalType.choices)
    ownership = models.CharField(max_length=16, choices=Ownership.choices)
    address_line = models.CharField(max_length=255)
    locality = models.CharField(max_length=120, blank=True)
    district = models.ForeignKey(
        "locations.District",
        on_delete=models.PROTECT,
        related_name="hospitals",
    )
    pincode = models.CharField(max_length=6, blank=True)
    location = models.PointField(geography=True, srid=4326)
    phone = models.CharField(max_length=16)
    emergency_phone = models.CharField(max_length=16, blank=True)
    alt_phones = ArrayField(models.CharField(max_length=16), default=list, blank=True)
    email = models.EmailField(blank=True)
    website = models.URLField(blank=True)
    is_24x7 = models.BooleanField(default=True)
    has_emergency_dept = models.BooleanField(default=False)
    specialties = models.ManyToManyField(Specialty, related_name="hospitals", blank=True)
    photo = models.ImageField(upload_to="hospitals/%Y/%m/", null=True, blank=True)
    is_verified = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    verified_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="verified_hospitals",
    )
    verified_at = models.DateTimeField(null=True, blank=True)
    data_updated_at = models.DateTimeField(default=timezone.now)
    source = models.CharField(max_length=24, choices=Source.choices, default=Source.ADMIN)

    class Meta:
        ordering = ["name_en"]
        indexes = [
            GistIndex(fields=["location"], name="hospital_location_gist"),
            models.Index(fields=["district", "hospital_type"], name="hospital_dist_type_idx"),
            models.Index(fields=["is_verified", "is_active"], name="hospital_ver_act_idx"),
            GinIndex(
                fields=["name_en"],
                opclasses=["gin_trgm_ops"],
                name="hospital_name_trgm_idx",
            ),
        ]

    def save(self, *args, **kwargs):
        if not self.slug:
            district_code = self.district.code if self.district_id else "kl"
            base = slugify(f"{self.name_en}-{district_code}")[:200] or "hospital"
            candidate = base
            counter = 1
            while Hospital.objects.filter(slug=candidate).exclude(pk=self.pk).exists():
                candidate = f"{base[:190]}-{counter}"
                counter += 1
            self.slug = candidate
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return self.name_en

    def localized_name(self, language: str = "en") -> str:
        return self.name_ml if language == "ml" and self.name_ml else self.name_en


class HospitalFacility(BaseModel):
    """Availability and stock quantity of a facility at a hospital."""

    hospital = models.ForeignKey(Hospital, on_delete=models.CASCADE, related_name="facilities")
    facility = models.ForeignKey(
        Facility,
        on_delete=models.PROTECT,
        related_name="hospital_facilities",
    )
    is_available = models.BooleanField(default=True)
    quantity = models.PositiveIntegerField(null=True, blank=True)
    notes = models.CharField(max_length=255, blank=True)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )

    class Meta:
        unique_together = ("hospital", "facility")
        verbose_name_plural = "hospital facilities"

    def __str__(self) -> str:
        return f"{self.hospital.name_en} – {self.facility.code}"


class BedAvailability(BaseModel):
    """Bed counts by type for a hospital."""

    class BedType(models.TextChoices):
        GENERAL = "general", "General"
        ICU = "icu", "ICU"
        NICU = "nicu", "NICU"
        PICU = "picu", "PICU"
        VENTILATOR = "ventilator", "Ventilator"
        ISOLATION = "isolation", "Isolation"
        EMERGENCY = "emergency", "Emergency"

    hospital = models.ForeignKey(Hospital, on_delete=models.CASCADE, related_name="beds")
    bed_type = models.CharField(max_length=16, choices=BedType.choices)
    total = models.PositiveIntegerField(default=0)
    available = models.PositiveIntegerField(default=0)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )

    class Meta:
        unique_together = ("hospital", "bed_type")
        constraints = [
            models.CheckConstraint(
                condition=Q(available__lte=F("total")),
                name="bed_available_lte_total",
            ),
        ]
        verbose_name_plural = "bed availabilities"

    def __str__(self) -> str:
        return f"{self.hospital.name_en} ({self.bed_type}: {self.available}/{self.total})"


class BloodStock(BaseModel):
    """Blood component stock at a hospital blood bank."""

    class Component(models.TextChoices):
        WHOLE_BLOOD = "whole_blood", "Whole blood"
        PRBC = "prbc", "PRBC"
        PLATELETS = "platelets", "Platelets"
        FFP = "ffp", "FFP"
        CRYO = "cryo", "Cryoprecipitate"

    hospital = models.ForeignKey(Hospital, on_delete=models.CASCADE, related_name="blood_stock")
    blood_group = models.CharField(max_length=8, choices=BloodGroup.choices)
    component = models.CharField(max_length=16, choices=Component.choices)
    units = models.PositiveIntegerField(default=0)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )

    class Meta:
        unique_together = ("hospital", "blood_group", "component")
        verbose_name_plural = "blood stock"

    def __str__(self) -> str:
        return f"{self.hospital.name_en} {self.blood_group} {self.component}: {self.units}"


class HospitalStaff(BaseModel):
    """Links a hospital_staff user to a single Hospital."""

    class StaffRole(models.TextChoices):
        HOSPITAL_ADMIN = "hospital_admin", "Hospital Admin"
        ER_STAFF = "er_staff", "ER Staff"

    hospital = models.ForeignKey(Hospital, on_delete=models.CASCADE, related_name="staff")
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="hospital_membership",
    )
    staff_role = models.CharField(
        max_length=24,
        choices=StaffRole.choices,
        default=StaffRole.ER_STAFF,
    )
    receives_sos_alerts = models.BooleanField(default=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        verbose_name_plural = "hospital staff"

    def __str__(self) -> str:
        return f"{self.user} @ {self.hospital.name_en} ({self.staff_role})"


__all__ = [
    "BedAvailability",
    "BloodStock",
    "Facility",
    "Hospital",
    "HospitalFacility",
    "HospitalStaff",
    "Specialty",
    "validate_in_phone",
]
