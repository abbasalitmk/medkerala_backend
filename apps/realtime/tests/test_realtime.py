import pytest
from channels.db import database_sync_to_async
from channels.testing import WebsocketCommunicator
from django.contrib.gis.geos import Point
from django.utils import timezone

from apps.accounts.models import User
from apps.accounts.services import issue_jwt_pair
from apps.accounts.tests.factories import DistrictFactory, UserFactory
from apps.ambulances.models import Ambulance, AmbulanceProvider, AmbulanceTrip
from config.asgi import application

ORIGIN_HEADERS = [(b"origin", b"http://localhost")]


@pytest.mark.asyncio
@pytest.mark.django_db(transaction=True)
async def test_ws_auth_ping_pong_and_consumers():
    # Unauthenticated connection closed with 4401
    unauth = WebsocketCommunicator(
        application,
        "/ws/v1/notifications/",
        headers=ORIGIN_HEADERS,
    )
    connected, close_code = await unauth.connect()
    assert not connected
    assert close_code == 4401
    await unauth.disconnect()

    # Authenticated citizen connects to /ws/v1/notifications/, receives unread.count & pong
    user = await database_sync_to_async(UserFactory)(role=User.Role.CITIZEN)
    tokens = await database_sync_to_async(issue_jwt_pair)(user)
    comm = WebsocketCommunicator(
        application,
        f"/ws/v1/notifications/?token={tokens['access']}",
        headers=ORIGIN_HEADERS,
    )
    connected, _ = await comm.connect()
    assert connected is True
    first = await comm.receive_json_from()
    assert first["type"] == "unread.count"
    await comm.send_json_to({"type": "ping"})
    pong = await comm.receive_json_from()
    assert pong["type"] == "pong"
    await comm.disconnect()

    # Citizen forbidden from admin dashboard WS (4403)
    admin_denied = WebsocketCommunicator(
        application,
        f"/ws/v1/dashboard/admin/?token={tokens['access']}",
        headers=ORIGIN_HEADERS,
    )
    ok_denied, code_denied = await admin_denied.connect()
    assert not ok_denied
    assert code_denied == 4403
    await admin_denied.disconnect()

    # Admin connects cleanly to /ws/v1/dashboard/admin/
    admin_user = await database_sync_to_async(UserFactory)(role=User.Role.ADMIN)
    admin_tokens = await database_sync_to_async(issue_jwt_pair)(admin_user)
    admin_ws = WebsocketCommunicator(
        application,
        f"/ws/v1/dashboard/admin/?token={admin_tokens['access']}",
        headers=ORIGIN_HEADERS,
    )
    ok_admin, _ = await admin_ws.connect()
    assert ok_admin is True
    await admin_ws.disconnect()

    # Driver and trip tracking WS relay
    ekm = await database_sync_to_async(DistrictFactory)(code="EKM")
    provider = await database_sync_to_async(AmbulanceProvider.objects.create)(
        name="WS EMS",
        district=ekm,
        phone="+914842301081",
        address="Kochi",
        is_verified=True,
        is_active=True,
    )
    driver = await database_sync_to_async(UserFactory)(role=User.Role.AMBULANCE_DRIVER)
    amb = await database_sync_to_async(Ambulance.objects.create)(
        provider=provider,
        registration_number="KL-07-WS-9999",
        driver=driver,
        status=Ambulance.Status.ON_TRIP,
        current_location=Point(76.27, 9.98, srid=4326),
        last_location_at=timezone.now(),
        is_verified=True,
        is_active=True,
    )
    trip = await database_sync_to_async(AmbulanceTrip.objects.create)(
        requester=user,
        ambulance=amb,
        driver=driver,
        pickup_location=Point(76.27, 9.98, srid=4326),
        pickup_address="Kochi",
        status=AmbulanceTrip.Status.EN_ROUTE_PICKUP,
    )

    trip_ws = WebsocketCommunicator(
        application,
        f"/ws/v1/trips/{trip.id}/?token={tokens['access']}",
        headers=ORIGIN_HEADERS,
    )
    ok_trip, _ = await trip_ws.connect()
    assert ok_trip is True
    snap = await trip_ws.receive_json_from()
    assert snap["type"] == "trip.status"

    driver_tokens = await database_sync_to_async(issue_jwt_pair)(driver)
    driver_ws = WebsocketCommunicator(
        application,
        f"/ws/v1/driver/?token={driver_tokens['access']}",
        headers=ORIGIN_HEADERS,
    )
    ok_drv, _ = await driver_ws.connect()
    assert ok_drv is True
    await driver_ws.send_json_to(
        {
            "type": "location.update",
            "data": {"lat": 9.985, "lng": 76.275, "heading": 90, "speed_kmh": 40, "accuracy_m": 10},
        }
    )
    loc_evt = await trip_ws.receive_json_from()
    assert loc_evt["type"] == "ambulance.location"
    assert loc_evt["data"]["lat"] == pytest.approx(9.985)

    await driver_ws.disconnect()
    await trip_ws.disconnect()
