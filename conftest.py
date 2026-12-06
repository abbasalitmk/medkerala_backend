from collections.abc import Callable

import pytest
from django.contrib.auth import get_user_model
from django.contrib.gis.geos import Point
from rest_framework.test import APIClient


@pytest.fixture
def api_client() -> APIClient:
    """Return an unauthenticated DRF APIClient."""
    return APIClient()


@pytest.fixture
def user(db):
    """Create and return a baseline user for tests."""
    user_model = get_user_model()
    if user_model.USERNAME_FIELD == "phone":
        return user_model.objects.create_user(phone="+919847000001", full_name="Test User")
    return user_model.objects.create_user(username="testuser", password="testpassword123")


@pytest.fixture
def auth_client() -> Callable[[object], APIClient]:
    """Return a factory that authenticates an APIClient as a given user."""

    def _make_client(target_user) -> APIClient:
        client = APIClient()
        client.force_authenticate(user=target_user)
        return client

    return _make_client


@pytest.fixture
def point() -> Callable[[float, float], Point]:
    """Return a factory creating WGS84 Point(lng, lat) from (lat, lng)."""

    def _make_point(lat: float, lng: float) -> Point:
        return Point(x=lng, y=lat, srid=4326)

    return _make_point
