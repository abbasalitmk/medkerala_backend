from django.utils.translation import get_language
from rest_framework import serializers

from apps.core.serializers import LocationField
from apps.locations.models import District


class DistrictSerializer(serializers.ModelSerializer):
    name = serializers.SerializerMethodField()
    centroid = LocationField(read_only=True)

    class Meta:
        model = District
        fields = ("id", "code", "name", "name_en", "name_ml", "centroid")

    def get_name(self, obj: District) -> str:
        lang = get_language() or "en"
        return obj.localized_name(lang[:2])


class DistrictMiniSerializer(serializers.ModelSerializer):
    name = serializers.SerializerMethodField()

    class Meta:
        model = District
        fields = ("id", "code", "name")

    def get_name(self, obj: District) -> str:
        lang = get_language() or "en"
        return obj.localized_name(lang[:2])
