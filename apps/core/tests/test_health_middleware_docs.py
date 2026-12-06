import pytest
from django.test import override_settings


@pytest.mark.django_db
def test_health_endpoint(api_client):
    resp = api_client.get("/api/v1/health/")
    assert resp.status_code == 200
    data = resp.json()
    assert data == {
        "status": "ok",
        "db": "ok",
        "redis": "ok",
        "version": "1.0.0",
    }


@pytest.mark.django_db
@override_settings(MIN_SUPPORTED_VERSION={"android": "2.0.0", "ios": "1.5.0"})
def test_app_version_middleware_upgrade_required(api_client):
    # Exempt health endpoint still returns 200 even with old version header
    health_resp = api_client.get(
        "/api/v1/health/",
        HTTP_X_APP_VERSION="1.0.0+1",
        HTTP_X_PLATFORM="android",
    )
    assert health_resp.status_code == 200

    # Non-exempt API endpoint returns 426 UPGRADE_REQUIRED when below min_supported_version
    resp = api_client.get(
        "/api/v1/some-future-endpoint/",
        HTTP_X_APP_VERSION="1.9.9+42",
        HTTP_X_PLATFORM="android",
    )
    assert resp.status_code == 426
    body = resp.json()
    assert body["error"]["code"] == "UPGRADE_REQUIRED"
    assert body["error"]["details"]["min_supported_version"] == "2.0.0"

    # Sufficient version passes version middleware (404 for unknown route)
    ok_resp = api_client.get(
        "/api/v1/some-future-endpoint/",
        HTTP_X_APP_VERSION="2.0.0+1",
        HTTP_X_PLATFORM="android",
    )
    assert ok_resp.status_code == 404


@pytest.mark.django_db
def test_openapi_schema_and_docs(api_client, auth_client, user):
    # Admin-only when PUBLIC_API_DOCS=False
    anon_schema = api_client.get("/api/schema/")
    assert anon_schema.status_code == 401

    user.is_staff = True
    user.save(update_fields=["is_staff"])
    staff_client = auth_client(user)

    schema_resp = staff_client.get("/api/schema/")
    assert schema_resp.status_code == 200

    docs_resp = staff_client.get("/api/docs/")
    assert docs_resp.status_code == 200
