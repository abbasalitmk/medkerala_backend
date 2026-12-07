import importlib
import io
from datetime import timedelta
from unittest.mock import patch

import pytest
from django.core.exceptions import ImproperlyConfigured
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from freezegun import freeze_time
from PIL import Image

from apps.accounts.models import Device, EmergencyContact, User
from apps.accounts.tasks import anonymise_deleted_users
from apps.accounts.tests.factories import DistrictFactory, UserFactory


@pytest.mark.django_db
def test_user_manager_create_user_and_superuser():
    user = User.objects.create_user(phone="+919847000010", full_name="Citizen")
    assert not user.has_usable_password()
    assert user.role == User.Role.CITIZEN

    admin = User.objects.create_superuser(
        phone="+919847000011",
        email="admin@medkerala.in",
        password="StrongPassword!123",
    )
    assert admin.is_superuser is True
    assert admin.is_staff is True
    assert admin.role == User.Role.ADMIN


@pytest.mark.django_db
def test_firebase_login_new_existing_invalid_disabled_and_logout(api_client):
    with patch(
        "apps.accounts.services.verify_id_token",
        return_value={"phone_number": "+919847011111", "uid": "fb-uid-1"},
    ):
        resp = api_client.post("/api/v1/auth/firebase/", {"id_token": "valid"}, format="json")
    assert resp.status_code == 200
    body = resp.json()
    assert body["is_new_user"] is True
    assert "access" in body and "refresh" in body
    assert body["user"]["phone"] == "+919847011111"

    # Existing user -> is_new_user False
    with patch(
        "apps.accounts.services.verify_id_token",
        return_value={"phone_number": "+919847011111", "uid": "fb-uid-1"},
    ):
        resp2 = api_client.post("/api/v1/auth/firebase/", {"id_token": "valid"}, format="json")
    assert resp2.status_code == 200
    assert resp2.json()["is_new_user"] is False

    # Invalid token -> 401 FIREBASE_TOKEN_INVALID
    with patch("apps.accounts.services.verify_id_token", side_effect=ValueError("bad token")):
        bad = api_client.post("/api/v1/auth/firebase/", {"id_token": "bad"}, format="json")
    assert bad.status_code == 401
    assert bad.json()["error"]["code"] == "FIREBASE_TOKEN_INVALID"

    # Refresh rotation works
    refresh_resp = api_client.post(
        "/api/v1/auth/token/refresh/",
        {"refresh": body["refresh"]},
        format="json",
    )
    assert refresh_resp.status_code == 200
    new_access = refresh_resp.json()["access"]
    new_refresh = refresh_resp.json()["refresh"]

    # Register device and logout blacklisting refresh token
    api_client.credentials(HTTP_AUTHORIZATION=f"Bearer {new_access}")
    dev_resp = api_client.post(
        "/api/v1/me/devices/",
        {"fcm_token": "tok-logout-1", "platform": "android"},
        format="json",
    )
    assert dev_resp.status_code == 201

    logout_resp = api_client.post(
        "/api/v1/auth/logout/",
        {"refresh": new_refresh, "fcm_token": "tok-logout-1"},
        format="json",
    )
    assert logout_resp.status_code == 204
    assert Device.objects.get(fcm_token="tok-logout-1").is_active is False

    # Disabled user -> 403 ACCOUNT_DISABLED
    User.objects.filter(phone="+919847011111").update(is_active=False)
    api_client.credentials()
    with patch(
        "apps.accounts.services.verify_id_token",
        return_value={"phone_number": "+919847011111", "uid": "fb-uid-1"},
    ):
        dis = api_client.post("/api/v1/auth/firebase/", {"id_token": "valid"}, format="json")
    assert dis.status_code == 403
    assert dis.json()["error"]["code"] == "ACCOUNT_DISABLED"


@pytest.mark.django_db
def test_password_jwt_login_and_dev_otp(api_client):
    UserFactory(
        phone="+919847022222",
        email="staff@medkerala.in",
        role=User.Role.ADMIN,
        password="SecretPassword123!",
    )

    resp = api_client.post(
        "/api/v1/auth/login/",
        {"identifier": "staff@medkerala.in", "password": "SecretPassword123!"},
        format="json",
    )
    assert resp.status_code == 200
    assert resp.json()["user"]["role"] == "admin"

    # Dev OTP works in test settings
    req_otp = api_client.post(
        "/api/v1/auth/dev-otp/request/",
        {"phone": "+919847033333"},
        format="json",
    )
    assert req_otp.status_code == 200
    ver_otp = api_client.post(
        "/api/v1/auth/dev-otp/verify/",
        {"phone": "+919847033333", "otp": "123456"},
        format="json",
    )
    assert ver_otp.status_code == 200
    assert ver_otp.json()["is_new_user"] is True


@pytest.mark.django_db
def test_me_profile_location_avatar_and_preferences(auth_client):
    district = DistrictFactory()
    user = UserFactory(full_name="")
    client = auth_client(user)

    # Future DOB rejected
    future_dob = (timezone.localdate() + timedelta(days=5)).isoformat()
    bad = client.patch("/api/v1/me/", {"date_of_birth": future_dob}, format="json")
    assert bad.status_code == 400

    # Valid profile completes is_profile_complete
    ok = client.patch(
        "/api/v1/me/",
        {
            "full_name": "Anu Joseph",
            "gender": "female",
            "date_of_birth": "1995-04-12",
            "district_id": str(district.id),
            "preferred_language": "ml",
        },
        format="json",
    )
    assert ok.status_code == 200
    assert ok.json()["is_profile_complete"] is True
    assert ok.json()["district"]["code"] == "EKM"

    # Location update
    loc = client.patch(
        "/api/v1/me/location/",
        {"location": {"lat": 9.9816, "lng": 76.2999}},
        format="json",
    )
    assert loc.status_code == 204
    user.refresh_from_db()
    assert user.last_known_location is not None

    # Notification preferences
    pref = client.patch(
        "/api/v1/me/notification-preferences/",
        {"blood_requests": False},
        format="json",
    )
    assert pref.status_code == 200
    assert pref.json()["blood_requests"] is False

    # Avatar upload & resize
    img = Image.new("RGB", (800, 800), color=(200, 30, 30))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    upload = SimpleUploadedFile("avatar.png", buf.read(), content_type="image/png")
    av_resp = client.post("/api/v1/me/avatar/", {"avatar": upload}, format="multipart")
    assert av_resp.status_code == 200
    assert av_resp.json()["avatar_url"] is not None


@pytest.mark.django_db
def test_emergency_contacts_crud_and_limits(auth_client):
    user1 = UserFactory()
    user2 = UserFactory(phone="+919847044444")
    client = auth_client(user1)

    for i in range(5):
        resp = client.post(
            "/api/v1/me/emergency-contacts/",
            {
                "name": f"Contact {i}",
                "phone": f"+91984704444{i}",
                "relation": "relative",
                "is_primary": i == 0,
            },
            format="json",
        )
        assert resp.status_code == 201

    # 6th contact rejected
    sixth = client.post(
        "/api/v1/me/emergency-contacts/",
        {
            "name": "Extra",
            "phone": "+919847055555",
            "relation": "friend",
            "is_primary": False,
        },
        format="json",
    )
    assert sixth.status_code == 400

    # List checks is_app_user
    listed = client.get("/api/v1/me/emergency-contacts/").json()
    match = [c for c in listed if c["phone"] == user2.phone][0]
    assert match["is_app_user"] is True

    # Other user cannot access contact
    other_client = auth_client(user2)
    c_id = listed[0]["id"]
    assert other_client.get(f"/api/v1/me/emergency-contacts/{c_id}/").status_code == 404


@pytest.mark.django_db
def test_device_reassignment_and_account_deletion_anonymisation(auth_client):
    u1 = UserFactory()
    u2 = UserFactory()

    c1 = auth_client(u1)
    assert (
        c1.post(
            "/api/v1/me/devices/",
            {"fcm_token": "shared-fcm-token", "platform": "android"},
            format="json",
        ).status_code
        == 201
    )

    # Posting same token as u2 moves ownership
    c2 = auth_client(u2)
    assert (
        c2.post(
            "/api/v1/me/devices/",
            {"fcm_token": "shared-fcm-token", "platform": "android"},
            format="json",
        ).status_code
        == 201
    )
    assert Device.objects.get(fcm_token="shared-fcm-token").user_id == u2.id

    # Delete account & verify anonymisation after 31 days
    with freeze_time("2026-10-01T10:00:00Z"):
        del_resp = c2.delete("/api/v1/me/", {"reason": "no longer needed"}, format="json")
        assert del_resp.status_code == 204
        EmergencyContact.objects.create(user=u2, name="Kin", phone="+919847099999")

    with freeze_time("2026-11-02T03:00:00Z"):
        count = anonymise_deleted_users()
        assert count == 1
        u2.refresh_from_db()
        assert u2.full_name == "Deleted user"
        assert u2.phone.startswith("+000")
        assert EmergencyContact.objects.filter(user=u2).count() == 0


@pytest.mark.django_db
def test_guest_session_fcm_location_and_donor_auth_guard(api_client):
    resp = api_client.post(
        "/api/v1/auth/guest/",
        {
            "device_id": "android-device-xyz-001",
            "fcm_token": "guest-fcm-token-001",
            "platform": "android",
            "location": {"lat": 9.9816, "lng": 76.2673},
            "preferred_language": "ml",
        },
        format="json",
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["access"] and body["refresh"]
    assert body["is_new_user"] is True
    assert body["user"]["is_guest"] is True
    assert body["user"]["device_id"] == "android-device-xyz-001"
    assert body["user"]["last_known_location"]["lat"] == pytest.approx(9.9816, abs=1e-4)
    assert body["user"]["last_known_location"]["lng"] == pytest.approx(76.2673, abs=1e-4)
    assert body["user"]["last_location_at"] is not None
    assert Device.objects.filter(
        fcm_token="guest-fcm-token-001", device_id="android-device-xyz-001", is_active=True
    ).exists()

    # Guest can update stored location via PATCH /me/location/
    api_client.credentials(HTTP_AUTHORIZATION=f"Bearer {body['access']}")
    loc_upd = api_client.patch(
        "/api/v1/me/location/",
        {"location": {"lat": 11.2588, "lng": 75.7804}},
        format="json",
    )
    assert loc_upd.status_code == 204
    me_after = api_client.get("/api/v1/me/").json()
    assert me_after["last_known_location"]["lat"] == pytest.approx(11.2588, abs=1e-4)
    assert me_after["last_known_location"]["lng"] == pytest.approx(75.7804, abs=1e-4)

    # Guest can browse normally (ambulances nearby, donor search, blood requests)
    assert (
        api_client.get("/api/v1/donors/search/?blood_group=O%2B&lat=9.9816&lng=76.2673").status_code
        == 200
    )
    assert api_client.get("/api/v1/ambulances/nearby/?lat=9.9816&lng=76.2673").status_code == 200

    # Guest CANNOT register as a blood donor (requires full auth)
    donor_resp = api_client.post(
        "/api/v1/donors/me/",
        {"blood_group": "O+", "weight_kg": 65, "consent": True},
        format="json",
    )
    assert donor_resp.status_code == 401
    assert donor_resp.json()["error"]["code"] == "NOT_AUTHENTICATED"

    # Registering a real user with the same device_id transfers the guest FCM device
    api_client.credentials()
    reg_resp = api_client.post(
        "/api/v1/auth/register/",
        {
            "full_name": "Anu Thomas",
            "phone": "+919847077771",
            "password": "StrongPassword123!",
            "device_id": "android-device-xyz-001",
        },
        format="json",
    )
    assert reg_resp.status_code == 201
    new_user_id = reg_resp.json()["user"]["id"]
    assert str(Device.objects.get(fcm_token="guest-fcm-token-001").user_id) == new_user_id


def test_prod_rejects_dev_otp_setting(monkeypatch):
    import config.settings.base as base_mod

    monkeypatch.setenv("ALLOWED_HOSTS", "api.medkerala.in")
    monkeypatch.setenv("ENABLE_DEV_OTP", "True")
    importlib.reload(base_mod)
    try:
        with pytest.raises(ImproperlyConfigured):
            import config.settings.prod  # noqa: F401
    finally:
        monkeypatch.setenv("ENABLE_DEV_OTP", "False")
        importlib.reload(base_mod)
