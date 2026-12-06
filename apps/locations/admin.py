from django.contrib import admin
from django.contrib.gis.admin import GISModelAdmin

from apps.locations.models import District


@admin.register(District)
class DistrictAdmin(GISModelAdmin):
    list_display = ("code", "name_en", "name_ml", "sort_order")
    search_fields = ("code", "name_en", "name_ml")
    ordering = ("sort_order",)
