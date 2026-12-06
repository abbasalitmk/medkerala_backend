from unittest.mock import MagicMock, patch

import pytest
from django.contrib.gis.geos import Point
from django.utils import timezone

from apps.accounts.models import User
from apps.accounts.tests.factories import DistrictFactory, UserFactory
from apps.ambulances.models import Ambulance, AmbulanceProvider, AmbulanceTrip, TripOffer
from apps.ambulances.services import (
    mark_stale_ambulances_offline,
    purge_old_location_logs,
    run_expire_round,
)
from apps.core.maps import compute_route, reverse_geocode
from apps.hospitals.tests.factories import HospitalFactory


@pytest.mark.django_db
def test_ambulance_booking_dispatch_driver_lifecycle_and_rating(
    auth_client,
    django_capture_on_commit_callbacks,
):
    ekm = DistrictFactory(code="EKM")
    hosp = HospitalFactory(district=ekm, location=Point(76.2804, 9.9746, srid=4326))
    provider = AmbulanceProvider.objects.create(
        name="Kochi Rapid EMS",
        district=ekm,
        phone="+914842301080",
        address="Kaloor",
        is_verified=True,
        is_active=True,
    )
    driver1 = UserFactory(role=User.Role.AMBULANCE_DRIVER, full_name="Driver One")
    driver2 = UserFactory(role=User.Role.AMBULANCE_DRIVER, full_name="Driver Two")
    amb1 = Ambulance.objects.create(
        provider=provider,
        registration_number="kl 07 ab 1234",
        vehicle_type=Ambulance.VehicleType.ALS,
        driver=driver1,
        status=Ambulance.Status.AVAILABLE,
        current_location=Point(76.2700, 9.9820, srid=4326),
        last_location_at=timezone.now(),
        is_verified=True,
        is_active=True,
    )
    assert amb1.registration_number == "KL-07-AB-1234"

    amb2 = Ambulance.objects.create(
        provider=provider,
        registration_number="KL-07-AB-5678",
        vehicle_type=Ambulance.VehicleType.ALS,
        driver=driver2,
        status=Ambulance.Status.AVAILABLE,
        current_location=Point(76.2750, 9.9840, srid=4326),
        last_location_at=timezone.now(),
        is_verified=True,
        is_active=True,
    )

    citizen = UserFactory()
    c_client = auth_client(citizen)

    # Nearby ambulances hides driver phone
    nearby = c_client.get("/api/v1/ambulances/nearby/?lat=9.9816&lng=76.2673&vehicle_type=als")
    assert nearby.status_code == 200
    assert len(nearby.json()) == 2
    assert "phone" not in nearby.json()[0]

    # Book trip -> triggers dispatch round 1 -> creates offers for both ambulances
    with (
        patch("apps.ambulances.tasks.expire_round.apply_async"),
        django_capture_on_commit_callbacks(execute=True),
    ):
        book = c_client.post(
            "/api/v1/ambulance-trips/",
            {
                "pickup_location": {"lat": 9.9816, "lng": 76.2673},
                "pickup_address": "Kaloor, Kochi",
                "vehicle_type": "als",
                "destination_hospital_id": str(hosp.id),
                "patient_condition": "Chest pain",
            },
            format="json",
        )
    assert book.status_code == 201
    trip_id = book.json()["id"]
    assert TripOffer.objects.filter(trip_id=trip_id, status=TripOffer.Status.PENDING).count() == 2

    # Active trip conflict on second booking
    dup_book = c_client.post(
        "/api/v1/ambulance-trips/",
        {"pickup_location": {"lat": 9.9816, "lng": 76.2673}, "pickup_address": "Kaloor"},
        format="json",
    )
    assert dup_book.status_code == 409

    # Driver 1 accepts -> wins; Driver 2 gets 409 OFFER_CLOSED
    d1_client = auth_client(driver1)
    d2_client = auth_client(driver2)
    offer1 = TripOffer.objects.get(trip_id=trip_id, ambulance=amb1)
    offer2 = TripOffer.objects.get(trip_id=trip_id, ambulance=amb2)

    acc1 = d1_client.post(f"/api/v1/driver/offers/{offer1.id}/accept/")
    assert acc1.status_code == 200
    assert acc1.json()["status"] == "accepted"

    acc2 = d2_client.post(f"/api/v1/driver/offers/{offer2.id}/accept/")
    assert acc2.status_code == 409

    # Driver cannot go offline while on_trip
    off = d1_client.post("/api/v1/driver/status/", {"status": "offline"}, format="json")
    assert off.status_code == 400

    # Invalid transition (accepted -> completed directly) fails
    bad_tr = d1_client.post(
        f"/api/v1/driver/trips/{trip_id}/status/",
        {"status": "completed"},
        format="json",
    )
    assert bad_tr.status_code == 400

    # Valid state machine progression
    for nxt in ["en_route_pickup", "arrived_pickup", "en_route_destination", "completed"]:
        res = d1_client.post(
            f"/api/v1/driver/trips/{trip_id}/status/",
            {"status": nxt},
            format="json",
        )
        assert res.status_code == 200
        assert res.json()["status"] == nxt

    # Ambulance returned to available
    amb1.refresh_from_db()
    assert amb1.status == Ambulance.Status.AVAILABLE

    # Requester rates completed trip once
    rate = c_client.post(
        f"/api/v1/ambulance-trips/{trip_id}/rate/",
        {"rating": 5, "comment": "Very fast response"},
        format="json",
    )
    assert rate.status_code == 200
    assert rate.json()["rating"] == 5

    # Cleanup jobs smoke
    assert purge_old_location_logs(days=90) == 0
    assert mark_stale_ambulances_offline(minutes=10) == 0


@pytest.mark.django_db
def test_maps_fallback_and_expire_round():
    DistrictFactory(code="EKM")
    route = compute_route(Point(76.2673, 9.9816, srid=4326), Point(76.3419, 10.0159, srid=4326))
    assert route.distance_km > 0
    assert route.duration_s >= 60

    geo = reverse_geocode(9.9816, 76.2673)
    assert geo["district"]["code"] == "EKM"

    citizen = UserFactory()
    trip = AmbulanceTrip.objects.create(
        requester=citizen,
        pickup_location=Point(76.2673, 9.9816, srid=4326),
        pickup_address="Kochi",
        status=AmbulanceTrip.Status.SEARCHING,
        dispatch_round=2,
    )
    with patch("apps.notifications.fcm.get_firebase_app", return_value=MagicMock()):
        run_expire_round(str(trip.id), 2)
    trip.refresh_from_db()
    assert trip.status == AmbulanceTrip.Status.NO_AMBULANCE_FOUND
