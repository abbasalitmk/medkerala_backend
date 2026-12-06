from django.contrib import admin
from django.core.cache import cache

from apps.core.models import AppSetting


@admin.register(AppSetting)
class AppSettingAdmin(admin.ModelAdmin):
    list_display = (
        "min_version_android",
        "min_version_ios",
        "latest_version_android",
        "latest_version_ios",
        "feature_sms_alerts",
        "feature_sos_photo",
    )

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        cache.delete("core:app_config")
        cache.delete("core:min_versions")
