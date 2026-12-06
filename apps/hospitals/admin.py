from django.contrib import admin
from django.contrib.gis.admin import GISModelAdmin

from apps.hospitals.models import (
    BedAvailability,
    BloodStock,
    Facility,
    Hospital,
    HospitalFacility,
    HospitalStaff,
    Specialty,
)


class HospitalFacilityInline(admin.TabularInline):
    model = HospitalFacility
    extra = 0


class BedAvailabilityInline(admin.TabularInline):
    model = BedAvailability
    extra = 0


class BloodStockInline(admin.TabularInline):
    model = BloodStock
    extra = 0


class HospitalStaffInline(admin.TabularInline):
    model = HospitalStaff
    extra = 0


@admin.register(Specialty)
class SpecialtyAdmin(admin.ModelAdmin):
    list_display = ("name_en", "slug", "is_active")
    list_filter = ("is_active",)
    search_fields = ("name_en", "name_ml", "slug")


@admin.register(Facility)
class FacilityAdmin(admin.ModelAdmin):
    list_display = ("code", "name_en", "category", "is_stock_tracked")
    list_filter = ("category", "is_stock_tracked")
    search_fields = ("code", "name_en", "name_ml")


@admin.register(Hospital)
class HospitalAdmin(GISModelAdmin):
    list_display = (
        "name_en",
        "district",
        "hospital_type",
        "ownership",
        "is_24x7",
        "has_emergency_dept",
        "is_verified",
        "is_active",
    )
    list_filter = (
        "district",
        "hospital_type",
        "ownership",
        "is_verified",
        "is_active",
        "is_24x7",
        "has_emergency_dept",
    )
    search_fields = ("name_en", "name_ml", "locality", "phone")
    inlines = [
        HospitalFacilityInline,
        BedAvailabilityInline,
        BloodStockInline,
        HospitalStaffInline,
    ]
