from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.contrib.gis.admin import GISModelAdmin

from apps.accounts.models import Device, EmergencyContact, User


class EmergencyContactInline(admin.TabularInline):
    model = EmergencyContact
    extra = 0


class DeviceInline(admin.TabularInline):
    model = Device
    extra = 0
    readonly_fields = ("last_seen_at",)


@admin.register(User)
class UserAdmin(GISModelAdmin, BaseUserAdmin):
    list_display = (
        "phone",
        "email",
        "full_name",
        "role",
        "district",
        "is_active",
        "is_sos_blocked",
    )
    list_filter = ("role", "district", "is_active", "is_sos_blocked", "preferred_language")
    search_fields = ("phone", "email", "full_name")
    ordering = ("-date_joined",)
    inlines = [EmergencyContactInline, DeviceInline]

    fieldsets = (
        (None, {"fields": ("phone", "email", "password")}),
        (
            "Profile",
            {
                "fields": (
                    "full_name",
                    "role",
                    "gender",
                    "date_of_birth",
                    "district",
                    "preferred_language",
                    "avatar",
                    "last_known_location",
                    "last_location_at",
                )
            },
        ),
        (
            "Verification & Flags",
            {
                "fields": (
                    "firebase_uid",
                    "is_phone_verified",
                    "is_profile_complete",
                    "is_sos_blocked",
                    "deleted_at",
                )
            },
        ),
        (
            "Permissions",
            {
                "fields": (
                    "is_active",
                    "is_staff",
                    "is_superuser",
                    "groups",
                    "user_permissions",
                )
            },
        ),
    )

    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": (
                    "phone",
                    "email",
                    "full_name",
                    "role",
                    "password1",
                    "password2",
                ),
            },
        ),
    )


@admin.register(EmergencyContact)
class EmergencyContactAdmin(admin.ModelAdmin):
    list_display = ("name", "phone", "relation", "user", "is_primary")
    list_filter = ("relation", "is_primary")
    search_fields = ("name", "phone", "user__phone")


@admin.register(Device)
class DeviceAdmin(admin.ModelAdmin):
    list_display = ("user", "platform", "app_version", "is_active", "last_seen_at")
    list_filter = ("platform", "is_active")
    search_fields = ("user__phone", "fcm_token")
