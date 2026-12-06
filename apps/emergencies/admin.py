from django.contrib import admin
from django.contrib.gis.admin import GISModelAdmin

from apps.emergencies.models import (
    EmergencyHospitalAlert,
    EmergencyRequest,
    EmergencyType,
    Helpline,
)


@admin.register(EmergencyType)
class EmergencyTypeAdmin(admin.ModelAdmin):
    list_display = (
        "code",
        "name_en",
        "recommended_vehicle_type",
        "priority",
        "content_version",
        "is_active",
    )
    list_filter = ("recommended_vehicle_type", "is_active")
    search_fields = ("code", "name_en", "name_ml")

    def save_model(self, request, obj, form, change):
        if change:
            obj.content_version += 1
        super().save_model(request, obj, form, change)


@admin.register(EmergencyRequest)
class EmergencyRequestAdmin(GISModelAdmin):
    list_display = (
        "id",
        "emergency_type",
        "user",
        "status",
        "district",
        "acknowledged_by_hospital",
        "is_flagged_false",
        "created_at",
    )
    list_filter = ("status", "emergency_type", "is_flagged_false", "district")
    search_fields = ("user__phone", "patient_name", "address")


@admin.register(EmergencyHospitalAlert)
class EmergencyHospitalAlertAdmin(admin.ModelAdmin):
    list_display = ("emergency", "hospital", "status", "distance_km", "responded_at")
    list_filter = ("status",)


@admin.register(Helpline)
class HelplineAdmin(admin.ModelAdmin):
    list_display = ("name_en", "number", "category", "district", "priority", "is_active")
    list_filter = ("category", "district", "is_active")
    search_fields = ("name_en", "name_ml", "number")
