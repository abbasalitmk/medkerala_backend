import pytest
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from apps.core.serializers import BloodGroupField, LocationField
from apps.core.validators import validate_in_phone


@pytest.mark.parametrize("phone", ["+919847012345", "+916000000000", "+918123456789"])
def test_validate_in_phone_valid(phone):
    validate_in_phone(phone)


@pytest.mark.parametrize("phone", ["9847012345", "+915847012345", "+91984701234", "+14155552671"])
def test_validate_in_phone_invalid(phone):
    with pytest.raises(DjangoValidationError):
        validate_in_phone(phone)


def test_location_field_roundtrip(point):
    field = LocationField()
    pt = point(9.9312, 76.2673)
    assert field.to_representation(pt) == {"lat": 9.9312, "lng": 76.2673}
    parsed = field.to_internal_value({"lat": 9.9312, "lng": 76.2673})
    assert parsed.x == pytest.approx(76.2673)
    assert parsed.y == pytest.approx(9.9312)


def test_location_field_invalid():
    field = LocationField()
    with pytest.raises(serializers.ValidationError):
        field.to_internal_value({"lat": 9.9312})
    with pytest.raises(serializers.ValidationError):
        field.to_internal_value({"lat": "bad", "lng": 76.0})
    with pytest.raises(serializers.ValidationError):
        field.to_internal_value({"lat": 28.6, "lng": 77.2})


def test_blood_group_field():
    field = BloodGroupField()
    assert field.to_representation("O_NEG") == "O-"
    assert field.to_representation(None) is None
    assert field.to_internal_value("o-") == "O_NEG"
    assert field.to_internal_value("AB_POS") == "AB_POS"

    with pytest.raises(serializers.ValidationError):
        field.to_internal_value("X+")
    with pytest.raises(serializers.ValidationError):
        field.to_internal_value(123)
