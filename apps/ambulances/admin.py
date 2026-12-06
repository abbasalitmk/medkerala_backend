from django.contrib import admin
from django.contrib.gis.admin import GISModelAdmin

from apps.ambulances.models import (
    Ambulance,
    AmbulanceProvider,
    AmbulanceTrip,
    ProviderStaff,
    TripLocationLog,
    TripOffer,
)


class AmbulanceInline(admin.TabularInline):
    model = Ambulance
    extra = 0


class ProviderStaffInline(admin.TabularInline):
    model = ProviderStaff
    extra = 0


@admin.register(AmbulanceProvider)
class AmbulanceProviderAdmin(admin.ModelAdmin):
    list_display = ("name", "provider_type", "district", "phone", "is_verified", "is_active")
    list_filter = ("provider_type", "district", "is_verified", "is_active")
    search_fields = ("name", "phone", "license_number")
    inlines = [AmbulanceInline, ProviderStaffInline]


@admin.register(Ambulance)
class AmbulanceAdmin(GISModelAdmin):
    list_display = (
        "registration_number",
        "vehicle_type",
        "provider",
        "driver",
        "status",
        "is_verified",
        "is_active",
    )
    list_filter = ("vehicle_type", "status", "is_verified", "is_active")
    search_fields = ("registration_number", "provider__name", "driver__phone")


@admin.register(AmbulanceTrip)
class AmbulanceTripAdmin(GISModelAdmin):
    list_display = (
        "id",
        "requester",
        "ambulance",
        "vehicle_type",
        "status",
        "dispatch_round",
        "rating",
        "created_at",
    )
    list_filter = ("status", "vehicle_type")
    search_fields = ("requester__phone", "pickup_address", "patient_name")


@admin.register(TripOffer)
class TripOfferAdmin(admin.ModelAdmin):
    list_display = ("trip", "ambulance", "round_no", "status", "expires_at")
    list_filter = ("status", "round_no")


@admin.register(TripLocationLog)
class TripLocationLogAdmin(GISModelAdmin):
    list_display = ("trip", "speed_kmh", "heading", "recorded_at")
