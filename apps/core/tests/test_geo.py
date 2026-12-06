import pytest
from django.test import RequestFactory, override_settings

from apps.core.exceptions import DomainError
from apps.core.geo import (
    distance_band,
    haversine_km,
    latlng_dict,
    parse_location_query,
    point_from_latlng,
)


def test_point_from_latlng_and_latlng_dict():
    pt = point_from_latlng(11.2588, 75.7804)
    assert pt.srid == 4326
    assert pt.x == pytest.approx(75.7804)
    assert pt.y == pytest.approx(11.2588)
    assert latlng_dict(pt) == {"lat": 11.2588, "lng": 75.7804}
    assert latlng_dict(None) is None


def test_point_from_latlng_outside_kerala_raises():
    with pytest.raises(DomainError) as exc:
        point_from_latlng(28.6139, 77.2090)
    assert exc.value.code == "VALIDATION_ERROR"
    assert exc.value.status_code == 400


@override_settings(ENFORCE_KERALA_BOUNDS=False)
def test_point_from_latlng_bounds_disabled():
    pt = point_from_latlng(28.6139, 77.2090)
    assert pt.y == pytest.approx(28.6139)


def test_point_from_latlng_invalid_coordinates():
    with pytest.raises(DomainError):
        point_from_latlng(95.0, 75.0)


def test_parse_location_query():
    rf = RequestFactory()
    assert parse_location_query(rf.get("/hospitals/")) is None

    with pytest.raises(DomainError):
        parse_location_query(rf.get("/hospitals/"), required=True)

    with pytest.raises(DomainError):
        parse_location_query(rf.get("/hospitals/?lat=11.2"))

    with pytest.raises(DomainError):
        parse_location_query(rf.get("/hospitals/?lat=abc&lng=75.7"))

    pt = parse_location_query(rf.get("/hospitals/?lat=10.8505&lng=76.2711"), required=True)
    assert pt is not None
    assert pt.y == pytest.approx(10.8505)


def test_haversine_and_distance_band():
    # Kozhikode to Kochi (~180 km)
    dist = haversine_km(11.2588, 75.7804, 9.9312, 76.2673)
    assert 140.0 < dist < 170.0

    assert distance_band(None) == "unknown"
    assert distance_band(0.4) == "< 1 km"
    assert distance_band(2.1) == "1-3 km"
    assert distance_band(4.9) == "3-5 km"
    assert distance_band(8.5) == "5-10 km"
    assert distance_band(18.0) == "10-25 km"
    assert distance_band(30.0) == "25+ km"
