from types import SimpleNamespace

from django.http import Http404
from rest_framework.exceptions import (
    AuthenticationFailed,
    NotAuthenticated,
    PermissionDenied,
    Throttled,
    ValidationError,
)
from rest_framework.test import APIRequestFactory

from apps.core.exceptions import DomainError, custom_exception_handler
from apps.core.permissions import (
    IsCitizen,
    IsDriver,
    IsHospitalStaff,
    IsOwner,
    IsPlatformAdmin,
    IsProviderStaff,
)


def test_custom_exception_handler_shapes():
    ctx = {}

    resp = custom_exception_handler(
        DomainError("ACTIVE_SOS_EXISTS", "Active SOS exists", 409, {"emergency_id": "123"}),
        ctx,
    )
    assert resp.status_code == 409
    assert resp.data == {
        "error": {
            "code": "ACTIVE_SOS_EXISTS",
            "message": "Active SOS exists",
            "details": {"emergency_id": "123"},
        }
    }

    resp = custom_exception_handler(ValidationError({"units": ["Too many"]}), ctx)
    assert resp.status_code == 400
    assert resp.data["error"]["code"] == "VALIDATION_ERROR"
    assert "units" in resp.data["error"]["details"]

    resp = custom_exception_handler(NotAuthenticated(), ctx)
    assert resp.status_code == 401
    assert resp.data["error"]["code"] == "NOT_AUTHENTICATED"

    resp = custom_exception_handler(AuthenticationFailed(), ctx)
    assert resp.status_code == 401
    assert resp.data["error"]["code"] == "TOKEN_INVALID"

    resp = custom_exception_handler(PermissionDenied("Nope"), ctx)
    assert resp.status_code == 403
    assert resp.data["error"]["code"] == "PERMISSION_DENIED"

    resp = custom_exception_handler(Http404(), ctx)
    assert resp.status_code == 404
    assert resp.data["error"]["code"] == "NOT_FOUND"

    resp = custom_exception_handler(Throttled(wait=30), ctx)
    assert resp.status_code == 429
    assert resp.data["error"]["code"] == "THROTTLED"
    assert resp.data["error"]["details"]["wait_seconds"] == 30


def test_role_and_owner_permissions():
    rf = APIRequestFactory()
    view = object()

    def make_req(role: str, uid: int = 1, is_super: bool = False):
        req = rf.get("/")
        req.user = SimpleNamespace(
            id=uid,
            is_authenticated=True,
            role=role,
            is_superuser=is_super,
        )
        return req

    assert IsCitizen().has_permission(make_req("citizen"), view)
    assert not IsCitizen().has_permission(make_req("ambulance_driver"), view)
    assert IsDriver().has_permission(make_req("ambulance_driver"), view)
    assert IsHospitalStaff().has_permission(make_req("hospital_staff"), view)
    assert IsProviderStaff().has_permission(make_req("provider_staff"), view)
    assert IsPlatformAdmin().has_permission(make_req("admin"), view)
    assert IsPlatformAdmin().has_permission(make_req("citizen", is_super=True), view)

    owner_perm = IsOwner()
    req = make_req("citizen", uid=10)
    assert owner_perm.has_object_permission(req, view, SimpleNamespace(user_id=10))
    assert not owner_perm.has_object_permission(req, view, SimpleNamespace(user_id=99))
    assert owner_perm.has_object_permission(req, view, req.user)
