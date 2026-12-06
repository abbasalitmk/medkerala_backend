import pytest
from django.contrib.gis.geos import Point
from django.core.management import call_command

from apps.accounts.models import User
from apps.accounts.tests.factories import DistrictFactory, UserFactory
from apps.emergencies.models import EmergencyHospitalAlert, EmergencyRequest
from apps.emergencies.services import auto_close_stale_sos, flag_sos_false
from apps.hospitals.models import Facility, HospitalFacility, HospitalStaff
from apps.hospitals.tests.factories import HospitalFactory


@pytest.mark.django_db
def test_sos_snake_bite_flow_hospital_accept_and_app_config(
    api_client,
    auth_client,
    django_capture_on_commit_callbacks,
):
    call_command("loaddata", "districts")
    call_command("loaddata", "facilities")
    call_command("loaddata", "specialties")
    call_command("loaddata", "emergency_types")
    call_command("loaddata", "helplines")

    # Public emergency types, helplines, and app-config
    types_resp = api_client.get("/api/v1/emergency-types/?lang=all")
    assert types_resp.status_code == 200
    assert len(types_resp.json()) == 11
    assert "first_aid_ml" in types_resp.json()[0]

    help_resp = api_client.get("/api/v1/helplines/")
    assert help_resp.status_code == 200
    assert any(h["number"] == "108" for h in help_resp.json())

    cfg_resp = api_client.get("/api/v1/app-config/")
    assert cfg_resp.status_code == 200
    assert cfg_resp.json()["emergency_numbers"]["ambulance"] == "108"

    ekm = DistrictFactory(code="EKM")
    hosp_asv = HospitalFactory(
        name_en="ASV Ready Hospital",
        district=ekm,
        location=Point(76.2700, 9.9830, srid=4326),
        has_emergency_dept=True,
    )
    for code in ("EMERGENCY_DEPT", "ASV", "ICU"):
        fac = Facility.objects.get(code=code)
        HospitalFacility.objects.create(hospital=hosp_asv, facility=fac, is_available=True)

    # Suitable hospitals endpoint finds ASV hospital
    suit = api_client.get("/api/v1/emergency-types/SNAKE_BITE/hospitals/?lat=9.9816&lng=76.2673")
    assert suit.status_code == 200
    assert suit.json()[0]["name"] == "ASV Ready Hospital"
    assert suit.json()[0]["missing_facilities"] == []

    # Trigger SOS
    citizen = UserFactory()
    c_client = auth_client(citizen)
    with django_capture_on_commit_callbacks(execute=True):
        sos_resp = c_client.post(
            "/api/v1/emergencies/",
            {
                "emergency_type": "SNAKE_BITE",
                "location": {"lat": 9.9816, "lng": 76.2673},
                "address": "Kaloor, Kochi",
                "request_ambulance": False,
                "notify_contacts": True,
            },
            format="json",
        )
    assert sos_resp.status_code == 201
    sos_id = sos_resp.json()["id"]
    assert len(sos_resp.json()["alerts"]) == 1

    # Duplicate active SOS rejected with 409 ACTIVE_SOS_EXISTS
    dup = c_client.post(
        "/api/v1/emergencies/",
        {"emergency_type": "SNAKE_BITE", "location": {"lat": 9.9816, "lng": 76.2673}},
        format="json",
    )
    assert dup.status_code == 409
    assert dup.json()["error"]["code"] == "ACTIVE_SOS_EXISTS"

    # Hospital staff sees alert & accepts -> SOS becomes acknowledged
    staff = UserFactory(role=User.Role.HOSPITAL_STAFF)
    HospitalStaff.objects.create(hospital=hosp_asv, user=staff)
    s_client = auth_client(staff)

    alerts_resp = s_client.get("/api/v1/hospital/alerts/?status=sent")
    assert alerts_resp.status_code == 200
    alert_id = alerts_resp.json()["results"][0]["id"]

    assert s_client.post(f"/api/v1/hospital/alerts/{alert_id}/seen/").status_code == 200
    acc = s_client.post(
        f"/api/v1/hospital/alerts/{alert_id}/respond/",
        {"action": "accept", "note": "ASV ready at casualty"},
        format="json",
    )
    assert acc.status_code == 200
    sos = EmergencyRequest.objects.get(pk=sos_id)
    assert sos.status == EmergencyRequest.Status.ACKNOWLEDGED
    assert sos.acknowledged_by_hospital_id == hosp_asv.id
    assert EmergencyHospitalAlert.objects.get(pk=alert_id).status == "accepted"

    # Owner resolves SOS
    res = c_client.post(f"/api/v1/emergencies/{sos_id}/resolve/")
    assert res.status_code == 200
    assert res.json()["status"] == "resolved"

    # False SOS flagging (3 flags blocks user)
    admin_user = UserFactory(role=User.Role.ADMIN, is_staff=True)
    for _ in range(3):
        s = EmergencyRequest.objects.create(
            user=citizen,
            emergency_type=sos.emergency_type,
            location=Point(76.2673, 9.9816, srid=4326),
        )
        flag_sos_false(admin_user, s.id)
    citizen.refresh_from_db()
    assert citizen.is_sos_blocked is True
    assert auto_close_stale_sos(hours=6) == 0
