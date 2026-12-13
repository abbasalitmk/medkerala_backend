import io

import pytest
from django.contrib.gis.geos import Point
from django.core.management import call_command

from apps.accounts.models import User
from apps.accounts.tests.factories import DistrictFactory, UserFactory
from apps.audit.models import AuditLog
from apps.hospitals.models import (
    BedAvailability,
    Facility,
    Hospital,
    HospitalFacility,
    HospitalStaff,
)
from apps.hospitals.services import import_hospitals_from_csv
from apps.hospitals.tests.factories import FacilityFactory, HospitalFactory, SpecialtyFactory


@pytest.mark.django_db
def test_csv_import_idempotent_and_sample_seed():
    call_command("loaddata", "districts")
    call_command("loaddata", "facilities")
    call_command("loaddata", "specialties")

    csv_content = (
        "name_en,name_ml,hospital_type,ownership,address_line,locality,district_code,"
        "pincode,lat,lng,phone,emergency_phone,email,website,is_24x7,facilities,specialties\n"
        "Test Medical College,ടെസ്റ്റ് മെഡിക്കൽ കോളേജ്,medical_college,government,Road 1,"
        "Chevayur,KKD,673008,11.2722,75.8370,+914952350216,,test@kerala.gov.in,,true,"
        "EMERGENCY_DEPT;ASV,cardiology\n"
        "Bad Row,,invalid_type,government,Addr,Loc,BAD,673008,11.2,75.8,+914952350216,,,,,,\n"
    )
    res1 = import_hospitals_from_csv(io.StringIO(csv_content), verify=True)
    assert res1["created"] == 1
    assert res1["updated"] == 0
    assert len(res1["errors"]) == 1

    # Idempotent second run
    res2 = import_hospitals_from_csv(io.StringIO(csv_content), verify=True)
    assert res2["created"] == 0
    assert res2["updated"] == 1

    hosp = Hospital.objects.get(name_en="Test Medical College")
    assert hosp.is_verified is True
    assert hosp.has_emergency_dept is True


@pytest.mark.django_db
def test_hospital_search_filters_ordering_and_query_count(
    api_client,
    django_assert_max_num_queries,
):
    ekm = DistrictFactory(code="EKM")
    asv = FacilityFactory(code="ASV", category=Facility.Category.ANTIDOTE, is_stock_tracked=True)
    icu = FacilityFactory(code="ICU", category=Facility.Category.CRITICAL_CARE)
    cardio = SpecialtyFactory(slug="cardiology")

    # Near hospital (~1 km from reference) with ASV + ICU + cardio
    h1 = HospitalFactory(
        name_en="Near Care Hospital",
        district=ekm,
        location=Point(76.2700, 9.9850, srid=4326),
    )
    h1.specialties.add(cardio)
    HospitalFacility.objects.create(hospital=h1, facility=asv, is_available=True, quantity=20)
    HospitalFacility.objects.create(hospital=h1, facility=icu, is_available=True)
    BedAvailability.objects.create(
        hospital=h1,
        bed_type=BedAvailability.BedType.ICU,
        total=10,
        available=4,
    )

    # Farther hospital (~5 km) without ASV
    HospitalFactory(
        name_en="Far General Hospital",
        district=ekm,
        location=Point(76.3100, 9.9900, srid=4326),
    )

    # Unverified hospital must be hidden
    HospitalFactory(
        name_en="Unverified Clinic",
        district=ekm,
        is_verified=False,
        location=Point(76.2680, 9.9820, srid=4326),
    )

    # Without lat/lng returns all verified active hospitals sorted by name
    all_resp = api_client.get("/api/v1/hospitals/")
    assert all_resp.status_code == 200
    assert all_resp.json()["count"] == 2

    # With lat/lng returns ALL matching hospitals sorted nearest-first (no radius cutoff)
    sorted_resp = api_client.get("/api/v1/hospitals/?lat=9.9816&lng=76.2673")
    assert sorted_resp.status_code == 200
    sorted_names = [h["name"] for h in sorted_resp.json()["results"]]
    assert sorted_names == ["Near Care Hospital", "Far General Hospital"]

    with django_assert_max_num_queries(5):
        resp = api_client.get(
            "/api/v1/hospitals/?lat=9.9816&lng=76.2673&radius_km=20&facility=ASV&icu_available=true"
        )
    assert resp.status_code == 200
    results = resp.json()["results"]
    assert len(results) == 1
    assert results[0]["name"] == "Near Care Hospital"
    assert results[0]["icu_beds_available"] == 4
    assert "ASV" in results[0]["key_facilities"]

    detail = api_client.get(f"/api/v1/hospitals/{h1.id}/?lat=9.9816&lng=76.2673")
    assert detail.status_code == 200
    assert detail.json()["pincode"] == "682011"


@pytest.mark.django_db
def test_hospital_staff_updates_permissions_and_blood_banks(auth_client, api_client):
    ekm = DistrictFactory(code="EKM")
    h1 = HospitalFactory(name_en="Hospital A", district=ekm)
    h2 = HospitalFactory(name_en="Hospital B", district=ekm)
    FacilityFactory(code="EMERGENCY_DEPT", category=Facility.Category.EMERGENCY)
    FacilityFactory(code="BLOOD_BANK", category=Facility.Category.BLOOD)

    admin_user = UserFactory(role=User.Role.HOSPITAL_STAFF)
    HospitalStaff.objects.create(
        hospital=h1,
        user=admin_user,
        staff_role=HospitalStaff.StaffRole.HOSPITAL_ADMIN,
    )
    er_user = UserFactory(role=User.Role.HOSPITAL_STAFF)
    HospitalStaff.objects.create(
        hospital=h1,
        user=er_user,
        staff_role=HospitalStaff.StaffRole.ER_STAFF,
    )
    citizen = UserFactory(role=User.Role.CITIZEN)

    # Citizen forbidden
    assert (
        auth_client(citizen)
        .put(
            f"/api/v1/hospitals/{h1.id}/beds/",
            [{"bed_type": "icu", "total": 10, "available": 3}],
            format="json",
        )
        .status_code
        == 403
    )

    # Staff of H1 forbidden on H2
    assert (
        auth_client(admin_user)
        .put(
            f"/api/v1/hospitals/{h2.id}/beds/",
            [{"bed_type": "icu", "total": 10, "available": 3}],
            format="json",
        )
        .status_code
        == 403
    )

    # ER staff cannot patch hospital profile, but can update beds & facilities
    assert (
        auth_client(er_user)
        .patch(f"/api/v1/hospitals/{h1.id}/", {"is_24x7": False}, format="json")
        .status_code
        == 403
    )

    # Blood stock rejected before BLOOD_BANK enabled
    assert (
        auth_client(er_user)
        .put(
            f"/api/v1/hospitals/{h1.id}/blood-stock/",
            [{"blood_group": "O-", "component": "prbc", "units": 5}],
            format="json",
        )
        .status_code
        == 400
    )

    # Enable BLOOD_BANK & EMERGENCY_DEPT
    fac_resp = auth_client(er_user).put(
        f"/api/v1/hospitals/{h1.id}/facilities/",
        [
            {"code": "EMERGENCY_DEPT", "is_available": True},
            {"code": "BLOOD_BANK", "is_available": True},
        ],
        format="json",
    )
    assert fac_resp.status_code == 200

    # Update blood stock and search /blood-banks/
    stock_resp = auth_client(er_user).put(
        f"/api/v1/hospitals/{h1.id}/blood-stock/",
        [{"blood_group": "O-", "component": "prbc", "units": 5}],
        format="json",
    )
    assert stock_resp.status_code == 200

    bb_resp = api_client.get("/api/v1/blood-banks/?lat=9.9816&lng=76.2673&blood_group=O-")
    assert bb_resp.status_code == 200
    assert bb_resp.json()["count"] == 1
    assert AuditLog.objects.filter(target_id=str(h1.id)).count() >= 2
