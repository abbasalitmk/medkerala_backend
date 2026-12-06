from typing import Any

from django.contrib.gis.geos import Point
from django.db import models
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.core.exceptions import DomainError
from apps.core.geo import latlng_dict, point_from_latlng


class BloodGroup(models.TextChoices):
    """Canonical DB blood group codes mapped to API display labels."""

    A_POS = "A_POS", "A+"
    A_NEG = "A_NEG", "A-"
    B_POS = "B_POS", "B+"
    B_NEG = "B_NEG", "B-"
    AB_POS = "AB_POS", "AB+"
    AB_NEG = "AB_NEG", "AB-"
    O_POS = "O_POS", "O+"
    O_NEG = "O_NEG", "O-"


BLOOD_GROUP_DISPLAY_TO_DB: dict[str, str] = {label: value for value, label in BloodGroup.choices}
BLOOD_GROUP_DB_TO_DISPLAY: dict[str, str] = dict(BloodGroup.choices)


@extend_schema_field(
    {
        "type": "object",
        "properties": {
            "lat": {"type": "number", "format": "double"},
            "lng": {"type": "number", "format": "double"},
        },
        "required": ["lat", "lng"],
    }
)
class LocationField(serializers.Field):
    """Serialize PostGIS Point <-> {'lat': float, 'lng': float}."""

    default_error_messages = {
        "invalid_format": "Location must be an object with 'lat' and 'lng' numbers.",
    }

    def __init__(self, *, check_bounds: bool = True, **kwargs: Any) -> None:
        self.check_bounds = check_bounds
        super().__init__(**kwargs)

    def to_representation(self, value: Point | None) -> dict[str, float] | None:
        return latlng_dict(value)

    def to_internal_value(self, data: Any) -> Point:
        if not isinstance(data, dict) or "lat" not in data or "lng" not in data:
            self.fail("invalid_format")

        try:
            lat = float(data["lat"])
            lng = float(data["lng"])
        except (TypeError, ValueError):
            self.fail("invalid_format")

        try:
            return point_from_latlng(lat, lng, check_bounds=self.check_bounds)
        except DomainError as exc:
            raise serializers.ValidationError(exc.details.get("location", exc.message)) from exc


@extend_schema_field(OpenApiTypes.STR)
class BloodGroupField(serializers.Field):
    """Serialize DB blood group enum (A_POS) <-> API display string (A+)."""

    default_error_messages = {
        "invalid": "Invalid blood group. Expected one of: A+, A-, B+, B-, AB+, AB-, O+, O-.",
    }

    def to_representation(self, value: str | None) -> str | None:
        if value is None:
            return None
        return BLOOD_GROUP_DB_TO_DISPLAY.get(value, value)

    def to_internal_value(self, data: Any) -> str:
        if not isinstance(data, str):
            self.fail("invalid")
        cleaned = data.strip().upper()
        if cleaned in BLOOD_GROUP_DISPLAY_TO_DB:
            return BLOOD_GROUP_DISPLAY_TO_DB[cleaned]
        if cleaned in BLOOD_GROUP_DB_TO_DISPLAY:
            return cleaned
        self.fail("invalid")
