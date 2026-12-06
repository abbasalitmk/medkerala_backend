import pytest
from django.test import Client

from apps.accounts.models import User
from apps.accounts.tests.factories import DistrictFactory, UserFactory
from apps.ambulances.models import AmbulanceProvider, ProviderStaff
from apps.audit.models import AuditLog
from apps.hospitals.models import HospitalStaff
from apps.hospitals.tests.factories import HospitalFactory


@pytest.mark.django_db
def test_dashboard_login_routing_lockout_and_all_portals():
    ekm = DistrictFactory(code="EKM")
    hosp = HospitalFactory(district=ekm)
    provider = AmbulanceProvider.objects.create(
        name="Test Fleet",
        district=ekm,
        phone="+914842309999",
        address="Kochi",
        is_verified=True,
        is_active=True,
    )

    admin_user = UserFactory(
        email="superadmin@medkerala.in",
        phone="+919847077771",
        role=User.Role.ADMIN,
        is_staff=True,
        is_superuser=True,
        password="AdminPassword!123",
    )
    hosp_admin = UserFactory(
        email="hosp@medkerala.in",
        phone="+919847077772",
        role=User.Role.HOSPITAL_STAFF,
        password="HospPassword!123",
    )
    HospitalStaff.objects.create(
        hospital=hosp,
        user=hosp_admin,
        staff_role=HospitalStaff.StaffRole.HOSPITAL_ADMIN,
    )
    prov_admin = UserFactory(
        email="prov@medkerala.in",
        phone="+919847077773",
        role=User.Role.PROVIDER_STAFF,
        password="ProvPassword!123",
    )
    ProviderStaff.objects.create(
        provider=provider,
        user=prov_admin,
        staff_role=ProviderStaff.StaffRole.PROVIDER_ADMIN,
    )
    citizen = UserFactory(
        email="citizen@medkerala.in",
        phone="+919847077774",
        role=User.Role.CITIZEN,
        password="CitizenPassword!123",
    )

    client = Client()

    # Citizen blocked from dashboard login
    res_cit = client.post(
        "/dashboard/login/",
        {"identifier": "citizen@medkerala.in", "password": "CitizenPassword!123"},
    )
    assert res_cit.status_code == 403

    # Lockout after 5 failures
    for _ in range(5):
        client.post("/dashboard/login/", {"identifier": "lockme@medkerala.in", "password": "wrong"})
    locked = client.post(
        "/dashboard/login/",
        {"identifier": "lockme@medkerala.in", "password": "wrong"},
    )
    assert locked.status_code == 429

    # Superadmin login & every admin page returns 200
    res_admin = client.post(
        "/dashboard/login/",
        {"identifier": "superadmin@medkerala.in", "password": "AdminPassword!123"},
    )
    assert res_admin.status_code == 302
    assert res_admin["Location"] == "/dashboard/admin/"

    admin_urls = [
        "/dashboard/admin/",
        "/dashboard/admin/hospitals/",
        "/dashboard/admin/hospitals/import/",
        "/dashboard/admin/providers/",
        "/dashboard/admin/users/",
        f"/dashboard/admin/users/?reveal={citizen.id}",
        "/dashboard/admin/master/",
        "/dashboard/admin/live/",
        "/dashboard/admin/monitor/",
        "/dashboard/admin/broadcasts/",
        "/dashboard/admin/reports/",
        "/dashboard/admin/reports/export/sos/",
        "/dashboard/admin/reports/export/trips/",
        "/dashboard/admin/reports/export/blood/",
        "/admin/",
    ]
    for url in admin_urls:
        r = client.get(url)
        assert r.status_code == 200, f"Failed {url}: {r.status_code}"

    # Phone reveal wrote audit entry
    assert AuditLog.objects.filter(action="user.reveal_phone", target_id=str(citizen.id)).exists()

    # Hospital staff portal & permission isolation
    h_client = Client()
    res_h = h_client.post(
        "/dashboard/login/",
        {"identifier": "hosp@medkerala.in", "password": "HospPassword!123"},
    )
    assert res_h.status_code == 302
    assert res_h["Location"] == "/dashboard/hospital/"
    assert h_client.get("/dashboard/admin/").status_code == 403

    for url in [
        "/dashboard/hospital/",
        "/dashboard/hospital/beds/",
        "/dashboard/hospital/facilities/",
        "/dashboard/hospital/blood-stock/",
        "/dashboard/hospital/alerts/",
        "/dashboard/hospital/incoming/",
        "/dashboard/hospital/staff/",
    ]:
        assert h_client.get(url).status_code == 200, f"Failed {url}"

    # Provider staff portal
    p_client = Client()
    res_p = p_client.post(
        "/dashboard/login/",
        {"identifier": "prov@medkerala.in", "password": "ProvPassword!123"},
    )
    assert res_p.status_code == 302
    assert res_p["Location"] == "/dashboard/provider/"
    assert p_client.get("/dashboard/admin/").status_code == 403

    for url in [
        "/dashboard/provider/",
        "/dashboard/provider/drivers/",
        "/dashboard/provider/live/",
        "/dashboard/provider/trips/",
    ]:
        assert p_client.get(url).status_code == 200, f"Failed {url}"

    assert admin_user.is_platform_admin is True
