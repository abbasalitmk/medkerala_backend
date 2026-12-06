from datetime import date
from unittest.mock import MagicMock, patch

import pytest
from django.contrib.gis.geos import Point
from django.utils import timezone

from apps.accounts.models import Device
from apps.accounts.tests.factories import DistrictFactory, UserFactory
from apps.donors.compatibility import compatible_donor_groups
from apps.donors.eligibility import check_eligibility
from apps.donors.models import BloodRequest, Donation, DonorProfile
from apps.donors.services import expire_overdue_blood_requests, match_donors_and_notify
from apps.notifications.models import Notification


def test_blood_compatibility_tables():
    assert compatible_donor_groups("O_NEG") == ["O_NEG"]
    assert compatible_donor_groups("AB_POS") == [
        "AB_POS",
        "AB_NEG",
        "A_POS",
        "A_NEG",
        "B_POS",
        "B_NEG",
        "O_POS",
        "O_NEG",
    ]
    assert set(compatible_donor_groups("O_POS", component="ffp")) == {
        "A_POS",
        "A_NEG",
        "B_POS",
        "B_NEG",
        "AB_POS",
        "AB_NEG",
        "O_POS",
        "O_NEG",
    }


def test_donor_eligibility_rules():
    today = date(2026, 12, 6)
    u_missing = UserFactory.build(date_of_birth=None)
    assert "missing_dob" in check_eligibility(u_missing, weight_kg=60, today=today).reasons

    u_young = UserFactory.build(date_of_birth=date(2010, 1, 1), gender="male")
    assert "age_below_18" in check_eligibility(u_young, weight_kg=60, today=today).reasons

    u_male = UserFactory.build(date_of_birth=date(1995, 5, 1), gender="male")
    res_recent = check_eligibility(
        u_male,
        weight_kg=65,
        last_donation_date=date(2026, 10, 1),
        today=today,
    )
    assert res_recent.is_eligible is False
    assert "recent_donation" in res_recent.reasons

    res_ok = check_eligibility(
        u_male,
        weight_kg=65,
        last_donation_date=date(2026, 8, 1),
        today=today,
    )
    assert res_ok.is_eligible is True


@pytest.mark.django_db
def test_blood_flow_end_to_end_and_privacy(auth_client, django_capture_on_commit_callbacks):
    ekm = DistrictFactory(code="EKM")
    requester = UserFactory(
        full_name="Suresh Nair",
        date_of_birth=date(1990, 1, 1),
        gender="male",
        district=ekm,
    )
    donor_user = UserFactory(
        full_name="Rahul Menon",
        phone="+919847088881",
        date_of_birth=date(1994, 4, 10),
        gender="male",
        district=ekm,
        last_known_location=Point(76.2700, 9.9820, srid=4326),
    )
    Device.objects.create(user=donor_user, fcm_token="donor-fcm-1", platform="android")

    d_client = auth_client(donor_user)
    reg_resp = d_client.post(
        "/api/v1/donors/me/",
        {
            "blood_group": "O-",
            "weight_kg": 68,
            "consent": True,
            "location": {"lat": 9.9820, "lng": 76.2700},
        },
        format="json",
    )
    assert reg_resp.status_code == 201
    assert reg_resp.json()["is_eligible"] is True

    # Privacy-safe donor search must NOT contain phone or last name
    r_client = auth_client(requester)
    search_resp = r_client.get("/api/v1/donors/search/?blood_group=O-&lat=9.9816&lng=76.2673")
    assert search_resp.status_code == 200
    assert search_resp.json()["count"] == 1
    first_donor = search_resp.json()["results"][0]
    assert first_donor["first_name"] == "Rahul"
    assert "phone" not in first_donor
    assert "last_name" not in first_donor

    # Create blood request & execute on_commit matching with mocked FCM
    mock_send_res = MagicMock(success_count=1, failure_count=0, responses=[MagicMock(success=True)])
    with (
        patch("apps.notifications.fcm.get_firebase_app", return_value=MagicMock()),
        patch(
            "apps.notifications.fcm.messaging.send_each_for_multicast",
            return_value=mock_send_res,
        ),
        django_capture_on_commit_callbacks(execute=True),
    ):
        req_resp = r_client.post(
            "/api/v1/blood-requests/",
            {
                "patient_name": "Lakshmi",
                "patient_age": 54,
                "blood_group": "O+",
                "component": "prbc",
                "units_needed": 1,
                "urgency": "critical",
                "location": {"lat": 9.9816, "lng": 76.2673},
                "address": "Ernakulam General",
                "district_id": str(ekm.id),
                "contact_name": "Suresh",
                "contact_phone": "+919847000000",
            },
            format="json",
        )
    assert req_resp.status_code == 201
    br_id = req_resp.json()["id"]

    # Donor received match notification and sees request in /nearby/ (contact hidden pre-accept)
    assert Notification.objects.filter(
        user=donor_user,
        type=Notification.Type.BLOOD_REQUEST_MATCH,
    ).exists()

    nearby = d_client.get("/api/v1/blood-requests/nearby/?lat=9.9820&lng=76.2700")
    assert nearby.status_code == 200
    assert len(nearby.json()["results"]) == 1
    assert nearby.json()["results"][0]["contact_phone"] is None

    # Donor accepts -> contact phone revealed; double accept -> 409
    with (
        patch("apps.notifications.fcm.get_firebase_app", return_value=MagicMock()),
        patch(
            "apps.notifications.fcm.messaging.send_each_for_multicast",
            return_value=mock_send_res,
        ),
        django_capture_on_commit_callbacks(execute=True),
    ):
        acc = d_client.post(
            f"/api/v1/blood-requests/{br_id}/respond/",
            {"action": "accept"},
            format="json",
        )
    assert acc.status_code == 200
    assert acc.json()["contact_phone"] == "+919847000000"

    dup = d_client.post(
        f"/api/v1/blood-requests/{br_id}/respond/",
        {"action": "accept"},
        format="json",
    )
    assert dup.status_code == 409

    # Requester sees accepted donor's phone in /responses/
    resps = r_client.get(f"/api/v1/blood-requests/{br_id}/responses/")
    assert resps.status_code == 200
    assert resps.json()[0]["donor"]["phone"] == "+919847088881"
    resp_id = resps.json()[0]["id"]

    # Fulfil request -> creates Donation & increments total_donations
    fulfil = r_client.post(
        f"/api/v1/blood-requests/{br_id}/fulfil/",
        {"units_fulfilled": 1, "donor_response_ids": [resp_id]},
        format="json",
    )
    assert fulfil.status_code == 200
    assert fulfil.json()["status"] == "fulfilled"
    assert Donation.objects.filter(donor__user=donor_user).count() == 1
    assert DonorProfile.objects.get(user=donor_user).total_donations == 1


@pytest.mark.django_db
def test_notifications_endpoints_and_blood_expiry(auth_client):
    user = UserFactory()
    n1 = Notification.objects.create(
        user=user,
        type=Notification.Type.SYSTEM,
        title="Welcome",
        body="Hello",
    )
    client = auth_client(user)
    assert client.get("/api/v1/notifications/unread-count/").json()["count"] == 1
    assert client.post(f"/api/v1/notifications/{n1.id}/read/").status_code == 204
    assert client.get("/api/v1/notifications/unread-count/").json()["count"] == 0

    ekm = DistrictFactory(code="EKM")
    br = BloodRequest.objects.create(
        requester=user,
        patient_name="Old Case",
        blood_group="A_POS",
        units_needed=1,
        location=Point(76.2673, 9.9816, srid=4326),
        address="Kochi",
        district=ekm,
        contact_name="Suresh",
        contact_phone="+919847000000",
        expires_at=timezone.now() - timezone.timedelta(hours=1),
    )
    assert expire_overdue_blood_requests() == 1
    br.refresh_from_db()
    assert br.status == BloodRequest.Status.EXPIRED
    assert match_donors_and_notify(str(br.id)) == []
