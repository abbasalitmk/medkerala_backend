from django.contrib import admin
from django.contrib.gis.admin import GISModelAdmin

from apps.donors.models import BloodRequest, Donation, DonorProfile, DonorResponse


@admin.register(DonorProfile)
class DonorProfileAdmin(GISModelAdmin):
    list_display = (
        "user",
        "blood_group",
        "district",
        "is_available",
        "next_eligible_date",
        "total_donations",
        "is_verified",
    )
    list_filter = ("blood_group", "district", "is_available", "is_verified")
    search_fields = ("user__full_name", "user__phone")


@admin.register(Donation)
class DonationAdmin(admin.ModelAdmin):
    list_display = ("donor", "donated_on", "hospital", "units", "is_verified")
    list_filter = ("is_verified", "donated_on")


@admin.register(BloodRequest)
class BloodRequestAdmin(GISModelAdmin):
    list_display = (
        "patient_name",
        "blood_group",
        "component",
        "units_needed",
        "units_fulfilled",
        "urgency",
        "status",
        "district",
        "notified_count",
    )
    list_filter = ("status", "urgency", "blood_group", "district")
    search_fields = ("patient_name", "contact_name", "contact_phone")


@admin.register(DonorResponse)
class DonorResponseAdmin(admin.ModelAdmin):
    list_display = ("blood_request", "donor", "status", "distance_km", "responded_at")
    list_filter = ("status",)
